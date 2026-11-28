#!/usr/bin/env python3
"""Stage the A83 build inputs in a synced LineageOS 16 checkout."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import base64
import gzip
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import zlib


def checked_file(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")
    return data


def add_cmdq_overlay_clocks(dtb):
    """Add the MT6763 overlay clock links absent from the A.40 DTB."""
    gce = "/gce@10238000"
    mmsys = "/mmsys_config@14000000"
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "a83.dtb"
        path.write_bytes(dtb)
        report = subprocess.run(["fdtdump", path], text=True, capture_output=True, check=True).stdout
        handle = max(int(value, 16) for value in re.findall(r"\bphandle = <(0x[0-9a-fA-F]+)>;", report))
        provider = subprocess.check_output(["fdtget", "-t", "x", path, mmsys, "phandle"], text=True).strip()
        parent = subprocess.check_output(["fdtget", "-t", "x", path, gce, "mmsys_config"], text=True).strip()
        if parent != provider:
            raise ValueError("A83 GCE and MMSYS clock providers do not match")
        for name, address, clock in (
            ("disp_ovl0", "14008000", "15"),
            ("disp_ovl0_2l", "14009000", "16"),
            ("disp_ovl1_2l", "1400a000", "17"),
        ):
            node = f"/{name}@{address}"
            handle += 1
            subprocess.run(["fdtput", "-t", "x", path, node, "phandle", f"{handle:x}"], check=True)
            subprocess.run(["fdtput", "-t", "x", path, node, "clocks", provider, clock], check=True)
            subprocess.run(["fdtput", "-t", "s", path, node, "clock-names", name.upper()], check=True)
            subprocess.run(["fdtput", "-t", "x", path, gce, name, f"{handle:x}"], check=True)
        return path.read_bytes()


def main():
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} LOS16_SOURCE")
    source = Path(sys.argv[1]).resolve()
    root = Path(__file__).resolve().parents[2]
    overlay = root / "los16"
    vendor = source / "vendor/oppo/a83_17101"
    device = source / "device/oppo/a83_17101"
    if not (source / ".repo").is_dir():
        raise ValueError(f"not a repo checkout: {source}")
    runs = root / "out/a83/runs"
    origins = {
        "volla": runs / "2026-11-23-238-volla9/extracted",
        "volla-vt-system": root.parent / "a83-device-backup/2026-11-26-363-vt-capability/system",
        "a40": runs / "2026-11-23-239-a40-vendor/extracted/vendor",
    }
    baseline = root.parent / "a83-device-backup/2026-11-23-236-venc-probe/boot-vt-ion.img"
    boot = checked_file(baseline, "bd0e73f198791a92ccf29c6fc1fd3b5cb94f38d7e84412bf75c09111697c222e")
    unpack = runpy.run_path(str(Path(__file__).with_name("pack-stock-boot.py")))["unpack"]
    kernel, ramdisk = unpack(boot)
    enable_camera = os.environ.get("A83_LOS_CAMERA") == "1"
    enable_ims = os.environ.get("A83_LOS_IMS") == "1"
    enable_imcb = os.environ.get("A83_LOS_IMCB") == "1"
    enable_vt = os.environ.get("A83_LOS_VT") == "1"
    if enable_imcb and not enable_ims:
        raise ValueError("A83_LOS_IMCB requires A83_LOS_IMS")
    if enable_vt and not enable_imcb:
        raise ValueError("A83_LOS_VT requires A83_LOS_IMCB")
    usb_init = "init.a83.usb-legacy.rc"
    if image := os.environ.get("A83_LOS_KERNEL"):
        config = subprocess.check_output([root / "kernel/scripts/extract-ikconfig", image], text=True)
        settings = set(config.splitlines())
        if 'CONFIG_MTK_GPU_VERSION="mali bifrost r14p0"' not in settings:
            raise ValueError("A83_LOS_KERNEL must use the Volla-matched Mali r14p0 driver")
        if "CONFIG_USB_CONFIGFS=y" in settings:
            usb_init = "init.a83.usb-configfs.rc"
        # Retain the known A83 board description from the verified boot.
        decoder = zlib.decompressobj(31)
        decoder.decompress(kernel)
        dtb = decoder.unused_data
        if not decoder.eof or not dtb.startswith(bytes.fromhex("d00dfeed")):
            raise ValueError("A.40 boot has no appended DTB")
        new_kernel = Path(image).read_bytes()
        decoder = zlib.decompressobj(31)
        uncompressed = decoder.decompress(new_kernel)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("A83_LOS_KERNEL must be a standalone Image.gz")
        if enable_camera and b"a83_camera_legacy64=\0" not in uncompressed:
            raise ValueError("the A.40 camera requires a kernel with a83_camera_legacy64")
        kernel = new_kernel + add_cmdq_overlay_clocks(dtb)
    elif enable_camera:
        raise ValueError("A83_LOS_CAMERA requires A83_LOS_KERNEL")
    vendor.mkdir(parents=True, exist_ok=True)
    (vendor / "kernel").write_bytes(kernel)
    twrp = runpy.run_path(str(Path(__file__).with_name("prepare-twrp.py")))
    ramdisk_file = twrp["ramdisk_file"]
    fuelgauge = ramdisk_file(gzip.decompress(ramdisk), "sbin/fuelgauged_static")
    if sha256(fuelgauge).hexdigest() != "39da430efa5ba49be00dc4c01ebb81ec03fd84aa966d36c28aab63fffdf85633":
        raise ValueError("unexpected A.40 fuel gauge binary")
    fuelgauge_path = vendor / "fuelgauged_static"
    fuelgauge_path.write_bytes(fuelgauge)
    adbkey = Path(os.environ.get("A83_ADB_PUBKEY", Path.home() / ".android/adbkey.pub"))
    key = adbkey.read_bytes().split(None, 1)[0]
    if len(base64.b64decode(key, validate=True)) != 524:
        raise ValueError(f"not an Android ADB RSA public key: {adbkey}")
    (vendor / "adbkey.pub").write_bytes(key + b"\n")

    patchelf = root / "toolchains/twrp-host/bin/patchelf"
    audio_libraries = {
        name: f"liba83_{name[3:]}"
        for name in ("libalsautils.so", "libtinycompress.so", "libtinyxml.so")
    }
    audio_blobs = {
        "lib/hw/audio.primary.mt6763.so",
        "lib/libaudiotoolkit_vendor.so",
        *(f"lib/{name}" for name in audio_libraries),
    }
    shutil.copytree(overlay / "device/oppo/a83_17101", device, dirs_exist_ok=True)
    storage = os.environ.get("A83_LOS_STORAGE", "sd")
    if storage not in {"sd", "emmc"}:
        raise ValueError("A83_LOS_STORAGE must be sd or emmc")
    fstab = (device / f"fstab.a83_{storage}").relative_to(source)
    copies = [
        f"{fuelgauge_path.relative_to(source)}:vendor/bin/fuelgauged_static",
        f"{(device / usb_init).relative_to(source)}:root/init.a83.usb.rc",
        f"{fstab}:root/fstab.a83",
        f"{fstab}:root/fstab.mt6763",
        f"{fstab}:vendor/etc/fstab.mt6763",
    ]
    gatekeeper = os.environ.get("A83_LOS_GATEKEEPER") == "1"
    hardware_keymaster = os.environ.get("A83_LOS_KEYMASTER") == "1"
    if hardware_keymaster and not gatekeeper:
        raise ValueError("A83_LOS_KEYMASTER requires A83_LOS_GATEKEEPER for Trustonic")
    if gatekeeper:
        tee = vendor / "trustonic"
        tee.mkdir(exist_ok=True)
        tee_files = (
            ("bin/mcDriverDaemon", "bin/mcDriverDaemon",
             "528de9ac52079b8bd5dadefcaaa9117e8dc649518903ea28a091ea200d0c900d"),
            ("lib64/hw/libMcGatekeeper.so", "lib64/hw/gatekeeper.mt6763.so",
             "fe2ff00130b6aa490199e7dca53c13acb3575750d01e9920c527a8687756f902"),
            ("app/mcRegistry/07061000000000000000000000000000.tlbin",
             "app/mcRegistry/07061000000000000000000000000000.tlbin",
             "045e36e37ea697abd8327aa88f9cb7125b437459064f0ee3fe653f9718931ae8"),
        )
        if hardware_keymaster:
            tee_files += (
                ("lib64/hw/libMcTeeKeymaster.so", "lib64/hw/keystore.mt6763.so",
                 "98a9e23e457ca5f664eae261efb9fd691f3aff345b966985030563fb09110c1b"),
                ("app/mcRegistry/0706000000000000000000000000004d.tlbin",
                 "app/mcRegistry/0706000000000000000000000000004d.tlbin",
                 "a4a9415f4d44c965f8e404b554ef47d6a9db25ad0b346d6c6ab5481f7ae55da8"),
                ("app/mcRegistry/07050000000000000000000000000000.tlbin",
                 "app/mcRegistry/07050000000000000000000000000000.tlbin",
                 "3e607df5eda62d37011fa5c910677382a5d663db9bccec1e48e84636ebd5539c"),
            )
        for relative, target, digest in tee_files:
            blob = tee / Path(relative).name
            blob.write_bytes(checked_file(origins["a40"] / relative, digest))
            copies.append(f"{blob.relative_to(source)}:vendor/{target}")
        twrp["stage_keymaster"](tee)
        for name in ("libMcClient.so", twrp["KEYMASTER_PROTOBUF"]):
            copies.append(f"{(tee / name).relative_to(source)}:vendor/lib64/{name}")
        copies.append(f"{(device / 'init.a83.tee.rc').relative_to(source)}:vendor/etc/init/init.a83.tee.rc")
        manifest = device / "manifest.xml"
        xml = manifest.read_text()
        entry = """    <hal format="hidl">
        <name>android.hardware.gatekeeper</name>
        <transport>hwbinder</transport>
        <fqname>@1.0::IGatekeeper/default</fqname>
    </hal>
