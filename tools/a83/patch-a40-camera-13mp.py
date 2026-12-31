#!/usr/bin/env python3
"""Restore A.40 OV13855 JPEG sizes and advertise its native RAW16 size."""
import argparse
import hashlib
import struct
from pathlib import Path


def branch(source, target, link=False):
    opcode = 0x94000000 if link else 0x14000000
    return opcode | (((target - source) // 4) & 0x03FFFFFF)


def patch(data):
    if hashlib.sha256(data).hexdigest() != (
        "09607ad79812f710d0ac7b41c7beeb5c603caadba71c976b45d6d67995acde51"
    ):
        raise ValueError("Expected the original A.40 arm64 libmtkcam_metastore.so")

    result = bytearray(data)
    # Extend the first executable LOAD into the existing padding in its last page.
    cave = 0xF17AC
    start = cave
    # Each hook replaces a call to IEntry::tag() after the existing values
    # have been inserted. Append to that same entry, then tail-call tag().
    # Original A.40 Camera1 entries missing from the unmodified HAL3 table.
    sizes = (
        (4160, 3120), (4160, 2340), (4160, 2080), (3120, 3120),
        (3264, 2448), (3264, 1840), (2560, 1440), (2560, 1280),
        (1920, 1920), (2048, 1536), (1600, 1200), (1280, 960),
        (1280, 768), (1024, 768),
    )
    legacy = tuple(w | h << 32 for w, h in sizes if (w, h) != (1600, 1200))

    def tuples(last):
        return tuple(value for w, h in sizes for value in (33, w, h, last))

    hooks = (
        (0x568A8, 0x7FA8, legacy),
        (0x572A0, 0x7F88, tuples(0)),
        (0x57D90, 0x7FC8, tuples(33333333)),
        (0x58734, 0x7FC8, tuples(33333333)),
    )
    for address, push_back, values in hooks:
        # Save the entry, table cursor, counter and link register across push_back.
        # The table starts at instruction 18, 60 bytes after adr.
        words = (
            0xD100C3FF,  # sub sp, sp, #48
            0xA900D3F3,  # stp x19, x20, [sp, #8]
            0xA901FBF5,  # stp x21, x30, [sp, #24]
            0x100001F4,  # adr x20, table
            0xAA0003F3,  # mov x19, x0
            0x52800015 | (len(values) << 5),  # mov w21, count
            0xF8408690,  # loop: ldr x16, [x20], #8
            0xF90003F0,  # str x16, [sp]
            0x910003E1,  # mov x1, sp
            0xAA1303E0,  # mov x0, x19
            branch(cave + 40, push_back, link=True),
            0x710006B5,  # subs w21, w21, #1
            0x54FFFF41,  # b.ne loop
            0xAA1303E0,  # mov x0, x19
            0xA940D3F3,  # ldp x19, x20, [sp, #8]
            0xA941FBF5,  # ldp x21, x30, [sp, #24]
            0x9100C3FF,  # add sp, sp, #48
            branch(cave + 68, 0x7F48),  # IEntry::tag()
        )
        struct.pack_into("<I", result, address, branch(address, cave, link=True))
        struct.pack_into(f"<{len(words)}I{len(values)}Q", result, cave, *words, *values)
        cave += 4 * len(words) + 8 * len(values)

    # The RAW16 stream must match a sensor mode exactly. Write dimensions
    # through x16 so the original registers keep their values for other formats.
    raw_size_stores = (
        (0x56B2C, 0x56B3C),  # stream configuration
        (0x5750C, 0x5751C),  # minimum frame duration
        (0x57FC4, 0x57FD4),  # stall duration
    )
    for stores in raw_size_stores:
        for address, dimension in zip(stores, (4224, 3136)):
            (store,) = struct.unpack_from("<I", data, address)
            struct.pack_into("<I", result, address, branch(address, cave))
            struct.pack_into("<III", result, cave,
                             0x52800010 | (dimension << 5),  # mov w16, dimension
                             (store & ~31) | 16,  # original store with w16 or x16
                             branch(cave + 8, address + 4))
            cave += 12
    if cave > 0xF2000 or any(data[start:cave]):
        raise ValueError("Expected empty padding in the final executable page")
    struct.pack_into("<QQ", result, 0x98, cave, cave)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    if args.original.resolve() == args.candidate.resolve():
        parser.error("Use a separate candidate path")
    args.candidate.write_bytes(patch(args.original.read_bytes()))
