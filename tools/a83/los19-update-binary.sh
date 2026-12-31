#!/sbin/sh
set -eu
set -o pipefail
fd=$2
zip=$3
ui() {
    printf 'ui_print %s\nui_print\n' "$*" >"/proc/self/fd/$fd"
}
fail() {
    ui "A83 ERROR $*"
    exit 1
}
[ "$(getprop ro.product.board)" = full_oppo6763_17101 ] &&
[ "$(getprop ro.product.device)" = a83_17101 ] &&
[ -n "$(getprop ro.twrp.version)" ] || fail "Requires A83 17101 TWRP"
check_target() {
    dev=/dev/block/$2
    [ "$(readlink -f /dev/block/platform/bootdevice/by-name/$1)" = "$dev" ] &&
    [ -b "$dev" ] && [ "$(blockdev --getsize64 "$dev")" = "$3" ] || fail "$1 layout"
    id=$(cat "/sys/class/block/$2/dev") || fail "$1 id"
    awk -v id="$id" '$3==id {busy=1} END {exit (busy || !NR)}' /proc/self/mountinfo || fail "$1 mounted"
}
preflight() {
    check_target "$@"
    "$decoder" "$3" "$5" --check || fail "$1 map"
    ui "Checking $1"
    hash=$(unzip -p "$zip" "$1.img.zst" | sha256sum) || fail "Read $1"
    [ "${hash%% *}" = "$4" ] || fail "$1 payload"
}
flash() {
    check_target "$@"
    ui "Writing $1"
    unzip -p "$zip" "$1.img.zst" | "$decoder" "$3" "$5" "$dev" || fail "Write $1"
}
ui '+-----------------------+'
ui '|   ###   #####  #####  |'
ui '|  #   #  #   #      #  |'
ui '|  #####  #####   ####  |'
ui '|  #   #  #   #      #  |'
ui '|  #   #  #####  #####  |'
ui '|                       |'
ui '|    LineageOS 19.1     |'
ui '+-----------------------+'
ui "OPPO A83 - LineageOS 19.1 R8 RC2"
ui "Linux @KERNEL@"
ui "eMMC - @LAYOUT@ - preserving data"
[ "$(cat /sys/block/mmcblk0/device/type)" = MMC ] &&
[ "$(readlink -f /dev/block/platform/bootdevice/by-name/userdata)" = /dev/block/mmcblk0p36 ] &&
[ "$(cat /sys/class/block/mmcblk0p30/start)" = 987136 ] &&
[ "$(cat /sys/class/block/mmcblk0p34/start)" = 1097728 ] &&
[ "$(cat /sys/class/block/mmcblk0p36/start)" = 9060352 ] || fail "eMMC partition layout"
work=$(mktemp -d /tmp/a83-zstd.XXXXXX) || fail "Decoder temporary directory"
decoder=$work/a83-unzstd
trap 'rm -f "$decoder"; rmdir "$work"' EXIT
unzip -p "$zip" META-INF/com/google/android/a83-unzstd >"$decoder" || fail "Extract decoder"
hash=$(sha256sum "$decoder") || fail "Read decoder"
[ "${hash%% *}" = "@DECODER_SHA@" ] || fail "Decoder checksum"
chmod 700 "$decoder" || fail "Decoder permissions"
"$decoder" --version >/dev/null || fail "Run ARM64 decoder"
@PREFLIGHT@
[ "$1" != --check ] || exit 0
@FLASH@
sync
ui "A83 all @COUNT@ partitions written"
