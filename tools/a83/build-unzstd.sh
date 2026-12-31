#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
source "$root/tools/a83/los19-paths.sh"
a83_los19_paths "$root"
o=$out/soong/.intermediates
b=$o/bionic
a=android_arm64_armv8-a
l=$src/bionic/libc
cc=$src/prebuilts/clang/host/linux-x86/clang-r416183b/bin/clang
"$cc" --target=aarch64-linux-android31 -fuse-ld=lld -nostdlib -static -Os -s \
    -Wl,--gc-sections -isystem "$l/include" -isystem "$l/kernel/uapi" \
    -isystem "$l/kernel/uapi/asm-arm64" -isystem "$l/kernel/android/uapi" \
    -I"$src/external/zstd/lib" "$b/libc/crtbegin_static/$a/crtbegin_static.o" \
    "$root/tools/a83/a83-unzstd.c" \
    "$o/external/zstd/libzstd/android_recovery_arm64_armv8-a_static/libzstd.a" \
    "$b/libc/libc/${a}_static/libc.a" "$b/libdl/libdl/${a}_static/libdl.a" \
    "$("$cc" -print-resource-dir)/lib/linux/libclang_rt.builtins-aarch64-android.a" \
    "$b/libc/crtend_android/$a/obj/bionic/libc/arch-common/bionic/crtend.o" -o "$1"
cat "$src/external/zstd/LICENSE" "$l/NOTICE" >"$2"
