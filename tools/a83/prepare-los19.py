#!/usr/bin/env python3
"""Stage the A83 build inputs in a synced LineageOS 19.1 checkout."""

from pathlib import Path
from hashlib import sha256
import os
import shutil
import struct
import subprocess
import sys
import zlib
from blob_fixups import audio, camera, ims, inputs, platform, tee


def checked_file(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")
    return data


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
    root = Path(__file__).absolute().parents[2]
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

    base = inputs.cache()
    entries = inputs.records()
    # Keep the LK project node and driver in both the prebuilt and SAR boot.
    baseline_boot = Path(os.environ.get("A83_KERNEL_IMAGE") or os.environ["A83_SAR_BASELINE_BOOT"])
    image = baseline_boot.read_bytes()
    kernel = unpack_boot_kernel_and_ramdisk(image)[0] if image.startswith(b"ANDROID!") else image
    decoder = zlib.decompressobj(31)
    decoder.decompress(kernel)
    dtb = decoder.unused_data
    if not decoder.eof or not dtb.startswith(bytes.fromhex("d00dfeed")):
        raise ValueError(f"baseline boot has no appended DTB: {baseline_boot}")

    fuelgauge = (base / "a40/ramdisk/sbin/fuelgauged_static").read_bytes()

    vendor.mkdir(parents=True, exist_ok=True)
    (vendor / "kernel").write_bytes(kernel)
    fuelgauge_path = vendor / "fuelgauged_static"
    fuelgauge_path.write_bytes(fuelgauge)

    patchelf = root / "toolchains/twrp-host/bin/patchelf"
    audio_root = vendor / "audio-inputs"
    audio.stage(base, entries, audio_root, patchelf)
    if device.exists():
        shutil.rmtree(device)
    shutil.copytree(overlay / "device/oppo/a83_17101", device, ignore=shutil.ignore_patterns("patches"))
    shutil.copyfile(Path(__file__).resolve().with_name("battery-log.sh"), device / "battery-log.sh")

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
        raw = base / entries[origin + "/" + relative][0]
        data = checked_file(audio_root / relative if origin == "volla12-audio" else raw, digest)
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_bytes(data)

        target = platform.apply(source, patchelf, filename, data, origin, relative, line in native_ims_blobs)
        copies.append(f"{filename.relative_to(source)}:vendor/{target}")

    copies.extend(camera.stage(source, vendor, base, entries, patchelf))
    if tee_enabled == "1":
        tee.stage(source, device, vendor, base, patchelf, copies)
    inputs.check_staged(source, copies, entries, tee_enabled == "1")
    product = "PRODUCT_COPY_FILES += " + " \\\n    ".join(copies) + "\n"
    graphics_mk = vendor / "graphics.mk"
    if not graphics_mk.exists() or graphics_mk.read_text() != product:
        graphics_mk.write_text(product)

    ims.stage(source, vendor, overlay, output, base)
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
