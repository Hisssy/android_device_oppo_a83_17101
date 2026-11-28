#define LOG_TAG "A83RadioReady"

#include <cutils/properties.h>
#include <log/log.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
    const int md_ready = 4;  // CCCI's READY state in the modem boot status.
    for (int attempt = 0; attempt < 120; ++attempt) {
        FILE *status = fopen("/sys/kernel/ccci/boot", "re");
        if (status) {
            int state = -1;
            int scanned = fscanf(status, "md1:%d", &state);
            fclose(status);
            if (scanned == 1 && state == md_ready) {
                ALOGI("MD1 is READY");
                return property_set("vendor.a83.radio_ready", "1") != 0;
            }
        }
        usleep(250000);
    }
    ALOGE("Timed out waiting for MD1 READY");
    return 1;
}
