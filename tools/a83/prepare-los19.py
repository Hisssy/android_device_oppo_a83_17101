#!/usr/bin/env python3
"""Stage the A83 build inputs in a synced LineageOS 19.1 checkout."""

from hashlib import sha1, sha256
from pathlib import Path
import gzip
import os
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile
import zlib


def checked_file(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")
    return data


def adapt_ims_callbacks(source, scratch, dex):
    java = source / "prebuilts/jdk/jdk11/linux-x86/bin/java"
    smali = source / "prebuilts/extract-tools/common/smali"
    dex_path = scratch / "ims-base.dex"
    dex_path.write_bytes(dex)
    assembly = scratch / "ims-smali"
    subprocess.run([java, "-jar", smali / "baksmali.jar", "d", dex_path, "-o", assembly],
                   check=True)
    plugin = assembly / "com/mediatek/ims/plugin/impl/ImsManagerOemPluginBase.smali"
    text = plugin.read_text()
    old = ("invoke-static {p1, p2, p3}, Lcom/android/ims/ImsManager;"
           "->updateImsServiceConfig(Landroid/content/Context;IZ)V")
    # The Android 12L instance method reevaluates the current IMS capabilities.
    new = ("invoke-static {p1, p2}, Lcom/android/ims/ImsManager;"
           "->getInstance(Landroid/content/Context;I)Lcom/android/ims/ImsManager;\n"
           "    move-result-object p1\n"
           "    invoke-virtual {p1}, Lcom/android/ims/ImsManager;->updateImsServiceConfig()V")
    if text.count(old) != 1:
        raise ValueError("unexpected legacy ImsManager update callback")
    plugin.write_text(text.replace(old, new, 1))
    suppserv = assembly / "com/mediatek/ims/MtkSuppServExt.smali"
    text = suppserv.read_text()
    for kind, result, target in (
        ("get", "Ljava/lang/String;", "getPreviousSubId"),
        ("set", "V", "savePreviousSubId"),
    ):
        old = (f"invoke-static {{v0, v1, v2}}, Landroid/telephony/TelephonyManager;"
               f"->{kind}TelephonyProperty(ILjava/lang/String;Ljava/lang/String;){result}")
        new = ("iget-object v1, p0, Lcom/mediatek/ims/MtkSuppServExt;->mContext:Landroid/content/Context;\n"
               "    invoke-static {v1, v0, v2}, Lcom/android/ims/A83SuppServStore;"
               f"->{target}(Landroid/content/Context;ILjava/lang/String;){result}")
        if kind == "get":
            new = old + "\n    move-result-object v2\n    " + new
        if text.count(old) != 1:
            raise ValueError(f"unexpected supplementary service {kind} callback")
        text = text.replace(old, new, 1)
    suppserv.write_text(text)
    subprocess.run([java, "-jar", smali / "smali.jar", "a", assembly, "-o", dex_path],
                   check=True)
    return dex_path.read_bytes()


def unpack_boot_kernel_and_ramdisk(boot_bytes):
    if len(boot_bytes) < 2048 or not boot_bytes.startswith(b"ANDROID!"):
        raise ValueError("expected an Android boot image")
    kernel_size, _, ramdisk_size, _, _, _, _, page, _ = struct.unpack_from("<9I", boot_bytes, 8)
    align = lambda n: (n + page - 1) & -page
    kernel = boot_bytes[page:page + kernel_size]
    offset = page + align(kernel_size)
    ramdisk = boot_bytes[offset:offset + ramdisk_size]
    return kernel, ramdisk


def main():
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} LOS19_SOURCE")
    source = Path(sys.argv[1]).resolve()
    root = Path(__file__).resolve().parents[2]
    overlay = root / "los19"
    vendor = source / "vendor/oppo/a83_17101"
    device = source / "device/oppo/a83_17101"
    if not (source / ".repo").is_dir():
        raise ValueError(f"not a repo checkout: {source}")

    # Never fall back to modifying the common checkout on unsupported hosts.
    output = source / "out"
    if (not os.environ.get("A83_LOS_OUT") or os.environ.get("OUT_DIR") != "out"
            or not os.path.ismount(source)
            or subprocess.check_output(["findmnt", "-n", "-o", "FSTYPE", "-M", source],
                                       text=True).strip() != "overlay"
            or not output.samefile(os.environ["A83_LOS_OUT"])):
        raise SystemExit("Run prepare inside tools/a83/with-los19-a83.sh LOS_SOURCE COMMAND")
    for path in (device, vendor):
        if path.resolve() != path:
            raise ValueError(f"refusing redirected staging directory: {path}")

    runs = root / "out/a83/runs"
    origins = {
        "volla12-agps": root.parent / "a83-device-backup/2026-12-26-volla-agps/donor",
        "volla12-platform": root.parent / "a83-device-backup/2026-12-29-hal12/platform",
        "volla12-ladder": root.parent / "a83-device-backup/2026-12-28-vendor-slim-4/donor",
        "volla12-gpu": root.parent / "a83-device-backup/2026-12-17-release/graphics",
        "volla12-bt": root.parent / "a83-device-backup/2026-12-02-575-bluetooth/donor",
        "volla12-supplicant": root.parent / "a83-device-backup/2026-12-29-volla12-supplicant/donor",
        "volla12-wifi": root.parent / "a83-device-backup/2026-12-04-599-volla12-wifi/donor",
        "volla12-audio": root.parent / "a83-device-backup/2026-12-04-602-volla12-audio/after",
        "volla": runs / "2026-11-23-238-volla9/extracted",
        "volla12-hevc": root.parent / "a83-device-backup/2026-12-01-564-volla12-hevc/donor",
        "volla12-mms": root.parent / "a83-device-backup/2026-12-01-568-volla12-mms/donor",
        "a40": runs / "2026-11-23-239-a40-vendor/extracted/vendor",
    }

    # Keep the LK project node and driver in both the prebuilt and SAR boot.
    baseline_boot = Path(
        os.environ.get(
            "A83_SAR_BASELINE_BOOT",
            root.parent / "a83-device-backup/2026-12-28-rc2-cleanup/boot-r8-k110.img",
        )
    )
    boot_bytes = baseline_boot.read_bytes()
    kernel, _ = unpack_boot_kernel_and_ramdisk(boot_bytes)
    decoder = zlib.decompressobj(31)
    decoder.decompress(kernel)
    dtb = decoder.unused_data
    if not decoder.eof or not dtb.startswith(bytes.fromhex("d00dfeed")):
        raise ValueError(f"baseline boot has no appended DTB: {baseline_boot}")

    # Extract verified A.40 fuelgauged_static from the archived A.40 boot baseline.
    a40_boot = checked_file(
        root.parent / "a83-device-backup/2026-11-23-236-venc-probe/boot-vt-ion.img",
        "bd0e73f198791a92ccf29c6fc1fd3b5cb94f38d7e84412bf75c09111697c222e",
    )
    _, a40_ramdisk = unpack_boot_kernel_and_ramdisk(a40_boot)
    twrp = runpy.run_path(str(Path(__file__).with_name("prepare-twrp.py")))
    fuelgauge = twrp["ramdisk_file"](gzip.decompress(a40_ramdisk), "sbin/fuelgauged_static")
    if sha256(fuelgauge).hexdigest() != "39da430efa5ba49be00dc4c01ebb81ec03fd84aa966d36c28aab63fffdf85633":
        raise ValueError("unexpected A.40 fuel gauge binary")

    vendor.mkdir(parents=True, exist_ok=True)
    (vendor / "kernel").write_bytes(kernel)
    fuelgauge_path = vendor / "fuelgauged_static"
    fuelgauge_path.write_bytes(fuelgauge)

    patchelf = root / "toolchains/twrp-host/bin/patchelf"
    if device.exists():
        shutil.rmtree(device)
    shutil.copytree(overlay / "device/oppo/a83_17101", device, ignore=shutil.ignore_patterns("patches"))
    shutil.copyfile(root / "tools/a83/battery-log.sh", device / "battery-log.sh")

    storage = os.environ.get("A83_LOS_STORAGE", "sd")
    if storage not in {"sd", "emmc"}:
        raise ValueError("A83_LOS_STORAGE must be sd or emmc")
    tee_enabled = os.environ.get("A83_LOS_TEE", "1" if storage == "emmc" else "0")
    if tee_enabled not in {"0", "1"}:
        raise ValueError("A83_LOS_TEE must be 0 or 1")
    (device / "A83Storage.mk").write_text(
        f"A83_IMAGE_STORAGE := {storage}\nA83_USE_TEE := {tee_enabled}\n")
    if storage == "emmc":
        init_rc = device / "init.mt6763.rc"
        init_rc.write_text(init_rc.read_text().replace(
            "    start nvram_daemon", "    exec_start vendor.a83-calibration"
        ) + "\n" + (device / "init.a83.calibration.rc").read_text())
        wifi_rc = device / "init.a83.wifi-calibration.rc"
        shutil.copyfile(device / "init.a83.wifi-emmc.rc", wifi_rc)
    fstab = (device / f"fstab.a83_{storage}").relative_to(source)
    copies = [
        f"{fuelgauge_path.relative_to(source)}:vendor/bin/fuelgauged_static",
        f"{(device / 'init.a83.usb-configfs.rc').relative_to(source)}:vendor/etc/init/hw/init.a83.usb.rc",
        f"{fstab}:vendor/etc/fstab.mt6763",
    ]

    blobs = (overlay / "graphics-blobs.sha256").read_text().splitlines()
    native_ims_blobs = set((overlay / "ims-a40-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "ims-a40-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "gnss-a40-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "gnss-volla12-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "hevc-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "mms-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "bluetooth-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "wifi-volla12-blobs.sha256").read_text().splitlines())
    blobs.extend((overlay / "audio-volla12-blobs.sha256").read_text().splitlines())
    for line in blobs:
        if line.startswith("#") or not line.strip():
            continue
        origin, relative, digest = line.split()
        blob_dir = {"volla12-hevc": "hevc", "volla12-mms": "mms", "volla12-wifi": "wifi12"}.get(origin, "proprietary")
        filename = vendor / blob_dir / relative
        data = checked_file(origins[origin] / relative, digest)
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_bytes(data)

        if origin == "volla12-gpu" and relative in ("lib/libged.so", "lib64/libged.so"):
            # Volla ged_gpu_hint_cpu: preserve the FPSGO notification (0x670d)
            # and its errors. After success return through the original epilogue
            # without also setting a global GPU floor (0x6703) from HWUI.
            # Keep the separate explicit boost API for SurfaceFlinger.
            if relative.startswith("lib64/"):
                # cbz w8, success -> mov w0, wzr at 0x6558
                off, old, new = 0x6508, "a8010034", "88020034"
            else:
                # mov r6, #0 / b 0x5550 (canary check and return)
                off, old, new = 0x5524, "14109de5010071e3", "0060a0e3080000ea"
            image = bytearray(data)
            if image[off:off + len(old) // 2] != bytes.fromhex(old):
                raise ValueError(f"unexpected Volla hint path in {relative}")
            image[off:off + len(old) // 2] = bytes.fromhex(new)
            filename.write_bytes(image)

        if origin == "a40" and relative == "lib64/hw/sensors.mt6763.so":
            # Digest checked above. Lower only normal enumeration, routing and
            # old hwmsen fallback diagnostics from ERROR to DEBUG. Preserve
            # actual driver failures and unknown-operator errors.
            image = bytearray(data)
            for addr in (0x120a4, 0x122b0, 0x1241c, 0x125ac,  # handleToDriver
                         0x12324, 0x12350, 0x124f0, 0x12618,  # delay probe and legacy routing
                         0x2d4b0, 0x2d4e8, 0x2d6a8, 0x2d8b8,  # chip, operator and count
                         0x2d6dc, 0x2d7b0, 0x2d868):  # pseudo flag and sensor types
                off = addr - 0x1000
                if image[off:off + 4] != bytes.fromhex("e0071f32"):
                    raise ValueError(f"unexpected A.40 log priority at {addr:#x}")
                image[off:off + 4] = bytes.fromhex("e0070032")
            guard = runpy.run_path(str(Path(__file__).with_name("patch-a40-sensors.py")))
            clang_bin = source / "prebuilts/clang/host/linux-x86/clang-r416183b1/bin"
            filename.write_bytes(guard["patch"](image, clang_bin))

        if origin == "a40" and line in native_ims_blobs:
            needed = subprocess.check_output([patchelf, "--print-needed", filename], text=True)
            if "libstdc++.so" in needed.splitlines():
                subprocess.run([patchelf, "--remove-needed", "libstdc++.so", filename], check=True)
            if relative == "lib/libipsec_ims_shr.so":
                # Both PID accesses are in this digest-checked A.40 library.
                old, new = b"net.ims.volte.pid", b"vendor.a83.vpid"
                data = filename.read_bytes()
                if data.count(old + b"\0") != 1 or len(new) > len(old):
                    raise ValueError("unexpected IMS PID property layout")
                filename.write_bytes(data.replace(old, new.ljust(len(old), b"\0")))
            if relative == "bin/volte_stack":
                subprocess.run([
                    patchelf, "--replace-needed", "libnetd_client.so", "liba83_ims_netd.so", filename,
                ], check=True)

        if origin == "volla12-agps" and relative == "etc/agps_profiles_conf2.xml":
            # A.40's TLS endpoint. No verified 460 MCC profiles in this donor.
            for old, new in (
                (b'<cur_supl_profile name="Vodafone"', b'<cur_supl_profile name="GOOGLE"'),
                (b'addr="supl.vodafone.com"', b'addr="supl.google.com"'),
                (b'ca_enable="false"', b'ca_enable="true"'),
                (b'auto_profile_enable="true"', b'auto_profile_enable="false"'),
                (b'\n    tls_version="1"', b'\n    tls_version="2"'),
                # Match A.40's assisted constellations (GNSSOPMode 0x302).
                (b'a_beidou_satellite_enable="true"', b'a_beidou_satellite_enable="false"'),
                (b'a_galileo_satellite_enable="true"', b'a_galileo_satellite_enable="false"'),
            ):
                if data.count(old) != 1:
                    raise ValueError("unexpected Volla SUPL configuration")
                data = data.replace(old, new)
            filename.write_bytes(data)
        if origin == "volla12-agps" and relative == "bin/mtk_agpsd":
            # Share the private directory with A.40 mnld, preserving ELF offsets.
            for old in (b"/data/agps_supl", b"/data/vendor/agps_supl", b"/data/vendor/gps"):
                for path in set(data.split(b"\0")):
                    if path == old or path.startswith(old + b"/"):
                        dest = b"/data/vendor/g" + path[len(old):]
                        data = data.replace(path + b"\0", dest.ljust(len(path) + 1, b"\0"))
            for name in (b"mnl_to_agps", b"agps_to_mnl"):
                if b"/data/vendor/g/" + name + b"\0" not in data:
                    raise ValueError("unexpected Volla MNL socket path")
            data = data.replace(b"ro.vendor.mtk_log_hide_gps\0", b"vendor.gps.hide\0".ljust(27, b"\0"))
            filename.write_bytes(data)

        if origin == "a40" and relative == "bin/mnld":
            # linux_gps_init reads four per-device oscillator coefficients at
            # ML4A_000 + 64. Reuse space in the preceding log string so the
            # longer vendor path fits without moving any other ELF data.
            log = b"%s: linux_setup_signal_handler() success\n\0"
            old = b"/data/nvram/md/NVRAM/CALIBRAT/ML4A_000\0"
            new = b"/mnt/vendor/nvdata/md/NVRAM/CALIBRAT/ML4A_000\0"
            literal, pc = 0x11EBC, 0x1100C  # Thumb ADD r0, pc at 0x11008
            path = pc + int.from_bytes(data[literal:literal + 4], "little")
            if data[path - len(log):path + len(old)] != log + old:
                raise ValueError("unexpected A.40 ML4A path reference")
            start = path + len(old) - len(new)
            short_log = b"%s: signal handler ready\n\0"
            data = data.replace(log + old, short_log.ljust(start - path + len(log), b"\0") + new, 1)
            data = data[:literal] + (start - pc).to_bytes(4, "little") + data[literal + 4:]
            data = data.replace(b"ro.mtk_log_hide_gps\0", b"vendor.gps.hide\0".ljust(20, b"\0"))
            # Keep the A.40 daemon's fixed-width properties and paths in the vendor namespace.
            old_path, new_path = b"/data/misc/gps", b"/data/vendor/g"
            if old_path not in data:
                raise ValueError("missing A.40 GNSS state directory")
            data = data.replace(old_path, new_path)
            for old, new in (
                (b"service.nvram_init", b"vendor.gps.nvready"),
                (b"persist.radio.mnl.prop", b"vendor.gps.mnl"),
                (b"/sys/class/gpsdrv/gps/state", b"/data/vendor/g/state"),
                (b"/data/agps_supl/agps_to_mnl", b"/data/vendor/g/agps_to_mnl"),
                (b"/data/agps_supl/mnl_to_agps", b"/data/vendor/g/mnl_to_agps"),
                (b"/data/gps_mnl/flp2mnld", b"/data/vendor/g/flp2mnl"),
                (b"/data/gps_mnl/mnld2flp", b"/data/vendor/g/mnl2flp"),
                (b"/data/mpe_mnl/mnl2mpe", b"/data/vendor/g/m2mpe"),
                (b"/data/mpe_mnl/mpe2mnl", b"/data/vendor/g/mpe2m"),
            ):
                if len(new) > len(old) or old + b"\0" not in data:
                    raise ValueError(f"unexpected A.40 GNSS string: {old!r}")
                data = data.replace(old + b"\0", new.ljust(len(old) + 1, b"\0"))
            filename.write_bytes(data)
            subprocess.run([patchelf, "--add-needed", "liblog.so",
                            "--add-needed", "libutilscallstack.so", filename], check=True)
        if origin == "a40" and relative == "lib/libmnl.so":
            # The stop path repeats the mutex-3 destroy in mtk_gps_uninit.
            # Keep the common destructor and remove only the duplicate Thumb call.
            call = 0x1F9BE
            if data[call - 2:call + 4] != bytes.fromhex("03 20 ef f7 03 ff"):
                raise ValueError("unexpected A.40 MNL stop instruction")
            filename.write_bytes(data[:call] + bytes.fromhex("00 bf 00 bf") + data[call + 4:])
            subprocess.run([patchelf, "--remove-needed", "libstdc++.so",
                            "--add-needed", "libcutils.so", filename], check=True)

        if origin == "a40" and relative in {"bin/wmt_loader", "bin/wmt_launcher", "bin/psensord"}:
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
            old = b"/data/misc/akmd_set.txt\0"
            new = b"/data/vendor/akmd/set\0"
            config = b"/system/etc/accstdev.txt\0"
            if data.count(old) != 1 or data.count(config) != 1:
                raise ValueError("unexpected A.40 compass calibration path")
            data = data.replace(old, new.ljust(len(old), b"\0"))
            filename.write_bytes(data.replace(config, b"/vendor/etc/accstdev.txt\0"))
            subprocess.run([patchelf, "--remove-needed", "libstdc++.so",
                            "--add-needed", "liblog.so", filename], check=True)

        if origin == "volla12-audio" and relative == "lib/hw/audio.primary.mt6763.so":
            # Use the identical public ladder library without growing the ELF.
            private = b"\0liba83_audio12_ladder.so\0"
            if data.count(private) != 1:
                raise ValueError(f"unexpected audio dependency in {relative}")
            public = b"\0libladder.so\0"
            filename.write_bytes(data.replace(private, public.ljust(len(private), b"\0")))

        if origin == "volla12-platform" and relative == "etc/aurisys_config.xml":
            # The Volla speech enhancer requires PCM_8_24_BIT for recording.
            filename.write_bytes(data.replace(b"/vendor/etc/audio_param", b"/vendor/etc/audio_v12xx"))
        if origin == "volla12-platform" and filename.name in {
            "lib_speech_enh.so", "libaudiocompensationfilterc.so",
            "libaudiocompensationfilter_vendor.so",
        }:
            # Both dlopen names and DT_NEEDED must resolve to the same parser
            # and customer library as the primary HAL. The names have equal length.
            for old, new in ((b"libaudio_param_parser-vnd.so\0", b"liba83io_param_parser-vnd.so\0"),
                             (b"libaudiocustparam_vendor.so\0", b"liba83iocustparam_vendor.so\0")):
                data = data.replace(old, new)
            filename.write_bytes(data)
        if origin == "volla" and relative in {"lib/libnvram.so", "lib/libsysenv.so", "lib64/libsysenv.so"}:
            subprocess.run([patchelf, "--add-needed", "liba83_vndk28_shim.so", filename], check=True)

        target = relative
        if origin == "volla12-wifi":
            wifi_hal = "liba83_wifi12_hal.so"
            if relative == "lib64/libwifi-hal.so":
                subprocess.run([patchelf, "--set-soname", wifi_hal, filename], check=True)
                target = f"lib64/{wifi_hal}"
            elif relative == "bin/hw/android.hardware.wifi@1.0-service-lazy":
                subprocess.run([
                    patchelf, "--replace-needed", "libwifi-hal.so", wifi_hal, filename,
                ], check=True)
                target = "bin/hw/android.hardware.wifi@1.0-service-mediatek"
        if origin == "volla12-bt" and relative == "lib64/libbluetooth_mtk.so":
            old = b"persist.vendor.connsys.chipid\0"
            new = b"persist.mtk.wcn.combo.chipid\0"
            if data.count(old) != 1 or len(new) > len(old):
                raise ValueError("unexpected Volla Bluetooth chip ID property")
            filename.write_bytes(data.replace(old, new.ljust(len(old), b"\0"), 1))
        if origin == "volla12-bt" and relative.endswith("-service-mediatek.rc"):
            rc = data.decode().replace("    group bluetooth\n", "    group bluetooth radio\n", 1)
            filename.write_text(rc.replace(
                "    class hal\n",
                "    class hal\n    interface android.hardware.bluetooth@1.0::IBluetoothHci default\n",
                1,
            ))
        # HEVC and MMS provide the shared 32/64-bit ION libraries respectively.
        if origin == "volla12-mms" and filename.suffix == ".rc":
            filename.write_text("\n".join(
                line for line in data.decode().splitlines()
                if line.strip() not in {"oneshot", "disabled"}
            ) + "\n")
        if origin == "a40" and relative == "etc/audio_device/oppo6763_17101/audio_device.xml":
            target = "etc/audio_device.xml"
        copies.append(f"{filename.relative_to(source)}:vendor/{target}")

    stage_camera = runpy.run_path(str(Path(__file__).with_name("prepare-los19-camera.py")))
    # Only stock libselinux needed these private libraries. The legacy
    # loader already excludes that library. Keep the LOS 16 set unchanged.
    unused_camera = {
        "vendor/lib64/a83_camera/libcrypto.so",
        "vendor/lib64/a83_camera/libpackagelistparser.so",
        "vendor/lib64/a83_camera/libpcre.so",
    }
    copies.extend(entry for entry in stage_camera["stage_legacy_libraries"](source, origins["a40"])
                  if entry.rsplit(":", 1)[-1] not in unused_camera)
    patch_metastore = runpy.run_path(str(Path(__file__).with_name("patch-a40-camera-13mp.py")))
    metastore = vendor / "camera-legacy/libmtkcam_metastore.so"
    metastore.write_bytes(patch_metastore["patch"](metastore.read_bytes()))
    patch_raw16 = runpy.run_path(str(Path(__file__).with_name("patch-a40-camera-raw16-neon.py")))
    unpacker = vendor / "camera-legacy/libcamalgo.dngop.so"
    clang_bin = source / "prebuilts/clang/host/linux-x86/clang-r416183b1/bin"
    unpacker.write_bytes(patch_raw16["patch"](unpacker.read_bytes(), clang_bin))
    subprocess.run([
        patchelf, "--add-needed", "liba83camera_heap.so",
        vendor / "camera-legacy/libmedia.so",
    ], check=True)
    for target in (
        "hw/camera.mt6763.so",
        "libmtkcam_hwnode.so",
        "libcam.hal3a.v3.so",
        "libfeature_eis.so",
        "libmfllcore.so",
    ):
        subprocess.run([
            patchelf, "--add-needed", "liba83camera_sensor.so",
            vendor / "camera-legacy" / target,
        ], check=True)

    if tee_enabled == "1":
        # Keymaster 3.0 runs as nobody:drmrpc; leave the admin node system-only.
        uevent = device / "ueventd.mt6763.rc"
        uevent.write_text(uevent.read_text().replace(
            "/dev/mobicore-user       0600   system    system",
            "/dev/mobicore-user       0660   system    drmrpc"))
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
        # Keystore2 negotiates shared secrets only with KM4+. Publishing the
        # software 4.0 instance alongside KM3 causes a perpetual -100 retry.
        xml = manifest.read_text().replace("@4.0::IKeymasterDevice/default",
                                           "@3.0::IKeymasterDevice/default")
        manifest.write_text(xml.replace("</manifest>", """    <hal format="hidl">
        <name>android.hardware.gatekeeper</name>
        <transport>hwbinder</transport>
        <fqname>@1.0::IGatekeeper/default</fqname>
    </hal>
</manifest>"""))

    product = "PRODUCT_COPY_FILES += " + " \\\n    ".join(copies) + "\n"
    graphics_mk = vendor / "graphics.mk"
    if not graphics_mk.exists() or graphics_mk.read_text() != product:
        graphics_mk.write_text(product)

    # Stage Volla ImsService.apk with operator.dex and platform signature.
    ims = vendor / "ims"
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
    if ims.exists():
        shutil.rmtree(ims)
    shutil.copytree(overlay / "ims", ims)
    with tempfile.TemporaryDirectory() as scratch:
        scratch_dir = Path(scratch)
        compat_src = overlay / "ims/compat/com/android/ims"
        compat_classes = scratch_dir / "compat-classes"
        compat_classes.mkdir()
        framework_jar = output / "target/common/obj/JAVA_LIBRARIES/framework-minus-apex_intermediates/classes.jar"
        java = source / "prebuilts/jdk/jdk11/linux-x86/bin/java"
        javac = java.with_name("javac")
        sdk = source / "prebuilts/sdk/current/public/android.jar"
        subprocess.run([
            javac, "-source", "1.9", "-target", "1.9", "-cp", sdk,
            "-d", compat_classes, compat_src / "A83SuppServStore.java",
        ], check=True)
        if framework_jar.exists():
            subprocess.run([
                javac, "-source", "1.9", "-target", "1.9", "-cp", framework_jar,
                "-d", compat_classes, compat_src / "ImsServiceBase.java",
            ], check=True)
        class_files = sorted(compat_classes.rglob("*.class"))
        subprocess.run([
            java, "-cp", source / "prebuilts/r8/r8.jar", "com.android.tools.r8.D8",
            "--min-api", "28", "--output", scratch_dir, *class_files,
        ], check=True)
        unsigned = scratch_dir / "ImsService.apk"
        with ZipFile(unsigned, "w", ZIP_DEFLATED) as dst:
            with ZipFile(components / "ImsService.apk", "r") as src:
                for info in src.infolist():
                    blob = src.read(info.filename)
                    if info.filename == "classes.dex":
                        # Pie's R.bool.config_dynamic_bind_ims (0x01120051) moved/removed in
                        # Android 12; redirect to LOS 19.1's config_device_volte_available (true).
                        old_id = struct.pack("<I", 0x01120051)
                        new_id = struct.pack("<I", 0x011100aa)
                        if blob.count(old_id) != 1:
                            raise ValueError("unexpected config_dynamic_bind_ims ID count in ImsService")
                        dex = bytearray(blob.replace(old_id, new_id, 1))
                        dex[12:32] = sha1(dex[32:]).digest()
                        dex[8:12] = struct.pack("<I", zlib.adler32(dex[12:]) & 0xffffffff)
                        blob = adapt_ims_callbacks(source, scratch_dir, dex)
                    dst.writestr(info, blob)
            if "classes2.dex" in dst.namelist():
                raise ValueError("unexpected secondary DEX in the Volla IMS service")
            dst.writestr("classes2.dex", operator)
            dst.writestr("classes3.dex", (scratch_dir / "classes.dex").read_bytes())
        security = source / "build/make/target/product/security"
        subprocess.run([
            source / "prebuilts/jdk/jdk11/linux-x86/bin/java", "-jar",
            source / "prebuilts/sdk/tools/linux/lib/apksigner.jar", "sign",
            "--key", security / "platform.pk8", "--cert", security / "platform.x509.pem",
            "--out", ims / "ImsService.apk", unsigned,
        ], check=True)

    # Legacy prebuilt LLVM/RenderScript host binaries need libncurses.so.5 / libtinfo.so.5 via RPATH.
    host_lib = root / "toolchains/twrp-host/lib"
    if host_lib.is_dir():
        for target_lib_dir in (
            source / "prebuilts/clang/host/linux-x86/clang-3289846/lib64",
            source / "prebuilts/clang/host/linux-x86/clang-r383902/lib64",
            source / "prebuilts/sdk/tools/linux/lib64",
            output / "host/linux-x86/lib64",
            output / "soong/host/linux-x86/lib64",
        ):
            target_lib_dir.mkdir(parents=True, exist_ok=True)
            for name in ("libncurses.so.5", "libtinfo.so.5"):
                dst = target_lib_dir / name
                if not dst.exists():
                    shutil.copyfile(host_lib / name, dst)

    for directory in (overlay / "patches", overlay / "device/oppo/a83_17101/patches"):
        apply_series(source, directory)


def apply_series(source, directory):
    for line in (directory / "series").read_text().splitlines():
        project, name = line.split()
        patch = directory / name
        apply = ["git", "-C", str(source / project), "apply"]
        if subprocess.run([*apply, "--reverse", "--check", str(patch)], capture_output=True).returncode:
            subprocess.run([*apply, "--check", str(patch)], check=True)
            subprocess.run([*apply, str(patch)], check=True)


if __name__ == "__main__":
    main()
