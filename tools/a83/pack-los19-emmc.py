#!/usr/bin/env python3
"""Package A83 eMMC raw partition images (including a padded SAR boot) for TWRP."""
import argparse
import gzip
import hashlib
import os
import re
import struct
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
import zlib


def ext4_map(src):
    """Only omit large, free extents of an already fsck-checked filesystem."""
    info = subprocess.check_output(['dumpe2fs', src], env=dict(os.environ, LC_ALL='C'),
                                   text=True)
    def field(name):
        return int(re.search(rf'^{name}: +([0-9]+)$', info, re.M)[1])

    blocks = field('Block count')
    if field('Block size') != 4096 or blocks * 4096 != src.stat().st_size:
        return '-'
    ranges = []
    total = prev = 0
    for line in info.splitlines():
        if not line.startswith('  Free blocks:'):
            continue
        for item in line.split(':', 1)[1].replace(',', ' ').split():
            lo, _, hi = item.partition('-')
            start, end = int(lo), int(hi or lo) + 1
            if not (0 < start < end <= blocks and start >= prev):
                raise ValueError(f'invalid ext4 free range {item}')
            total += end - start
            prev = end
            if end - start >= 256:
                ranges.append((start, end))
    if total != field('Free blocks'):
        raise ValueError('inconsistent ext4 free block count')
    largest = sorted(ranges, key=lambda r: r[1] - r[0], reverse=True)[:256]
    return ','.join(f'{a}-{b}' for a, b in sorted(largest)) or '-'


parts = [('system', 34, 3808428032), ('vendor', 38, 1251741696), ('boot', 30, 33554432)]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('images', type=Path)
parser.add_argument('output', type=Path)
parser.add_argument('--product', action='store_true',
                    help='use boot-sar-emmc.img and sparse images from ANDROID_PRODUCT_OUT')
parser.add_argument('--integrated', action='store_true',
                    help='embed vendor in system and require the integrated eMMC boot')
args = parser.parse_args()
if args.integrated:
    parts = [p for p in parts if p[0] != 'vendor']
script = Path(__file__).with_name('los19-update-binary.sh').read_text()
prefix = 'META-INF/com/google/android/'
script = script.replace('@LAYOUT@', 'system/vendor' if args.integrated else 'vendor partition')
script = script.replace('@COUNT@', str(len(parts)))
rows = []
with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
    decoder = Path(tmp) / 'a83-unzstd'
    license_file = Path(tmp) / 'LICENSE.zstd'
    subprocess.run([Path(__file__).with_name('build-unzstd.sh'), decoder, license_file], check=True)
    script = script.replace('@DECODER_SHA@', hashlib.sha256(decoder.read_bytes()).hexdigest())
    for name, num, size in parts:
        src = args.images / (name + '.img')
        if args.product:
            raw_path = Path(tmp) / src.name
            if name == 'boot':
                boot_name = 'boot-sar-emmc-integrated.img' if args.integrated else 'boot-sar-emmc.img'
                boot = (args.images / boot_name).read_bytes()
                raw_path.write_bytes(boot.ljust(size, b'\0'))
            else:
                subprocess.run(['simg2img', src, raw_path], check=True)
            src = raw_path
        if src.stat().st_size != size:
            parser.error(f'{src}: expected {size} bytes, raw eMMC layout')
        if name == 'system' and args.integrated:
            vendor = args.images / 'vendor.img'
            if args.product:
                subprocess.run(['simg2img', vendor, Path(tmp) / 'vendor.img'], check=True)
                vendor = Path(tmp) / 'vendor.img'
            else:
                # Only modify a disposable copy of the input.
                subprocess.run(['cp', '--reflink=auto', src, Path(tmp) / 'system.img'], check=True)
                src = Path(tmp) / 'system.img'
            subprocess.run(['e2fsck', '-fn', vendor], check=True)
            subprocess.run([sys.executable, Path(__file__).with_name('merge-los19-vendor.py'),
                            src, vendor], check=True)
        if name != 'boot':
            subprocess.run(['e2fsck', '-fn', src], check=True)
        if name == 'vendor' or (name == 'system' and args.integrated):
            base = '/system/vendor' if args.integrated else ''
            fstab = subprocess.check_output(['debugfs', '-R', f'cat {base}/etc/fstab.mt6763', src])
            if not re.search(rb'^/dev/block/mmcblk0p36\s+/data\s+', fstab, re.M):
                parser.error('vendor lacks eMMC data mapping')
            # Check the final ext4 xattrs, including the ICD link itself.
            for abi in ('lib', 'lib64'):
                for library in ('egl/libGLES_mali.so', 'hw/gralloc.mt6763.so',
                                'hw/vulkan.mt6763.so', 'libgpud.so',
                                'vendor.mediatek.hardware.gpu@1.0.so'):
                    path = f'{base}/{abi}/{library}'
                    label = subprocess.check_output(
                        ['debugfs', '-R', f'ea_get -V {path} security.selinux', src])
                    if label.rstrip(b'\0\n') != b'u:object_r:same_process_hal_file:s0':
                        parser.error(f'wrong or missing SELinux label on {path}: {label!r}')
        if name == 'boot':
            boot = src.read_bytes()
            if not boot.startswith(b'ANDROID!'):
                parser.error('invalid Android boot header')
            kernel, _, length = struct.unpack_from('<III', boot, 8)
            # The supplied boot image may differ from the current build directory.
            image = zlib.decompress(boot[2048:2048 + kernel], 31)
            version = re.search(rb'Linux version ([a-zA-Z0-9.+_-]+) [^\x00\n]+? (#\d+) SMP', image)
            if not version:
                parser.error("missing kernel release or build number")
            script = script.replace('@KERNEL@', b' '.join(version.groups()).decode('ascii'))
            offset = 2048 + ((kernel + 2047) & ~2047)
            ramdisk = gzip.decompress(boot[offset:offset + length])
            marker = b'emmc-integrated' if args.integrated else b'emmc'
            if not re.search(rb'a83-sar\0{1,4}' + marker + rb'\n', ramdisk) or fstab not in ramdisk:
                parser.error('expected eMMC SAR ramdisk matching vendor fstab')
        holes = '-' if name == 'boot' else ext4_map(src)
        payload = Path(tmp) / (src.name + '.zst')
        subprocess.run(['zstd', '-q', '-19', '--check', '-T3', src, '-o', payload], check=True)
        with payload.open('rb') as f:
            packed = hashlib.file_digest(f, 'sha256').hexdigest()
        rows.append(f'{name} mmcblk0p{num} {size} {packed} {holes}')
        print(rows[-1], flush=True)
    for op in ('preflight', 'flash'):
        script = script.replace('@' + op.upper() + '@', '\n'.join(op + ' ' + line for line in rows))
    with zipfile.ZipFile(args.output, 'x', allowZip64=False) as z:
        entry = zipfile.ZipInfo(prefix + 'update-binary')
        entry.external_attr = 0o100755 << 16
        z.writestr(entry, script)
        z.writestr(prefix + 'updater-script', '# Installation handled by update-binary\n')
        z.write(decoder, prefix + decoder.name)
        z.write(license_file, prefix + license_file.name, compress_type=zipfile.ZIP_DEFLATED)
        for name, _, _ in parts:
            member = name + '.img.zst'
            z.write(Path(tmp) / member, member)
