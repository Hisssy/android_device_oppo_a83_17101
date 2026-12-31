#!/usr/bin/env bash
# Re-sign Android target files, then wrap the signed images and matched SAR boot.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
source "$root/tools/a83/los19-paths.sh"
a83_los19_paths "$root"
export OUT_DIR="$out" PYTHONDONTWRITEBYTECODE=1
host=$out/host/linux-x86
product=$out/target/product/a83_17101
keys=$(realpath "${A83_KEYS:-$HOME/.android-certs/a83_17101}")
tf=$(realpath "${1:?user target-files ZIP required}")
output=$(realpath -m "${2:?output ZIP required}")
pack_options=()
case ${A83_VENDOR_LAYOUT:-partition} in
    partition) boot=$product/boot-sar-emmc.img ;;
    integrated) boot=$product/boot-sar-emmc-integrated.img
                pack_options+=(--integrated) ;;
    *) echo "Invalid A83_VENDOR_LAYOUT" >&2; exit 1 ;;
esac
[[ ! -e $output && -s $boot ]]
for name in releasekey platform media shared networkstack osulogin wifi-resources connectivity-resources; do
    [[ -s $keys/$name.pk8 && -s $keys/$name.x509.pem ]]
done
tmp=$(mktemp -d "$(dirname "$output")/sign.XXXXXXXX")
trap 'rm -r -- "$tmp"' EXIT
export PATH="$src/prebuilts/jdk/jdk11/linux-x86/bin:$host/bin:$root/toolchains/twrp-host/bin:$PATH"
cd "$src"
unzip -p "$tf" SYSTEM/build.prop >"$tmp/props"
grep -qx ro.build.type=user "$tmp/props"
grep -qx ro.debuggable=0 "$tmp/props"
# A83ImsService is staged as PRESIGNED using the development platform key.
sign_target_files_apks -p "$host" --signapk_shared_library_path "$out/soong/host/linux-x86/lib64" -o -d "$keys" -e "A83ImsService.apk=$keys/platform" \
    -e "OsuLogin.apk=$keys/osulogin" -e "ServiceWifiResources.apk=$keys/wifi-resources" \
    -e "ServiceConnectivityResources.apk=$keys/connectivity-resources" \
    "$tf" "$tmp/signed.zip"
python3 "$root/tools/a83/check-los19-target.py" "$tmp/signed.zip" "$boot" "$keys"
unzip -p "$tmp/signed.zip" SYSTEM/build.prop >"$tmp/props"
grep -qx ro.build.tags=release-keys "$tmp/props"
unzip -p "$tmp/signed.zip" SYSTEM/priv-app/A83ImsService/A83ImsService.apk >"$tmp/ims.apk"
apksigner verify --print-certs "$tmp/ims.apk" >"$tmp/ims.cert"
digest=$(openssl x509 -in "$keys/platform.x509.pem" -outform DER | sha256sum)
grep -Fq "SHA-256 digest: ${digest%% *}" "$tmp/ims.cert"
unzip -p "$tmp/signed.zip" IMAGES/system.img >"$tmp/system.img"
unzip -p "$tmp/signed.zip" IMAGES/vendor.img >"$tmp/vendor.img"
cp "$boot" "$tmp/"
"$root/tools/a83/pack-los19-emmc.py" --product "${pack_options[@]}" "$tmp" "$tmp/unsigned.zip"
java -Xmx3g -Djava.library.path="$out/soong/host/linux-x86/lib64" \
    -jar "$host/framework/signapk.jar" -w "$keys/releasekey.x509.pem" "$keys/releasekey.pk8" \
    "$tmp/unsigned.zip" "$tmp/final.zip"
"$root/tools/a83/verify-ota.py" "$keys/releasekey.x509.pem" "$tmp/final.zip"
mv "$tmp/final.zip" "$output"
