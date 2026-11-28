#!/usr/bin/env bash
set -euo pipefail

profile=${1:-legacy-usb}
if [[ $# -gt 1 || ( $profile != base && $profile != legacy-usb && $profile != legacy-uart && $profile != a83 && $profile != a83-stock ) ]]; then
    printf 'Usage: %s [base|legacy-usb|legacy-uart|a83|a83-stock]\n' "$0" >&2
    exit 2
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
kernel="$root/kernel"
out="$root/out/a83"
gcc="$root/twrp/nougat/prebuilts/gcc/linux-x86"
cross64="$gcc/aarch64/aarch64-linux-android-4.9/bin/aarch64-linux-android-"
cross32="$gcc/arm/arm-linux-androideabi-4.9/bin/arm-linux-androideabi-"
python2="$root/toolchains/twrp-host/python2/bin/python2"
openssl_headers=/usr/include/openssl-3
openssl_crypto=/usr/lib/libcrypto.so.3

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
args=(
    -C "$kernel" O="$out" ARCH=arm64
    CROSS_COMPILE="$cross64" CROSS_COMPILE_ARM32="$cross32"
    python="$python2"
    'HOSTCFLAGS=-Wall -Wmissing-prototypes -Wstrict-prototypes -O2 -fomit-frame-pointer -std=gnu89 -fcommon'
    HOSTCFLAGS_extract-cert.o="-I$openssl_headers"
    HOSTLOADLIBES_extract-cert="$openssl_crypto"
)

make "${args[@]}" k63v2_64_bsp_defconfig
if [[ $profile != base ]]; then
    "$kernel/scripts/config" --file "$out/.config" --disable USB_CONFIGFS \
        --enable USB_G_ANDROID --set-str LOCALVERSION -a83
    if [[ $profile == legacy-uart ]]; then
        "$kernel/scripts/config" --file "$out/.config" --enable SERIAL_MTK_EARLY_CONSOLE
    elif [[ $profile == a83 || $profile == a83-stock ]]; then
        "$kernel/scripts/config" --file "$out/.config" \
            --disable USB_C_SWITCH --disable TCPC_CLASS \
            --disable PRIZE_WIRELESS_RECEIVER_MAXIC_MT5715
        if [[ $profile == a83-stock ]]; then
            "$kernel/scripts/config" --file "$out/.config" \
                --disable MICROTRUST_TEE_SUPPORT --enable TRUSTONIC_TEE_SUPPORT \
                --set-str TRUSTONIC_TEE_VERSION 311c --disable FT9362_FINGERPRINT_TEE \
                --set-str CUSTOM_KERNEL_LCM oppo17051_tianma_ft8006m_720p_dsi_vdo \
                --set-str MTK_GPU_VERSION 'mali bifrost r8p0' \
                --disable TOUCHSCREEN_MTK_HX83112 --enable TOUCHSCREEN_MTK_FOCALTECH_TS_V3 \
                --enable MTK_GED_A40 --enable MMC_A83_DEVINFO --enable MTK_A83_PROJECT_INFO \
                --enable KEYBOARD_GPIO \
                --disable MTK_BMI160_I2C --disable MTK_BMI160GY_I2C \
                --disable MTK_BMI160_STC --enable MTK_LIS3DH_NEW \
                --disable MTK_STK3332_V2000 --enable MTK_APDS9921_A83 \
                --disable MTK_AFX133 --enable MTK_AKM09911 \
                --disable MTK_FLASHLIGHT_MT6370 --enable MTK_FLASHLIGHT_LM3642 \
                --enable MTK_IMGSENSOR_A83 \
                --set-str CUSTOM_KERNEL_IMGSENSOR 'ov13855_mipi_raw s5k4h7yx_mipi_raw'
        fi
    fi
    make "${args[@]}" olddefconfig
    grep -qx 'CONFIG_USB_G_ANDROID=y' "$out/.config"
fi
if [[ $profile == legacy-uart ]]; then
    grep -qx 'CONFIG_SERIAL_MTK_EARLY_CONSOLE=y' "$out/.config"
elif [[ $profile == a83 || $profile == a83-stock ]]; then
    if grep -Eq '^CONFIG_(USB_C_SWITCH|TCPC_CLASS|PRIZE_WIRELESS_RECEIVER_MAXIC_MT5715)=[ym]$' "$out/.config"; then
        printf 'The A83 profile must use its wired PMIC charger path.\n' >&2
        exit 1
    fi
fi
if [[ $profile == a83-stock ]]; then
    grep -qx 'CONFIG_TRUSTONIC_TEE_SUPPORT=y' "$out/.config"
    grep -qx 'CONFIG_TRUSTONIC_TEE_VERSION="311c"' "$out/.config"
    grep -qx 'CONFIG_CUSTOM_KERNEL_LCM="oppo17051_tianma_ft8006m_720p_dsi_vdo"' "$out/.config"
    grep -qx 'CONFIG_MTK_GPU_VERSION="mali bifrost r8p0"' "$out/.config"
    grep -qx 'CONFIG_MTK_GED_A40=y' "$out/.config"
    grep -qx 'CONFIG_MMC_A83_DEVINFO=y' "$out/.config"
    grep -qx 'CONFIG_MTK_A83_PROJECT_INFO=y' "$out/.config"
    grep -qx 'CONFIG_TOUCHSCREEN_MTK_FOCALTECH_TS_V3=y' "$out/.config"
    grep -qx 'CONFIG_KEYBOARD_GPIO=y' "$out/.config"
    grep -qx 'CONFIG_MTK_IMGSENSOR_A83=y' "$out/.config"
    if grep -Eq '^CONFIG_MICROTRUST_TEE_SUPPORT=[ym]$' "$out/.config"; then
        printf 'The A.40 profile must use Trustonic TEE.\n' >&2
        exit 1
    fi
fi
make "${args[@]}" -j"${A83_KERNEL_JOBS:-12}" Image.gz dtbs mediatek/a83_17101.dtb
sha256sum "$out/.config" "$out/arch/arm64/boot/Image.gz" \
    "$out/arch/arm64/boot/dts/mediatek/"{mt6763,k63v2_64_bsp,a83_17101}.dtb
