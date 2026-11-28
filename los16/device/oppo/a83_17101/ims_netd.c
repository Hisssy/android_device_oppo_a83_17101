#include <android/log.h>
#include <android/multinetwork.h>
#include <errno.h>
#include <stdlib.h>
#include <sys/system_properties.h>
#include <unistd.h>

static int bind_network(unsigned int netid, int fd) {
    // Android 9 encodes nonzero network IDs in the high half of the handle.
    net_handle_t handle = netid ? ((net_handle_t)netid << 32) | 0xcafed00du
                                : NETWORK_UNSPECIFIED;
    int result = android_setsocknetwork(handle, fd);
    return result < 0 ? -errno : result;
}

int setNetworkForSocket(unsigned int netid, int fd) {
    // The A.40 modem reports a legacy IMS fwmark before Android assigns a netId.
    if (netid != 0x000f000au) {
        return bind_network(netid, fd);
    }

    for (int attempt = 0; attempt < 30; ++attempt) {
        char value[PROP_VALUE_MAX];
        if (__system_property_get("vendor.a83.ims_netid", value) > 0) {
            char *end;
            unsigned long selected = strtoul(value, &end, 10);
            if (*end == '\0' && selected >= 100 && selected <= 64511) {
                int result = bind_network((unsigned int)selected, fd);
                if (result != -ENONET) {
                    __android_log_print(ANDROID_LOG_INFO, "A83ImsBind",
                                        "netid=%lu result=%d", selected, result);
                    return result;
                }
            }
        }
        usleep(50000);
    }
    __android_log_print(ANDROID_LOG_WARN, "A83ImsBind", "IMS network unavailable");
    return -ENONET;
}
