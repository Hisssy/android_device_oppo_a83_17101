// SPDX-License-Identifier: Apache-2.0
#define _REALLY_INCLUDE_SYS__SYSTEM_PROPERTIES_H_
#include <sys/_system_properties.h>
#include <sys/sysinfo.h>
#include <cstdint>
#include <string>

#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/properties.h>
#include <android-base/strings.h>

#include "variants.h"

namespace {
using android::base::GetProperty;
using std::string;

int readField(const char* field) {
    string value;
    int number;
    if (!android::base::ReadFileToString(string("/proc/oppoVersion/") + field, &value) ||
        !android::base::ParseInt(android::base::Trim(value), &number, 0)) return -1;
    return number;
}

// Only change build defaults already loaded by second-stage init. The public
// product properties and fingerprint are derived immediately after this hook.
void replace(const string& key, const string& value) {
    auto* pi = const_cast<prop_info*>(__system_property_find(key.c_str()));
    if (!pi) return;
    auto old = GetProperty(key, "");
    if (old == value) return;
    if (old.size() >= PROP_VALUE_MAX || value.size() >= PROP_VALUE_MAX ||
        __system_property_update(pi, value.c_str(), value.size()) != 0) {
        LOG(ERROR) << "A83: unable to update " << key;
    }
}

void apply(const a83::Variant& v) {
    for (string part : {"", "system.", "system_ext.", "vendor.", "vendor_dlkm.",
                        "odm.", "odm_dlkm.", "product."}) {
        const string prefix = "ro.product." + part;
        replace(prefix + "name", v.device);
        replace(prefix + "device", v.device);
        replace(prefix + "model", v.model);
        const string key = "ro." + part + "build.fingerprint";
        const string fp = GetProperty(key, "");
        const string base = "OPPO/A83/A83:";
        if (android::base::StartsWith(fp, base)) {
            replace(key, string("OPPO/") + v.device + "/" + v.device + ":" + fp.substr(base.size()));
        }
    }
}

void memoryDefaults() {
    struct sysinfo info {};
    if (sysinfo(&info) != 0) return;
    const auto ram = static_cast<uint64_t>(info.totalram) * info.mem_unit;
    if (!ram || ram >= 2560ULL * 1024 * 1024) return;
    // 2 GiB class: phone-xhdpi-2048 defaults. Persistent user settings load later.
    replace("dalvik.vm.heapstartsize", "8m");
    replace("dalvik.vm.heaptargetutilization", "0.75");
    replace("dalvik.vm.heapminfree", "512k");
    replace("dalvik.vm.heapmaxfree", "8m");
    replace("persist.sys.a83.zram_mb", "512");
}
}  // namespace

void vendor_load_properties() {
    if (GetProperty("ro.product.board", "") != "full_oppo6763_17101" ||
        GetProperty("ro.product.system.device", "") != "A83") return;
    const int project = readField("prjVersion");
    const int op = readField("operatorName");
    const auto* variant = a83::lookup(project, op);
    LOG(INFO) << "A83: project=" << project << " operator=" << op
              << " pcb=" << readField("pcbVersion") << " modem=" << readField("modemType")
              << " profile=" << (variant ? variant->profile : 0);
    if (!variant) return;
    apply(*variant);
    memoryDefaults();
}
