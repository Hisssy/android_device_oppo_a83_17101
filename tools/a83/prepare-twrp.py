#!/usr/bin/env python3
"""Stage the verified A83 device tree and local OEM inputs for a TWRP build."""

import gzip
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT.parent / "a83-device-backup/2026-11-19-stock-baseline"
FDE_BACKUP = BACKUP.parent / "twrp-stock-fde"
DEVICE = Path("device/oppo/a83_17101")
STOCK_PROTOBUF = "libprotobuf-cpp-lite.so"
KEYMASTER_PROTOBUF = "liba83_keymaster_protobuf.so"


def components(name, digest):
    image = (BACKUP / name).read_bytes()
    if hashlib.sha256(image).hexdigest() != digest or image[:8] != b"ANDROID!":
        raise ValueError(f"Unexpected baseline boot image: {name}")
    kernel_size, _, ramdisk_size = struct.unpack_from("<3I", image, 8)
    page = struct.unpack_from("<I", image, 36)[0]
    if page != 2048:
        raise ValueError(f"Unexpected boot page size: {page}")
    offset = page + (kernel_size + page - 1) // page * page
    return image[page:page + kernel_size], image[offset:offset + ramdisk_size]


def stage_keymaster(sbin):
    for name, digest, output in (
        ("libMcClient.so", "a342762ec15d207cf7049c6b6155ffae9b2854d11acacfbe5ebdb2dc41c1e91a", "libMcClient.so"),
        (STOCK_PROTOBUF, "d730cd9004ce6c4511ab9e47cff9ce568c3370b9c802a9cea382408188171a71", KEYMASTER_PROTOBUF),
    ):
        data = (FDE_BACKUP / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected factory library: {name}")
        (sbin / output).write_bytes(data)

    # Give the OEM protobuf library its own name to avoid colliding with TWRP's.
    local_patchelf = ROOT / "toolchains/twrp-host/bin/patchelf"
    patchelf = str(local_patchelf) if local_patchelf.is_file() else "patchelf"
    subprocess.run(
        [patchelf, "--replace-needed", STOCK_PROTOBUF, KEYMASTER_PROTOBUF, sbin / "libMcClient.so"], check=True
    )
    subprocess.run(
        [patchelf, "--set-soname", KEYMASTER_PROTOBUF, sbin / KEYMASTER_PROTOBUF], check=True
    )


def ramdisk_file(ramdisk, name):
    return subprocess.run(
        ["cpio", "-i", "--quiet", "--to-stdout", name],
        input=ramdisk, capture_output=True, check=True,
    ).stdout


def main():
    stock_kernel, ramdisk = components(
        "current-boot.img", "a5dbc436e990087cf956407be6a38059eebebe29071489207989a5d107815905"
    )
    ramdisk = gzip.decompress(ramdisk)
    fuelgauge = ramdisk_file(ramdisk, "sbin/fuelgauged_static")
    expected = "39da430efa5ba49be00dc4c01ebb81ec03fd84aa966d36c28aab63fffdf85633"
    if hashlib.sha256(fuelgauge).hexdigest() != expected:
        raise ValueError("Unexpected fuelgauged_static binary")
    destination = ROOT / "twrp/nougat" / DEVICE
    shutil.copytree(ROOT / "twrp" / DEVICE, destination, dirs_exist_ok=True)
    prebuilt = destination / "prebuilt"
    prebuilt.mkdir(exist_ok=True)
    decoder = zlib.decompressobj(31)
    decoder.decompress(stock_kernel)
    if not decoder.eof or not decoder.unused_data.startswith(bytes.fromhex("d00dfeed")):
        raise ValueError("Expected an appended DTB in the factory kernel")
    with tempfile.TemporaryDirectory() as work:
        stock_dtb = Path(work) / "stock.dtb"
        recovery_dtb = Path(work) / "a83.dtb"
        stock_dtb.write_bytes(decoder.unused_data)
        subprocess.run([ROOT / "tools/a83/prepare-stock-dtb.sh", stock_dtb, recovery_dtb], check=True)
        kernel = ROOT / "out/a83/arch/arm64/boot/Image.gz"
        (prebuilt / "kernel").write_bytes(kernel.read_bytes() + recovery_dtb.read_bytes())
    fuel_path = destination / "recovery/root/sbin/fuelgauged_static"
    fuel_path.parent.mkdir(exist_ok=True)
    fuel_path.write_bytes(fuelgauge)
    fuel_path.chmod(0o750)
    stage_keymaster(fuel_path.parent)

    # Stock vold needs the Android fstab format. Leave out unrelated volumes.
    data_entries = [line for line in ramdisk_file(ramdisk, "fstab.mt6763").splitlines()
                    if line.split()[1:3] == [b"/data", b"ext4"]]
    if len(data_entries) != 1 or b"forceencrypt=/dev/block/platform/bootdevice/by-name/metadata" not in data_entries[0]:
        raise ValueError("Unexpected factory userdata configuration")
    (destination / "recovery/root/fstab.mt6763").write_bytes(data_entries[0] + b"\n")


if __name__ == "__main__":
    try:
        if sys.argv[1:] not in ([], ["nougat"]):
            raise ValueError("usage: prepare-twrp.py [nougat]")
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
