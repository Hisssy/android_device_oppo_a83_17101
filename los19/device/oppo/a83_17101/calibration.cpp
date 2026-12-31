// A83 A.40 -> LOS 19.1. init supplies short-lived read-only stock mounts.
#define LOG_TAG "A83Calibration"
#include <cutils/properties.h>
#include <dirent.h>
#include <fcntl.h>
#include <log/log.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/sysmacros.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

using std::string;
using Bytes = std::vector<unsigned char>;
static const string nv = "/mnt/vendor/a83_nv", pf = "/mnt/vendor/a83_pf";
static const string tree = "nvdata/md/NVRAM", bt = "nvdata/APCFG/APRDEB/BT_Addr";
static const string sbp = "nvdata/APCFG/APRDCL/MD_SBP", ld = "protect_f/md/LD40_001";
static size_t files, bytes;

static void check(bool ok, int line) {
    if (!ok) {
        ALOGE("Calibration check failed at line %d (errno %d); withholding NVRAM", line, errno);
        exit(1);
    }
}
#define REQUIRE(cond) check((cond), __LINE__)

static bool exists(const string& path, bool dir = false, off_t size = 0) {
    struct stat st;
    if (lstat(path.c_str(), &st)) {
        REQUIRE(errno == ENOENT);
        return false;
    }
    if (dir) REQUIRE(S_ISDIR(st.st_mode));
    else REQUIRE(S_ISREG(st.st_mode) && st.st_nlink == 1 && st.st_size > 0 &&
                 (!size || size == st.st_size));
    return true;
}

static void mountCheck(const string& path, dev_t expected, bool ro) {
    struct stat st;
    struct statvfs fs;
    REQUIRE(!stat(path.c_str(), &st) && st.st_dev == expected);
    REQUIRE(!statvfs(path.c_str(), &fs) && bool(fs.f_flag & ST_RDONLY) == ro);
}

