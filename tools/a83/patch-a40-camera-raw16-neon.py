#!/usr/bin/env python3
"""Patch the A.40 OV13855 RAW10-to-RAW16 unpacker with the tested NEON path."""
from hashlib import sha256
from pathlib import Path
from struct import pack_into, unpack_from
import subprocess
from tempfile import TemporaryDirectory


def patch(stock: bytes, clang_bin: Path) -> bytes:
    expected = "754e8f80e3787edfd0d1c8a26a14d2b6e4a36fb6c229c127bb3b831549d33269"
    if sha256(stock).hexdigest() != expected:
        raise ValueError("Unexpected A.40 libcamalgo.dngop.so")
    sources = Path(__file__).resolve().with_name("raw16-neon")
    clang_bin = clang_bin.resolve()
    with TemporaryDirectory() as temp:
        def run(tool, *arguments):
            subprocess.run([clang_bin / tool, *arguments], cwd=temp, check=True)

        run("clang", "--target=aarch64-linux-gnu", "-O3", "-ffreestanding",
            "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
            "-c", sources / "unpack.c")
        run("clang", "--target=aarch64-linux-gnu", "-c", sources / "entry.S")
        run("ld.lld", "-T", sources / "payload.ld", "-e", "entry", "entry.o", "unpack.o",
            "-o", "payload.elf")
        run("llvm-objcopy", "-O", "binary", "--only-section=.text", "payload.elf", "payload.bin")
        payload = (Path(temp) / "payload.bin").read_bytes()

    entry = 0x3030
    original_end = 0x5B3C
    payload_start = 0x5B40
    program_header_sizes = 0x98
    end = payload_start + len(payload)
    if (stock[entry:entry + 4] != bytes.fromhex("ee030032")
            or unpack_from("<QQ", stock, program_header_sizes) != (original_end, original_end)
            or end > 0x6000 or any(stock[original_end:end])):
        raise ValueError("Unexpected A.40 unpacker entry or ELF text padding")

    patched = bytearray(stock)
    patched[payload_start:end] = payload
    pack_into("<I", patched, entry, 0x14000000 | ((payload_start - entry) // 4))
    pack_into("<QQ", patched, program_header_sizes, end, end)
    return bytes(patched)
