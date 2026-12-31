#include <aidl/android/hardware/memtrack/BnMemtrack.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <cerrno>
#include <fstream>
#include <unistd.h>

namespace {

using namespace aidl::android::hardware::memtrack;

class A83Memtrack final : public BnMemtrack {
public:
    ndk::ScopedAStatus getMemory(int32_t pid, MemtrackType type,
                                std::vector<MemtrackRecord>* records) override {
        records->clear();
        if (pid < 0)
            return ndk::ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        switch (type) {
            case MemtrackType::GL:
                break;
            case MemtrackType::GRAPHICS:
            case MemtrackType::OTHER:
            case MemtrackType::MULTIMEDIA:
            case MemtrackType::CAMERA:
                // The Mali endpoint counts native GL pages only, never imported DMA-BUFs.
                return ndk::ScopedAStatus::ok();
            default:
                return ndk::ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
        }

        std::ifstream input("/proc/mali/memtrack_gl");
        if (!input.is_open())
            return ndk::ScopedAStatus::fromServiceSpecificErrorWithMessage(
                    EIO, "Cannot read Mali native page counters");

        int32_t owner;
        int64_t pages;
        int64_t total = 0;
        while (input >> owner >> pages) {
            if (pid == 0 || pid == owner)
                total += pages;
        }
        if (input.bad() || !input.eof())
            return ndk::ScopedAStatus::fromServiceSpecificError(EIO);

        MemtrackRecord record;
        record.sizeInBytes = total * sysconf(_SC_PAGESIZE);
        record.flags = MemtrackRecord::FLAG_SMAPS_UNACCOUNTED
                | MemtrackRecord::FLAG_PRIVATE | MemtrackRecord::FLAG_SYSTEM;
        records->push_back(record);
        return ndk::ScopedAStatus::ok();
    }

    ndk::ScopedAStatus getGpuDeviceInfo(std::vector<DeviceInfo>* devices) override {
        *devices = {{.id = 0, .name = "mali0"}};
        return ndk::ScopedAStatus::ok();
    }
};

}  // namespace

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<A83Memtrack>();
    const std::string instance = std::string(A83Memtrack::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK)
        return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