static Bytes readRecord(const string& path, size_t size = 0) {
    int fd = open(path.c_str(), O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    struct stat st;
    REQUIRE(fd >= 0 && !fstat(fd, &st) && S_ISREG(st.st_mode));
    REQUIRE(st.st_size >= 0 && st.st_size <= 8 * 1024 * 1024 &&
            (!size || size == size_t(st.st_size)));
    Bytes data(st.st_size);
    for (size_t n = 0; n < data.size();) {
        ssize_t r = TEMP_FAILURE_RETRY(read(fd, data.data()+n, data.size()-n));
        REQUIRE(r > 0);
        n += r;
    }
    REQUIRE(!close(fd));
    return data;
}

static void directory(const string& path, bool radio) {
    if (exists(path, true)) return;
    REQUIRE(!mkdir(path.c_str(), 0700));
    REQUIRE(!chmod(path.c_str(), radio ? 0770 : 0771));
    REQUIRE(!chown(path.c_str(), radio ? 1001 : 0, radio ? 1001 : 1000));
}

static void save(const string& path, const Bytes& data, bool radio) {
    const string tmp = path + ".a83-new";
    REQUIRE(!unlink(tmp.c_str()) || errno == ENOENT);
    int fd = open(tmp.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    REQUIRE(fd >= 0);
    for (size_t n = 0; n < data.size();) {
        ssize_t w = TEMP_FAILURE_RETRY(write(fd, data.data()+n, data.size()-n));
        REQUIRE(w > 0);
        n += w;
    }
    if (path != "WIFI") {
        REQUIRE(!fchmod(fd, 0660));
        REQUIRE(!fchown(fd, radio ? 1001 : 0, radio ? 1001 : 1000));
    }
    REQUIRE(!fsync(fd) && !close(fd));
    REQUIRE(readRecord(tmp) == data);
    REQUIRE(!rename(tmp.c_str(), path.c_str()));
}

static void copyTree(const string& src, const string& dst, unsigned depth) {
    REQUIRE(depth < 8 && exists(src, true));
    directory(dst, true);
    DIR* d = opendir(src.c_str());
    REQUIRE(d);
    for (;;) {
        errno = 0;
        dirent* e = readdir(d);
        if (!e) { REQUIRE(!errno); break; }
        string name(e->d_name);
        if (name == "." || name == "..") continue;
        const string from = src + "/" + name, to = dst + "/" + name;
        struct stat st;
        REQUIRE(!lstat(from.c_str(), &st));
        if (S_ISDIR(st.st_mode)) copyTree(from, to, depth+1);
        else {
            REQUIRE(S_ISREG(st.st_mode) && ++files <= 4096);
            Bytes data = readRecord(from);
            bytes += data.size();
            REQUIRE(bytes <= 32 * 1024 * 1024);
            save(to, data, true);
        }
    }
    REQUIRE(!closedir(d));
}

static bool blank(const Bytes& b) {
    return std::all_of(b.begin(), b.begin()+110, [](unsigned char x){ return x == 0; });
}

static Bytes bluetooth() {
    Bytes b = readRecord(nv + "/APCFG/APRDEB/BT_Addr", 66);
    b.resize(6);
    REQUIRE(b != Bytes(6, 0) && b != Bytes(6, 255));
    // Volla 112-byte record: retain only the handset address and use HAL defaults.
    b.insert(b.end(), {0x60,0,0x23,0x10,0,0,7,0x80,0,6,7,7,3,0x40,31,0x40,31,0,4,0x80,0,255,255,255});
    b.resize(110);
    unsigned char sum = 0;
    for (size_t i = 0; i < 110; i += 2) sum = (sum + b[i]) ^ b[i+1];
    b.insert(b.end(), {0xaa, sum});
    return b;
}

// A.40 and the vendor library both use LID 52, version 000.
// Keep GPS optional: missing or invalid factory data must not block the modem.
static const string gps = "nvdata/APCFG/APRDEB/GPS";

static bool gpsMissing() {
    struct stat st;
    return lstat(gps.c_str(), &st) < 0 && errno == ENOENT;
}

static void seedGps() {
    if (!gpsMissing()) return;
    unsigned char record[55];
    int fd = open((nv + "/APCFG/APRDEB/GPS").c_str(), O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) {
        ALOGW("No stock GPS record; keeping receiver defaults");
        return;
    }
    ssize_t n = TEMP_FAILURE_RETRY(read(fd, record, sizeof(record)));
    close(fd);
    unsigned char sum = 0;
    if (n == 54) {
        for (int i = 0; i < 52; i += 2) sum = (sum + record[i]) ^ record[i+1];
    }
    if (n != 54 || record[52] != 0xaa || record[53] != sum ||
            memcmp(record, "/dev/stpgps", sizeof("/dev/stpgps"))) {
        ALOGW("Ignoring incompatible GPS record");
        return;
    }
    save(gps, Bytes(record, record + n), false);
    ALOGI("Imported GPS calibration");
}

static bool complete() {
    if (!exists(tree, true)) return false;
    REQUIRE(exists(tree+"/INFO_FILE") && exists(tree+"/CALIBRAT", true));
    return exists(ld, false, 19264) && exists(sbp, false, 26) && exists("WIFI", false, 1026)
        && exists(bt, false, 112) && !blank(readRecord(bt, 112));
}

int main(int argc, char** argv) {
    umask(0077);
    REQUIRE(!chdir("/data/vendor/modem"));
    mountCheck(".", makedev(259, 4), false);
    for (auto path : {"nvdata", "nvdata/md", "protect_f", "protect_f/md"})
        REQUIRE(exists(path, true));
    for (auto path : {"nvdata/APCFG", "nvdata/APCFG/APRDCL", "nvdata/APCFG/APRDEB"})
        directory(path, false);
    if (complete() && !gpsMissing()) {
        ALOGI("Working copies ready; skipping stock mounts");
    } else if (argc == 1) {
        return property_set("vendor.a83.calibration", "missing") != 0;
    } else {
        REQUIRE(argc == 2 && !strcmp(argv[1], "--seed"));
        mountCheck(nv, makedev(179, 12), true);
        if (complete()) {
            seedGps();
            return property_set("vendor.a83.calibration", "ready") != 0;
        }
        mountCheck(pf, makedev(179, 14), true);
        for (auto path : {"/md", "/md/NVRAM", "/APCFG", "/APCFG/APRDCL", "/APCFG/APRDEB"})
            REQUIRE(exists(nv+path, true));
        REQUIRE(exists(pf+"/md", true));
        const auto cal = readRecord(pf+"/md/LD40_001", 19264);
        const auto sim = readRecord(nv+"/APCFG/APRDCL/MD_SBP", 26);
        const auto wifi = readRecord(nv+"/APCFG/APRDEB/WIFI", 1026);
        const auto addr = bluetooth();
        if (!exists(tree, true)) {
            const string stage = tree + ".a83-new";
            copyTree(nv+"/md/NVRAM", stage, 0);
            REQUIRE(exists(stage+"/INFO_FILE") && exists(stage+"/CALIBRAT", true));
            REQUIRE(!rename(stage.c_str(), tree.c_str()));
        }
        if (!exists(ld, false, 19264)) save(ld, cal, true);
        if (!exists(sbp, false, 26)) save(sbp, sim, false);
        if (!exists("WIFI", false, 1026)) save("WIFI", wifi, false);
        if (!exists(bt, false, 112) || blank(readRecord(bt, 112))) save(bt, addr, false);
        REQUIRE(complete());
        seedGps();
        ALOGI("Prepared local calibration; %zu modem files copied", files);
    }
    return property_set("vendor.a83.calibration", "ready") != 0;
}
