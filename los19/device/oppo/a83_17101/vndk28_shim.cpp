#include <cstring>
#include <string>

namespace android {
namespace base {

// Retained for Pie (VNDK 28) vendor libraries (libnvram.so, libsysenv.so)
// whose ABI predates Android 10's std::string_view overload.
bool StartsWith(const std::string& s, const char* prefix) {
    return prefix != nullptr && std::strncmp(s.c_str(), prefix, std::strlen(prefix)) == 0;
}

}  // namespace base
}  // namespace android
