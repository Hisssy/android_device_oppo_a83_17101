#!/usr/bin/env bash
set -eo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
export A83_VENDOR_LAYOUT=${A83_VENDOR_LAYOUT:-partition}
export A83_LOS_STORAGE=${A83_LOS_STORAGE:-sd}
case "$A83_LOS_STORAGE:$A83_VENDOR_LAYOUT" in
    emmc:integrated|emmc:partition|sd:partition) ;;
    *) echo "Unsupported A83 storage/vendor layout" >&2; exit 1 ;;
esac
export A83_SAR_BASELINE_BOOT=${A83_KERNEL_IMAGE:-${A83_SAR_BASELINE_BOOT:-$root/out/a83-4.9/arch/arm64/boot/Image.gz-dtb}}
[[ $A83_SAR_BASELINE_BOOT == /* && -r $A83_SAR_BASELINE_BOOT ]]
if [[ ${1:-} != --inside-a83-view ]]; then
    source "$root/tools/a83/los19-paths.sh"
    a83_los19_paths "$root" "${1:-}"
    exec "$root/tools/a83/with-los19-a83.sh" "$src" \
        "$root/tools/a83/build-los19.sh" --inside-a83-view
fi
python3 "$root/tools/a83/prepare-los19.py" "$PWD"

export PATH="$root/toolchains/twrp-host/python2/bin:$root/toolchains/twrp-host/bin:$PATH"
export LD_LIBRARY_PATH="$root/toolchains/twrp-host/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
source build/envsetup.sh
targets=(init_first_stage systemimage vendorimage mkbootfs)
if [[ $A83_LOS_STORAGE == emmc ]]; then
    targets+=(out/soong/.intermediates/external/zstd/libzstd/android_recovery_arm64_armv8-a_static/libzstd.a
              out/soong/.intermediates/bionic/libc/libc/android_arm64_armv8-a_static/libc.a
              out/soong/.intermediates/bionic/libdl/libdl/android_arm64_armv8-a_static/libdl.a
              out/soong/.intermediates/bionic/libc/crtbegin_static/android_arm64_armv8-a/crtbegin_static.o)
fi
case "${A83_BUILD_VARIANT:-userdebug}" in
    userdebug) lunch lineage_a83_17101-userdebug ;;
    user) lunch lineage_a83_17101-user
          targets+=(target-files-package sign_target_files_apks apksigner checkvintf) ;;
    *) echo "Expected user or userdebug" >&2; exit 1 ;;
esac
dest=${ANDROID_PRODUCT_OUT:?}
if [[ ${A83_CHECK_ONLY:-0} == 1 ]]; then
    m -j"${A83_BUILD_JOBS:-12}" nothing
    exit 0
fi

if [[ ${A83_INIT_ONLY:-0} == 1 ]]; then
    m -j"${A83_BUILD_JOBS:-12}" init_first_stage mkbootfs
else
    if [[ ! -s $OUT_DIR/target/common/obj/JAVA_LIBRARIES/framework-minus-apex_intermediates/classes.jar ]]; then
        m -j"${A83_BUILD_JOBS:-12}" framework-minus-apex
        python3 "$root/tools/a83/prepare-los19.py" "$PWD"
    fi

    m -j"${A83_BUILD_JOBS:-12}" "${targets[@]}"
fi

boot="$dest/boot-sar-$A83_LOS_STORAGE.img"
if [[ $A83_VENDOR_LAYOUT == integrated ]]; then
    boot="$dest/boot-sar-emmc-integrated.img"
fi
python3 - "$A83_SAR_BASELINE_BOOT" "$dest/ramdisk/init" "${ANDROID_HOST_OUT:?}/bin/mkbootfs" \
    "$root/los19/device/oppo/a83_17101/fstab.a83_$A83_LOS_STORAGE" \
    "$A83_LOS_STORAGE" "$boot" <<'PY'
import gzip, hashlib, os, shutil, struct, subprocess, sys, tempfile
from pathlib import Path

PAGE_SIZE = 2048
BOOT_PARTITION_SIZE = 32 * 1024 * 1024
align = lambda n: (n + PAGE_SIZE - 1) & -PAGE_SIZE

def boot_id(kernel, ramdisk):
    d = hashlib.sha1()
    for part in (kernel, ramdisk, b"", b""):
        d.update(part)
        d.update(struct.pack("<I", len(part)))
    return d.digest().ljust(32, b"\0")

baseline, init_bin, mkbootfs, fstab, mode, output = map(Path, sys.argv[1:7])
old = baseline.read_bytes()
if old.startswith(b"\x1f\x8b"):
    # A83 boot header v0. Same load addresses, Android version and patch level as #110.
    header = bytearray(PAGE_SIZE)
    struct.pack_into("<8s10I", header, 0, b"ANDROID!", len(old), 0x40080000, 0, 0x55000000,
                     0, 0x40f78000, 0x54000000, PAGE_SIZE, 0, 301990241)
    cmd = b"bootopt=64S3,32N2,64N2 androidboot.hardware=mt6763 a83_camera_legacy64=1 buildvariant=userdebug"
    header[64:64+len(cmd)] = cmd
    old = bytes(header) + old.ljust(align(len(old)), b"\0")
assert old.startswith(b"ANDROID!")
kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second, _, tags, page, version = (
    struct.unpack_from("<9I", old, 8)
)
assert (kernel_addr, ramdisk_addr, second, tags, page, version) == (0x40080000, 0x55000000, 0, 0x54000000, PAGE_SIZE, 0)
kernel = old[PAGE_SIZE:PAGE_SIZE + kernel_size]
offset = PAGE_SIZE + align(kernel_size)

with tempfile.TemporaryDirectory(prefix="a83-los19-sar-") as scratch:
    r = Path(scratch)
    for d in ("dev", "proc", "sys", "mnt", "debug_ramdisk", "second_stage_resources", "system", "vendor", "data"):
        (r / d).mkdir()
    shutil.copyfile(init_bin, r / "init")
    (r / "init").chmod(0o750)
    shutil.copyfile(fstab, r / "fstab.a83")
    marker = "emmc-integrated" if os.environ["A83_VENDOR_LAYOUT"] == "integrated" else str(mode)
    if marker == "emmc-integrated" and b"emmc-integrated" not in init_bin.read_bytes():
        raise ValueError("missing integrated-vendor first stage")
    (r / "a83-sar").write_text(marker + "\n")
    if str(mode) == "sd":
        cid = os.environ.get("A83_SD_CID", "").lower()
        if len(cid) != 32 or any(c not in "0123456789abcdef" for c in cid):
            raise ValueError("Set A83_SD_CID to the 32-digit hexadecimal SD card CID")
        (r / "a83-sd-cid").write_text(cid)
    archive = subprocess.check_output([str(mkbootfs), str(r)])
ramdisk = gzip.compress(archive, mtime=0)
assert offset + align(len(ramdisk)) <= BOOT_PARTITION_SIZE

header = bytearray(old[:PAGE_SIZE])
if os.environ.get("A83_BUILD_VARIANT") == "user":
    cmdline = header[64:576].split(b"\0", 1)[0]
    cmdline = cmdline.replace(b"buildvariant=userdebug", b"buildvariant=user")
    header[64:576] = cmdline.ljust(512, b"\0")
struct.pack_into("<I", header, 16, len(ramdisk))
header[576:608] = boot_id(kernel, ramdisk)
output.write_bytes(header + old[PAGE_SIZE:offset] + ramdisk.ljust(align(len(ramdisk)), b"\0"))
print(f"Packed {output} ({output.stat().st_size} bytes, ramdisk={len(ramdisk)} bytes)")
PY
sha256sum "$boot"
if [[ ${A83_INIT_ONLY:-0} != 1 ]]; then
    sha256sum "$dest/system.img" "$dest/vendor.img"
fi
