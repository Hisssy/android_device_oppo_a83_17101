#!/usr/bin/env python3
"""Compare IMS resources and disassembled DEX, independently of ZIP order and signing."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

APK = '/system/priv-app/A83ImsService/A83ImsService.apk'


def inspect(image, source, work):
    apk = work / 'ims.apk'
    subprocess.run(['debugfs', '-R', 'dump ' + APK + ' ims.apk', image.resolve()],
                   cwd=work, check=True)
    java = source / 'prebuilts/jdk/jdk11/linux-x86/bin/java'
    smali = source / 'prebuilts/extract-tools/common/smali/baksmali.jar'
    signatures = {}
    with ZipFile(apk) as archive:
        for entry in archive.infolist():
            name = entry.filename
            if name.startswith('META-INF/') or entry.is_dir():
                continue
            if name in signatures:
                raise ValueError(f'duplicate APK member: {name}')
            content = archive.read(entry)
            if not name.endswith('.dex'):
                signatures[name] = hashlib.sha256(content).hexdigest()
                continue
            dex = work / 'input.dex'
            dex.write_bytes(content)
            out = work / str(len(signatures))
            subprocess.run([java, '-jar', smali, 'd', '-j', '2', dex, '-o', out], check=True)
            tree = hashlib.sha256()
            files = sorted(out.rglob('*.smali'))
            if not files:
                raise ValueError(f'no classes: {name}')
            for file in files:
                tree.update(file.relative_to(out).as_posix().encode() + b'\0')
                tree.update(hashlib.sha256(file.read_bytes()).digest())
            signatures[name] = dict(classes=len(files), smali_sha256=tree.hexdigest())
    return signatures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('system', type=Path)
    parser.add_argument('--los', type=Path, required=True)
    parser.add_argument('--compare', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = inspect(args.system, args.los, Path(tmp))
    print(json.dumps(result, sort_keys=True, indent=2))
    if args.compare and result != json.loads(args.compare.read_text()):
        raise SystemExit('different IMS resources or smali')


if __name__ == '__main__':
    main()