"""
        if hardware_keymaster:
            instance = "        <fqname>@4.0::IKeymasterDevice/default</fqname>"
            xml = xml.replace(instance, "        <fqname>@3.0::IKeymasterDevice/default</fqname>\n" + instance)
        manifest.write_text(xml.replace("</manifest>", entry + "</manifest>"))
    blobs = (overlay / "graphics-blobs.sha256").read_text().splitlines()
    native_ims_blobs = []
    if enable_vt:
        blobs.extend((overlay / "vt-blobs.sha256").read_text().splitlines())
        manifest = device / "manifest.xml"
        entry = """    <hal format="hidl">
        <name>vendor.mediatek.hardware.videotelephony</name>
        <transport>hwbinder</transport>
        <fqname>@1.0::IVideoTelephony/default</fqname>
    </hal>
"""
        manifest.write_text(manifest.read_text().replace("</manifest>", entry + "</manifest>"))
    imcb_source = None
    if enable_imcb:
        imcb_source = os.environ.get("A83_LOS_IMCB_SOURCE", "volla")
        if imcb_source not in {"volla", "a40"}:
            raise ValueError("A83_LOS_IMCB_SOURCE must be volla or a40")
        imcb_manifest = "ims-a40-blobs.sha256" if imcb_source == "a40" else "ims-blobs.sha256"
        native_ims_blobs = (overlay / imcb_manifest).read_text().splitlines()
        blobs.extend(native_ims_blobs)
        if imcb_source == "a40":
            with (device / "sepolicy/ims_native_a83.te").open("a") as policy:
                policy.write(
                    "\nallow a83_ims_ua self:capability setgid;\n"
                    "# The A.40 IMS Stack programs IPsec after SIP authentication.\n"
                    "allow a83_ims_stack self:capability net_admin;\n"
                    "allow a83_ims_stack self:netlink_xfrm_socket "
                    "{ create bind read write nlmsg_read nlmsg_write };\n"
                    "type a83_ims_network_prop, property_type;\n"
                    "set_prop(radio, a83_ims_network_prop)\n"
                    "get_prop(a83_ims_stack, a83_ims_network_prop)\n"
                )
            with (device / "sepolicy/property_contexts").open("a") as contexts:
                contexts.write(
                    "\nvendor.a83.ims_netid u:object_r:a83_ims_network_prop:s0 exact int\n"
                    "ro.vendor.mtk_md_sbp_custom_value u:object_r:a83_nvram_prop:s0 exact int\n"
                    "persist.vendor.radio.mtk_dsbp_support u:object_r:a83_ims_prop:s0 exact bool\n"
                )
        with (device / "ueventd.mt6763.rc").open("a") as rules:
            for port in ("imsc", "imsa", "imsv", "imsdc", "imsem"):
                rules.write(f"\n/dev/ccci_{port} 0660 system radio\n")
    if os.environ.get("A83_LOS_HW_AVC") == "1":
        blobs.extend((overlay / "avc-blobs.sha256").read_text().splitlines())
        config = device / "media_codecs.xml"
        config.write_text(config.read_text().replace(
            "<MediaCodecs>\n", '<MediaCodecs>\n    <Include href="media_codecs_mtk_avc.xml" />\n',
        ))
        for name in ("mtk_omx_core.cfg", "media_codecs_mtk_avc.xml"):
            copies.append(f"{(device / name).relative_to(source)}:vendor/etc/{name}")
        with (device / "ueventd.mt6763.rc").open("a") as rules:
            rules.write("\n/dev/Vcodec 0660 mediacodec camera\n")
        with (device / "sepolicy/file_contexts").open("a") as contexts:
            contexts.write("\n/dev/Vcodec u:object_r:video_device:s0\n")
        with (device / "sepolicy/camera.te").open("a") as policy:
            policy.write("\nallow mediacodec a83_board_devinfo:file r_file_perms;\n")
    for line in blobs:
        if line.startswith("#") or not line.strip():
            continue
        origin, relative, digest = line.split()
        filename = vendor / "proprietary" / relative
        partition = "vendor"
        if origin == "volla-vt-system":
            filename = vendor / "vt-system" / relative
            partition = "system"
        data = checked_file(origins[origin] / relative, digest)
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_bytes(data)
        if origin == "a40" and line in native_ims_blobs:
            needed = subprocess.check_output([patchelf, "--print-needed", filename], text=True)
            if "libstdc++.so" in needed.splitlines():
                subprocess.run([patchelf, "--remove-needed", "libstdc++.so", filename], check=True)
            if relative == "bin/volte_stack":
                subprocess.run([
                    patchelf, "--replace-needed", "libnetd_client.so", "liba83_ims_netd.so", filename,
                ], check=True)
        if origin == "a40" and relative in {"bin/wmt_loader", "bin/wmt_launcher", "bin/psensord"}:
            # A.40 relied on liblog being loaded implicitly; Pie vendor namespaces do not.
            subprocess.run([patchelf, "--add-needed", "liblog.so", filename], check=True)
        if origin == "a40" and relative == "bin/gsm0710muxd":
            with tempfile.TemporaryDirectory() as scratch:
                symbols = Path(scratch) / "mux-symbols.txt"
                symbols.write_text("property_set a83_mux_property_set\n")
                subprocess.run([
                    patchelf, "--remove-needed", "libaed.so", "--add-needed", "liblog.so",
                    "--add-needed", "liba83_mux_props.so", "--rename-dynamic-symbols",
                    symbols, filename,
                ], check=True)
        if origin == "volla" and relative == "bin/hw/mtkfusionrild":
            subprocess.run([patchelf, "--add-needed", "liba83_ril_binder.so", filename], check=True)
        if origin == "a40" and relative == "bin/akmd09911":
            # Keep the writable compass state in the LOS vendor data directory.
            old = b"/data/misc/akmd_set.txt\0"
            new = b"/data/vendor/akmd/set\0"
            config = b"/system/etc/accstdev.txt\0"
            if data.count(old) != 1 or data.count(config) != 1:
                raise ValueError("unexpected A.40 compass calibration path")
            data = data.replace(old, new.ljust(len(old), b"\0"))
            filename.write_bytes(data.replace(config, b"/vendor/etc/accstdev.txt\0"))
            subprocess.run([patchelf, "--remove-needed", "libstdc++.so",
                            "--add-needed", "liblog.so", filename], check=True)
        if origin == "a40" and filename.name == "libGLES_mali.so":
            # The A.40 copies import no symbols from libbinder or libui. Pie's
            # libc++ supplies the C++ ABI symbols, and CallStack moved to its own VNDK library.
            subprocess.run([
                patchelf,
                "--remove-needed", "libbinder.so",
                "--remove-needed", "libui.so",
                "--remove-needed", "libstdc++.so",
                "--add-needed", "libutilscallstack.so",
                filename,
            ], check=True)
        target = relative
        if origin == "volla" and relative in audio_blobs:
            # Keep the MTK audio implementations private to their HAL.
            needed = subprocess.check_output([patchelf, "--print-needed", filename], text=True).splitlines()
            for name in needed:
                if name in audio_libraries:
                    subprocess.run([patchelf, "--replace-needed", name, audio_libraries[name], filename], check=True)
            if filename.name in audio_libraries:
                soname = audio_libraries[filename.name]
                subprocess.run([patchelf, "--set-soname", soname, filename], check=True)
                target = f"lib/{soname}"
        if origin == "a40" and relative == "etc/audio_device/oppo6763_17101/audio_device.xml":
            # The Pie HAL reads a single mixer configuration from this path.
            target = "etc/audio_device.xml"
        copies.append(f"{filename.relative_to(source)}:{partition}/{target}")
    if enable_vt:
        wrapper = root.parent / "a83-device-backup/2026-11-26-404-vilte-support/libmtk_vt_wrapper.so"
        destination = Path("lib64") / wrapper.name
        filename = vendor / "vt-system" / destination
        shutil.copyfile(wrapper, filename)
        copies.append(f"{filename.relative_to(source)}:system/{destination}")
    product = "PRODUCT_COPY_FILES += " + " \\\n    ".join(copies) + "\n"
    if gatekeeper:
        product += "PRODUCT_PACKAGES += android.hardware.gatekeeper@1.0-impl android.hardware.gatekeeper@1.0-service\n"
        product += "PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.a83.gatekeeper=1\n"
    if hardware_keymaster:
        product += "PRODUCT_PACKAGES += android.hardware.keymaster@3.0-impl android.hardware.keymaster@3.0-service\n"
    if enable_ims:
        product += "PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.vendor.md_prop_ver=1\n"
    if enable_imcb:
        product += "PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.a83.imcb=1\n"
    product += (
        f"PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.vendor.a83.ims_network_bridge={int(imcb_source == 'a40')}\n"
    )
    if imcb_source == "a40":
        product += "PRODUCT_PACKAGES += liba83_ims_netd\n"
        product += (
            "PRODUCT_DEFAULT_PROPERTY_OVERRIDES += "
            "ro.vendor.mtk_md_sbp_custom_value=9 persist.vendor.radio.mtk_dsbp_support=1\n"
        )
    if enable_vt:
        product += "PRODUCT_DEFAULT_PROPERTY_OVERRIDES += ro.a83.ims_vt=1 persist.vendor.vilte_support=1\n"
    (vendor / "graphics.mk").write_text(product)
    if enable_camera:
        stage_camera = runpy.run_path(str(Path(__file__).with_name("prepare-los16-camera.py")))["stage"]
        stage_camera(source, origins["a40"])
    else:
        (vendor / "camera.mk").unlink(missing_ok=True)

    ims = vendor / "ims"
    if enable_ims:
        backups = root.parent / "a83-device-backup"
        components = backups / "2026-11-26-350-los16-vintf-ims/components"
        package = checked_file(
            components / "ImsService.apk",
            "d869866441ae2bf588babbeb0ec3be03c9616a7a2a4eac90f1d1136d2f4d97e9",
        )
        operator = checked_file(
            backups / "2026-11-26-352-ims-runtime/operator.dex",
            "6eb6dad3fc41da103073ee406f9a2ebc32a75c2e9d3895f133ad34c2e0265b58",
        )
        shutil.copytree(overlay / "ims", ims, dirs_exist_ok=True)
        with tempfile.TemporaryDirectory() as scratch:
            unsigned = Path(scratch) / "ImsService.apk"
            unsigned.write_bytes(package)
            with ZipFile(unsigned, "a", ZIP_DEFLATED) as apk:
                if "classes2.dex" in apk.namelist():
                    raise ValueError("unexpected secondary DEX in the Volla IMS service")
                apk.writestr("classes2.dex", operator)
            security = source / "build/make/target/product/security"
            subprocess.run([
                source / "prebuilts/jdk/jdk8/linux-x86/bin/java", "-jar",
                source / "prebuilts/sdk/tools/linux/lib/apksigner.jar", "sign",
                "--key", security / "platform.pk8", "--cert", security / "platform.x509.pem",
                "--out", ims / "ImsService.apk", unsigned,
            ], check=True)
    elif ims.exists():
        shutil.rmtree(ims)

    for project, name in (
        ("system/core", "system-core-a83-emmc.patch"),
        ("system/core", "system-core-a83-sar.patch"),
        ("system/core", "system-core-a83-sensor-input.patch"),
        ("hardware/interfaces", "hardware-interfaces-a83-sensors.patch"),
        ("hardware/interfaces", "hardware-interfaces-a83-accel-delay.patch"),
        ("hardware/interfaces", "hardware-interfaces-a83-camera-result.patch"),
        ("hardware/interfaces", "hardware-interfaces-a83-camera-usage.patch"),
        ("hardware/interfaces", "hardware-interfaces-a83-camera-import.patch"),
        ("hardware/interfaces", "hardware-interfaces-a83-camera-loader.patch"),
        ("frameworks/av", "frameworks-av-a83-call-volume.patch"),
        ("frameworks/base", "frameworks-base-aapt2-rsp.patch"),
        ("frameworks/opt/net/wifi", "wifi-a83-pno-fallback.patch"),
        ("frameworks/opt/telephony", "telephony-fplmn-response.patch"),
        ("frameworks/opt/telephony", "telephony-network-scan-phone.patch"),
        ("frameworks/opt/telephony", "telephony-card-status-iccid.patch"),
        ("frameworks/opt/telephony", "telephony-a83-phone-iccid.patch"),
        ("frameworks/opt/telephony", "telephony-a83-gsm-phone-iccid.patch"),
        ("frameworks/opt/telephony", "telephony-a83-ims-without-dds.patch"),
        ("packages/providers/TelephonyProvider", "telephony-provider-apn-refresh.patch"),
        ("packages/apps/CarrierConfig", "carrierconfig-ct-volte.patch"),
        ("external/doclava", "doclava-jar-uri.patch"),
        ("external/turbine", "turbine-rsp.patch"),
        ("packages/apps/Settings", "settings-no-wifi-condition.patch"),
        ("packages/services/Telephony", "teleservice-network-scan-subscription.patch"),
        ("packages/services/Telephony", "teleservice-a83-ims-network.patch"),
    ):
        patch = overlay / "patches" / name
        apply = ["git", "-C", str(source / project), "apply"]
        if name == "telephony-card-status-iccid.patch":
            account_patch = overlay / "patches/telephony-a83-phone-iccid.patch"
            if subprocess.run(
                [*apply, "--reverse", "--check", str(account_patch)], capture_output=True,
            ).returncode == 0:
                continue
        if subprocess.run([*apply, "--reverse", "--check", str(patch)], capture_output=True).returncode:
            if name == "system-core-a83-emmc.patch":
                for previous in ("system-core-a83-sd-recovery.patch", "system-core-a83-sd.patch"):
                    old_patch = overlay / "patches" / previous
                    reverse = [*apply, "--reverse", str(old_patch)]
                    if subprocess.run([*reverse, "--check"], capture_output=True).returncode == 0:
                        subprocess.run(reverse, check=True)
            subprocess.run([*apply, "--check", str(patch)], check=True)
            subprocess.run([*apply, str(patch)], check=True)


if __name__ == "__main__":
    main()
