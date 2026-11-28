#!/usr/bin/env python3
"""Put an A83 probe's kernel and DTB in the verified A.40 stock boot image."""

import argparse
import hashlib
from pathlib import Path
import struct
import zlib


STOCK_SHA256 = "a5dbc436e990087cf956407be6a38059eebebe29071489207989a5d107815905"
PARTITION_SIZE = 32 * 1024 * 1024
PAGE_SIZE = 2048


def align(size):
    return (size + PAGE_SIZE - 1) // PAGE_SIZE * PAGE_SIZE


def unpack(image):
    if len(image) != PARTITION_SIZE or image[:8] != b"ANDROID!":
        raise ValueError("expected a complete 32 MiB Android boot partition image")
    kernel_size, _, ramdisk_size, _, second_size, _, _, page_size, version = (
        struct.unpack_from("<9I", image, 8)
    )
    ramdisk_offset = PAGE_SIZE + align(kernel_size)
    if ((second_size, page_size, version) != (0, PAGE_SIZE, 0)
            or not kernel_size or not ramdisk_size
            or ramdisk_offset + align(ramdisk_size) > len(image)):
        raise ValueError("unexpected A83 boot header or payload sizes")
    return (image[PAGE_SIZE:PAGE_SIZE + kernel_size],
            image[ramdisk_offset:ramdisk_offset + ramdisk_size])


def boot_id(kernel, ramdisk):
    data = (kernel + struct.pack("<I", len(kernel)) + ramdisk
            + struct.pack("<II", len(ramdisk), 0))
    return hashlib.sha1(data).digest().ljust(32, b"\0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("probe", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    try:
        stock = args.stock.read_bytes()
        if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
            raise ValueError("stock boot SHA-256 does not match the A.40 baseline")
        stock_kernel, stock_ramdisk = unpack(stock)
        if stock[576:608] != boot_id(stock_kernel, stock_ramdisk):
            raise ValueError("stock boot ID does not match its payload")
        kernel, _ = unpack(args.probe.read_bytes())
        decoder = zlib.decompressobj(31)
        decoder.decompress(kernel)
        if not decoder.eof or not decoder.unused_data.startswith(bytes.fromhex("d00dfeed")):
            raise ValueError("probe kernel must be gzip with an appended DTB")

        header = bytearray(stock[:PAGE_SIZE])
        struct.pack_into("<I", header, 8, len(kernel))
        header[576:608] = boot_id(kernel, stock_ramdisk)
        image = bytes(header) + kernel.ljust(align(len(kernel)), b"\0")
        image += stock_ramdisk.ljust(align(len(stock_ramdisk)), b"\0")
        if len(image) > PARTITION_SIZE:
            raise ValueError("new boot image exceeds the boot partition size")
        # The stock signature covers the original kernel, so it cannot be reused.
        image = image.ljust(PARTITION_SIZE, b"\0")
        with args.output.open("xb") as output:
            output.write(image)
    except (OSError, ValueError, zlib.error) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{hashlib.sha256(image).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
