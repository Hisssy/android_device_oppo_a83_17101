"""Per-donor ELF, RC and property compatibility fixes."""
from pathlib import Path
import runpy
import subprocess
import tempfile

from . import audio, gnss, ims


def apply(source, patchelf, filename, data, origin, relative, native_ims):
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
        guard = runpy.run_path(str(Path(__file__).resolve().parents[1] / ("patch-a40-sensors.py")))
        clang_bin = source / "prebuilts/clang/host/linux-x86/clang-r416183b1/bin"
        filename.write_bytes(guard["patch"](image, clang_bin))

    ims.apply(patchelf, filename, origin, relative, native_ims)
    gnss.apply(patchelf, filename, data, origin, relative)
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

    audio.apply(filename, data, origin, relative)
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
    return target
