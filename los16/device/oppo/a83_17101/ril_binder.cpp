#define LOG_TAG "A83RilBinder"
#include <binder/ProcessState.h>
#include <log/log.h>

__attribute__((constructor)) static void initialize_ril_binder()
{
    // RFX requests this driver after RIL registration has already started.
    const auto binder = android::ProcessState::initWithDriver("/dev/vndbinder");
    ALOGI("RIL Binder driver: %s", binder->getDriverName().string());
}
