#!/usr/bin/env python3
"""Pack an A83 system-as-root ramdisk with the current kernel and DTB."""

import argparse
import gzip
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile


PAGE_SIZE = 2048
BOOT_PARTITION_SIZE = 32 * 1024 * 1024
DEVICE = Path(__file__).resolve().parents[2] / "los16/device/oppo/a83_17101"


def align(size):
    return (size + PAGE_SIZE - 1) & -PAGE_SIZE


def boot_id(kernel, ramdisk):
    digest = hashlib.sha1()
    for component in (kernel, ramdisk, b"", b""):
        digest.update(component)
        digest.update(struct.pack("<I", len(component)))
    return digest.digest().ljust(32, b"\0")


def make_ramdisk(init, mkbootfs, mode):
    with tempfile.TemporaryDirectory(prefix="a83-sar-") as scratch:
        root = Path(scratch)
        for name in ("dev", "proc", "sys", "mnt", "system", "vendor", "data"):
            (root / name).mkdir()
        shutil.copyfile(init, root / "init")
        (root / "init").chmod(0o750)
        storage = "emmc" if mode.endswith("-emmc") else "sd"
        shutil.copyfile(DEVICE / f"fstab.a83_{storage}", root / "fstab.a83")
        (root / "a83-sar").write_text(mode + "\n")
        archive = subprocess.check_output([mkbootfs, root])
    return gzip.compress(archive, mtime=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("init", type=Path)
    parser.add_argument("mkbootfs", type=Path)
    parser.add_argument("mode", choices=("pie", "pie-emmc", "q", "q-emmc"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    old = args.baseline.read_bytes()
    if len(old) < PAGE_SIZE or not old.startswith(b"ANDROID!"):
        parser.error("expected an Android boot image")
    kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second, _, tags, page, version = (
        struct.unpack_from("<9I", old, 8)
    )
    offset = PAGE_SIZE + align(kernel_size)
    if ((kernel_addr, ramdisk_addr, second, tags, page, version) !=
            (0x40080000, 0x55000000, 0, 0x54000000, PAGE_SIZE, 0)
            or not kernel_size or not ramdisk_size or offset + align(ramdisk_size) > len(old)):
        parser.error("unexpected A83 boot header or payload sizes")
    kernel = old[PAGE_SIZE:PAGE_SIZE + kernel_size]
    if old[576:608] != boot_id(kernel, old[offset:offset + ramdisk_size]):
        parser.error("baseline boot ID does not match the A83 boot payload")

    ramdisk = make_ramdisk(args.init, args.mkbootfs, args.mode)
    if offset + align(len(ramdisk)) > BOOT_PARTITION_SIZE:
        parser.error("candidate exceeds the boot partition")
    header = bytearray(old[:PAGE_SIZE])
    struct.pack_into("<I", header, 16, len(ramdisk))
    header[576:608] = boot_id(kernel, ramdisk)
    args.output.write_bytes(header + old[PAGE_SIZE:offset] +
                            ramdisk.ljust(align(len(ramdisk)), b"\0"))


if __name__ == "__main__":
    main()
