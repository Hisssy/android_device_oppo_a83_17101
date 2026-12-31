#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
kernel="$root/kernel-4.9"
out="${A83_KERNEL49_OUT:-$root/out/a83-4.9}"
toolchain="${A83_KERNEL49_TOOLCHAIN:-gcc49}"
python2="$root/toolchains/twrp-host/python2/bin/python2"
openssl_headers=/usr/include/openssl-3
openssl_crypto=/usr/lib/libcrypto.so.3

if [[ ! -d $kernel ]]; then
    printf 'Missing 4.9 kernel tree: %s\n' "$kernel" >&2
    exit 1
fi

if [[ $toolchain == gcc10 ]]; then
    cross64="$root/toolchains/kernel-gcc-10.3.0/gcc-10.3.0-nolibc/aarch64-linux/bin/aarch64-linux-"
    cross32="$root/toolchains/kernel-gcc-10.3.0/gcc-10.3.0-nolibc/arm-linux-gnueabi/bin/arm-linux-gnueabi-"
elif [[ $toolchain == gcc49 ]]; then
    gcc="$root/twrp/nougat/prebuilts/gcc/linux-x86"
    cross64="$gcc/aarch64/aarch64-linux-android-4.9/bin/aarch64-linux-android-"
    cross32="$gcc/arm/arm-linux-androideabi-4.9/bin/arm-linux-androideabi-"
else
    printf 'Unsupported A83_KERNEL49_TOOLCHAIN: %s (use gcc49 or gcc10)\n' "$toolchain" >&2
    exit 2
fi

for tool in "${cross64}gcc" "${cross32}gcc" "$python2"; do
    if [[ ! -x $tool ]]; then
        printf 'Missing build tool: %s\n' "$tool" >&2
        exit 1
    fi
done
if [[ ! -r $openssl_headers/openssl/engine.h || ! -r $openssl_crypto ]]; then
    printf 'Missing OpenSSL 3 development files for extract-cert.\n' >&2
    exit 1
fi

export LC_ALL=C
export PATH="$root/toolchains/twrp-host/python2/bin:$PATH"
args=(
    -C "$kernel" O="$out" ARCH=arm64
    CROSS_COMPILE="$cross64" CROSS_COMPILE_ARM32="$cross32"
    python="$python2"
    'HOSTCFLAGS=-Wall -Wmissing-prototypes -Wstrict-prototypes -O2 -fomit-frame-pointer -std=gnu89 -fcommon'
    HOSTCFLAGS_extract-cert.o="-I$openssl_headers"
    HOSTLOADLIBES_extract-cert="$openssl_crypto"
)

make "${args[@]}" a83_17101_defconfig
make "${args[@]}" -j"${A83_KERNEL_JOBS:-12}" Image.gz-dtb dtbs
sha256sum "$out/.config" \
    "$out/arch/arm64/boot/Image.gz" \
    "$out/arch/arm64/boot/Image.gz-dtb" \
    "$out/arch/arm64/boot/dts/mediatek/a83_17101.dtb"
