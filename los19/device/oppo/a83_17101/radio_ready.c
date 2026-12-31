#define LOG_TAG "A83RadioReady"

#include <cutils/properties.h>
#include <log/log.h>
#include <stdio.h>
#include <unistd.h>
#include <string.h>
#include <sys/stat.h>

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "--check")) {
        struct stat st;
        if (stat("/mnt/vendor/protect_f/md/LD40_001", &st) ||
            !S_ISREG(st.st_mode) || st.st_size != 19264 ||
            stat("/mnt/vendor/nvdata/md/NVRAM/INFO_FILE", &st) ||
            !S_ISREG(st.st_mode) || st.st_size == 0 ||
            stat("/mnt/vendor/nvdata/md/NVRAM/CALIBRAT", &st) ||
            !S_ISDIR(st.st_mode)) {
            ALOGE("Modem working copy incomplete; skipping MD1 startup");
            return 1;
        }
        return property_set("vendor.a83.radio_ready", "provisioned") != 0;
    }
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
