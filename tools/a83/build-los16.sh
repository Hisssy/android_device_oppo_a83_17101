#!/usr/bin/env bash
set -eo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
: "${A83_LOS_KERNEL:?Set A83_LOS_KERNEL to the absolute path of the A83 Mali r14p0 Image.gz}"
[[ $A83_LOS_KERNEL == /* && -r $A83_LOS_KERNEL ]]
if [[ ${A83_LOS_SYSTEM_AS_ROOT:-0} == 1 ]]; then
    : "${A83_SAR_BASELINE_BOOT:?Set A83_SAR_BASELINE_BOOT to the archived A83 boot image}"
    [[ $A83_SAR_BASELINE_BOOT == /* && -r $A83_SAR_BASELINE_BOOT ]]
    export A83_LOS_STORAGE=${A83_LOS_STORAGE:-sd}
fi
cd -- "${1:-$root/out/los16}"
[[ $(git -C .repo/manifests rev-parse HEAD) == e56f933c20b428410d1c53f41e6c0986880cb362 ]]
"$root/toolchains/repo/repo" manifest -r -o "$PWD/a83-source.xml"
cmp "$root/los16/a83-source.xml" "$PWD/a83-source.xml"
python3 "$root/tools/a83/prepare-los16.py" "$PWD"

export PATH="$root/toolchains/twrp-host/python2/bin:$root/toolchains/twrp-host/bin:$PATH"
export LD_LIBRARY_PATH="$root/toolchains/twrp-host/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
source build/envsetup.sh
lunch lineage_a83_17101-userdebug
dest=${ANDROID_PRODUCT_OUT:?}
if [[ ${A83_LOS_SYSTEM_AS_ROOT:-0} == 1 ]]; then
    m -j"${A83_BUILD_JOBS:-8}" init systemimage vendorimage
    sar_mode=pie
    if [[ $A83_LOS_STORAGE == emmc ]]; then sar_mode=pie-emmc; fi
    python3 "$root/tools/a83/pack-sar-boot.py" "$A83_SAR_BASELINE_BOOT" "$dest/root/init" \
        "${ANDROID_HOST_OUT:?}/bin/mkbootfs" "$sar_mode" "$dest/boot-sar-$A83_LOS_STORAGE.img"
    exit
fi

m -j"${A83_BUILD_JOBS:-8}" bootimage systemimage vendorimage
python3 - "$dest/boot.img" "$dest/boot-partition.img" <<'PY'
from pathlib import Path
import struct
import sys

image = Path(sys.argv[1]).read_bytes()
assert image.startswith(b"ANDROID!") and len(image) <= 32 * 1024 * 1024
kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second_size, _, tags, page, version = (
    struct.unpack_from("<9I", image, 8)
)
assert (kernel_addr, ramdisk_addr, tags, page, version) == (0x40080000, 0x55000000, 0x54000000, 2048, 0)
assert kernel_size and ramdisk_size and not second_size
assert image[page:page + kernel_size] == Path("vendor/oppo/a83_17101/kernel").read_bytes()
Path(sys.argv[2]).write_bytes(image.ljust(32 * 1024 * 1024, b"\0"))
PY
sha256sum "$dest/boot-partition.img" "$dest/system.img" "$dest/vendor.img"
