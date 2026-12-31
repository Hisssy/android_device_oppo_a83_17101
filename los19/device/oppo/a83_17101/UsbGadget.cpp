#include <android-base/file.h>
#include <android-base/properties.h>
#include <android-base/strings.h>
#include <android/hardware/usb/gadget/1.2/IUsbGadget.h>
#include <hidl/HidlTransportSupport.h>

#include <algorithm>
#include <chrono>
#include <string_view>

namespace {

using android::base::GetProperty;
using android::base::SetProperty;
using android::base::WaitForProperty;
using android::hardware::Return;
using android::hardware::Void;
using android::hardware::usb::gadget::V1_0::Status;
using android::hardware::usb::gadget::V1_2::GadgetFunction;
using android::hardware::usb::gadget::V1_2::IUsbGadget;
using android::hardware::usb::gadget::V1_2::UsbSpeed;
namespace V1_0 = android::hardware::usb::gadget::V1_0;
namespace V1_2 = android::hardware::usb::gadget::V1_2;
using namespace std::chrono_literals;

constexpr char kRequest[] = "vendor.a83.usb.gadget";
constexpr char kConfig[] = "sys.usb.config";
constexpr char kState[] = "sys.usb.state";

constexpr uint64_t bit(GadgetFunction function) {
    return static_cast<uint64_t>(function);
}

constexpr struct {
    uint64_t functions;
    const char* config;
} kFunctions[] = {
    {bit(GadgetFunction::NONE), "none"},
    {bit(GadgetFunction::ADB), "adb"},
    {bit(GadgetFunction::MTP), "mtp"},
    {GadgetFunction::MTP | GadgetFunction::ADB, "mtp,adb"},
    {bit(GadgetFunction::PTP), "ptp"},
    {GadgetFunction::PTP | GadgetFunction::ADB, "ptp,adb"},
    {bit(GadgetFunction::RNDIS), "rndis"},
    {GadgetFunction::RNDIS | GadgetFunction::ADB, "rndis,adb"},
    {bit(GadgetFunction::MIDI), "midi"},
    {GadgetFunction::MIDI | GadgetFunction::ADB, "midi,adb"},
    {bit(GadgetFunction::ACCESSORY), "accessory"},
    {GadgetFunction::ACCESSORY | GadgetFunction::ADB, "accessory,adb"},
    {bit(GadgetFunction::AUDIO_SOURCE), "audio_source"},
    {GadgetFunction::AUDIO_SOURCE | GadgetFunction::ADB, "audio_source,adb"},
    {GadgetFunction::ACCESSORY | GadgetFunction::AUDIO_SOURCE, "accessory,audio_source"},
    {GadgetFunction::ACCESSORY | GadgetFunction::AUDIO_SOURCE | GadgetFunction::ADB,
     "accessory,audio_source,adb"},
};

const char* configFor(uint64_t functions) {
    for (const auto& entry : kFunctions) {
        if (entry.functions == functions) return entry.config;
    }
    return nullptr;
}

// init alone owns the ConfigFS links and handles FunctionFS readiness.
bool applyConfig(std::string_view config, std::chrono::milliseconds timeout) {
    const auto oldConfig = GetProperty(kState, "none");
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    auto apply = [&](const std::string& value) {
        if (GetProperty(kConfig, "") == value && GetProperty(kState, "") == value) return true;
        if (!SetProperty(kRequest, value)) return false;
        const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
                deadline - std::chrono::steady_clock::now());
        return WaitForProperty(kState, value, std::max(0ms, remaining));
    };
    if (apply("none") && (config == "none" || apply(std::string(config)))) return true;
    for (const auto& entry : kFunctions) {
        if (oldConfig == entry.config) {
            SetProperty(kRequest, oldConfig);
            break;
        }
    }
    return false;
}

class UsbGadget final : public IUsbGadget {
public:
    Return<void> setCurrentUsbFunctions(uint64_t functions,
            const android::sp<V1_0::IUsbGadgetCallback>& callback, uint64_t timeout) override {
        const char* config = configFor(functions);
        Status status = Status::CONFIGURATION_NOT_SUPPORTED;
        if (config) {
            const auto limit = std::chrono::milliseconds(std::min<uint64_t>(timeout, 10000));
            status = applyConfig(config, limit) ? Status::SUCCESS : Status::ERROR;
        }
        if (callback) callback->setCurrentUsbFunctionsCb(functions, status).isOk();
        return Void();
    }

    Return<void> getCurrentUsbFunctions(
            const android::sp<V1_0::IUsbGadgetCallback>& callback) override {
        const auto configured = GetProperty(kConfig, "none");
        const auto applied = GetProperty(kState, "");
        // NONE is also the framework's logical default mode. Reporting it
        // as applied can skip configuring the framework-selected USB functions.
        uint64_t functions = bit(GadgetFunction::NONE);
        Status status = Status::FUNCTIONS_NOT_APPLIED;
        for (const auto& entry : kFunctions) {
            if (configured == entry.config) {
                functions = entry.functions;
                if (functions != bit(GadgetFunction::NONE) && configured == applied) {
                    status = Status::FUNCTIONS_APPLIED;
                }
                break;
            }
        }
        if (callback) callback->getCurrentUsbFunctionsCb(functions, status).isOk();
        return Void();
    }

    Return<Status> reset() override {
        const auto config = GetProperty(kConfig, "none");
        for (const auto& entry : kFunctions) {
            if (config == entry.config)
                return applyConfig(config, 5s) ? Status::SUCCESS : Status::ERROR;
        }
        return Status::ERROR;
    }

    Return<void> getUsbSpeed(const android::sp<V1_2::IUsbGadgetCallback>& callback) override {
        std::string speed;
        UsbSpeed result = UsbSpeed::UNKNOWN;
        if (android::base::ReadFileToString("/sys/class/udc/musb-hdrc/current_speed", &speed)) {
            speed = android::base::Trim(speed);
            if (speed == "low-speed") result = UsbSpeed::LOWSPEED;
            if (speed == "full-speed") result = UsbSpeed::FULLSPEED;
            if (speed == "high-speed") result = UsbSpeed::HIGHSPEED;
        }
        if (callback) callback->getUsbSpeedCb(result).isOk();
        return Void();
    }
};

}  // namespace

int main() {
    android::hardware::configureRpcThreadpool(1, true);
    android::sp<IUsbGadget> service = new UsbGadget();
    if (service->registerAsService() != android::OK) return 1;
    android::hardware::joinRpcThreadpool();
    return 1;
}
