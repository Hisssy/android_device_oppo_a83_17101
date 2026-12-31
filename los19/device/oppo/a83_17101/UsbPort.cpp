#include <android/hardware/usb/1.0/IUsb.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>
#include <fcntl.h>
#include <hidl/HidlTransportSupport.h>
#include <poll.h>
#include <unistd.h>

#include <mutex>
#include <optional>
#include <thread>

namespace {
using namespace android::hardware::usb::V1_0;
using android::hardware::Return;
using android::hardware::Void;
using android::sp;

constexpr char kPort[] = "musb-hdrc";
constexpr char kState[] = "/sys/class/udc/musb-hdrc/state";

std::optional<bool> connected(int fd) {
    if (lseek(fd, 0, SEEK_SET) < 0) return std::nullopt;
    char buffer[64];
    const ssize_t size = TEMP_FAILURE_RETRY(read(fd, buffer, sizeof(buffer)));
    if (size <= 0) return std::nullopt;
    const auto state = android::base::Trim(std::string(buffer, size));
    if (state == "not attached") return false;
    if (state == "attached" || state == "powered" || state == "default" ||
        state == "addressed" || state == "configured" || state == "suspended") return true;
    return std::nullopt;
}

class UsbPort final : public IUsb {
public:
    void monitor() {
        std::thread([this] {
            for (;;) {
                android::base::unique_fd fd(open(kState, O_RDONLY | O_CLOEXEC));
                if (fd.ok()) {
                    pollfd event = {fd.get(), POLLPRI, 0};
                    auto previous = connected(fd.get());
                    for (;;) {
                        if (TEMP_FAILURE_RETRY(poll(&event, 1, -1)) < 0 ||
                            (event.revents & (POLLHUP | POLLNVAL))) break;
                        const auto current = connected(fd.get());
                        if (!current) break;
                        if (current != previous) queryPortStatus().isOk();
                        previous = current;
                    }
                }
                sleep(1);
            }
        }).detach();
    }

    Return<void> setCallback(const sp<IUsbCallback>& callback) override {
        std::lock_guard<std::mutex> lock(mLock);
        mCallback = callback;
        return Void();
    }

    Return<void> queryPortStatus() override {
        std::lock_guard<std::mutex> lock(mLock);
        if (!mCallback) return Void();
        android::base::unique_fd fd(open(kState, O_RDONLY | O_CLOEXEC));
        const auto state = connected(fd.get());
        android::hardware::hidl_vec<PortStatus> ports;
        if (state) {
            ports.resize(1);
            auto& port = ports[0];
            port.portName = kPort;
            port.supportedModes = PortMode::UFP;
            port.currentMode = *state ? PortMode::UFP : PortMode::NONE;
            port.currentPowerRole = *state ? PortPowerRole::SINK : PortPowerRole::NONE;
            port.currentDataRole = *state ? PortDataRole::DEVICE : PortDataRole::NONE;
            port.canChangeMode = false;
            port.canChangePowerRole = false;
            port.canChangeDataRole = false;
        }
        mCallback->notifyPortStatusChange(ports, state ? Status::SUCCESS : Status::ERROR).isOk();
        return Void();
    }

    Return<void> switchRole(const android::hardware::hidl_string& name,
                            const PortRole& role) override {
        std::lock_guard<std::mutex> lock(mLock);
        if (mCallback)
            mCallback->notifyRoleSwitchStatus(name, role,
                    name == kPort ? Status::ERROR : Status::INVALID_ARGUMENT).isOk();
        return Void();
    }

private:
    std::mutex mLock;
    sp<IUsbCallback> mCallback;
};
}  // namespace

int main() {
    android::hardware::configureRpcThreadpool(1, true);
    sp<UsbPort> service = new UsbPort();
    if (service->registerAsService() != android::OK) return 1;
    service->monitor();
    android::hardware::joinRpcThreadpool();
    return 1;
}
