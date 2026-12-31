#!/usr/bin/env python3
"""Verify a SignApk -w Android whole-file signature against a pinned certificate."""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('certificate', type=Path)
parser.add_argument('package', type=Path)
args = parser.parse_args()
with args.package.open('rb') as source, tempfile.TemporaryDirectory() as tmp:
    size = source.seek(-6, os.SEEK_END) + 6
    distance, marker, length = struct.unpack('<HHH', source.read(6))
    if marker != 0xffff or not 6 < distance <= length <= size - 22:
        parser.error('missing OTA signature footer')
    source.seek(size - length - 22)
    end = source.read()
    if not end.startswith(b'PK\x05\x06') or b'PK\x05\x06' in end[4:] or int.from_bytes(end[20:22], 'little') != length:
        parser.error('invalid ZIP end record')
    signature = Path(tmp) / 'signature.der'
    signature.write_bytes(end[-distance:-6])
    source.seek(0)
    with subprocess.Popen(['openssl', 'cms', '-verify', '-binary', '-inform', 'DER',
                           '-in', signature, '-content', '/dev/stdin', '-nointern',
                           '-certfile', args.certificate, '-noverify', '-out', os.devnull],
                          stdin=subprocess.PIPE) as proc:
        left = size - length - 2
        while left:
            chunk = source.read(min(left, 1024 * 1024))
            if not chunk:
                parser.error('truncated input')
            proc.stdin.write(chunk)
            left -= len(chunk)
        proc.stdin.close()
        if proc.wait():
            parser.error('signature does not match pinned certificate')
