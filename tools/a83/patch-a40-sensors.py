"""Apply A83 poll guards to the verified, log-adjusted A.40 HAL."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile


def patch(image, clang_bin):
    if sha256(image).hexdigest() != "3de6c8ac609468d08f9335cc211d54c1c6c3469a23db8f6f86a7eb93509ba6e9":
        raise ValueError("unexpected A.40 sensors image")
    asm = Path(__file__).resolve().parents[2] / "los19/device/oppo/a83_17101/patches/sensor-poll.S"
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "poll.o"
        raw = Path(tmp) / "poll.bin"
        subprocess.run([clang_bin / "clang", "--target=aarch64-linux-android", "-c", asm, "-o", obj], check=True)
        subprocess.run([clang_bin / "llvm-objcopy", "-O", "binary", "-j", ".text", obj, raw], check=True)
        code = raw.read_bytes()
    # Extend RX PT_LOAD into its own unused page tail, preserving all offsets.
    data = bytearray(image)
    old_end = 0x3767c
    new_end = len(code) - 0x1000
    if not old_end < new_end <= 0x38000 or any(data[old_end:new_end]):
        raise ValueError("invalid sensor guard size or padding")
    for va in (0x12708, 0x1282c, 0x12890):
        data[va-0x1000:va-0x1000+4] = code[va:va+4]
    data[old_end:new_end] = code[old_end+0x1000:]
    struct.pack_into("<QQ", data, 64 + 56 + 32, new_end, new_end)
    return bytes(data)
