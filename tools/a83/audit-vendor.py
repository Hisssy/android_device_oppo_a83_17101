#!/usr/bin/env python3
"""Inventory the final integrated vendor partition and resolve Kati/Soong input edges."""
import argparse
import json
from pathlib import Path
import runpy
import stat
import tempfile
from collections import Counter

from blob_fixups.inputs import records

PREFIX = 'out/target/product/a83_17101/'
TOOLS = Path(__file__).resolve().parent


def snapshot(image):
    inventory = runpy.run_path(str(TOOLS / 'merge-los19-vendor.py'))['inventory']
    with tempfile.TemporaryDirectory() as tmp:
        raw = inventory(image.resolve(), '/system/vendor', Path(tmp))
    return {name.lstrip('/'): dict(mode=oct(mode), uid=uid, gid=gid,
                                  attrs={k: v.hex() for k, v in sorted(attrs.items())},
                                  link=link, sha256=digest.hex() if digest else None,
                                  size=None if stat.S_ISDIR(mode) else size)
            for name, ((mode, uid, gid, size), link, attrs, digest) in raw.items()}


def inputs(out):
    edges = {}
    with (out / 'build-lineage_a83_17101.ninja').open() as f:
        for line in f:
            if not line.startswith('build ' + PREFIX):
                continue
            name, _, deps = line[6:].partition(': ')
            fields = deps.split(' |')[0].split()
            if len(fields) >= 2:
                first = fields[1]
                if '/LINKED/' in name and '/crtbegin' in first:
                    first = next((x for x in fields[2:] if x.startswith(PREFIX) and x.endswith('.o')), first)
                edges[name] = first
    def resolve(name):
        path = PREFIX + 'vendor/' + name
        for _ in range(6):
            if path not in edges or not path.startswith(PREFIX):
                break
            path = edges[path]
        return path
    return resolve


def raw_targets():
    targets = {}
    for key, (source, digest) in records().items():
        group, path = key.split('/', 1)
        if group == 'ims':
            continue  # A83ImsService lives in SYSTEM/priv-app
        if group == 'camera':
            path = 'lib64/a83_camera/' + path
        elif group == 'fuel':
            path = 'bin/' + path
        elif group == 'tee':
            path = {'libMcClient.so': 'lib64/libMcClient.so',
                    'libprotobuf-cpp-lite.so': 'lib64/liba83_keymaster_protobuf.so',
                    'lib64/hw/libMcGatekeeper.so': 'lib64/hw/gatekeeper.mt6763.so',
                    'lib64/hw/libMcTeeKeymaster.so': 'lib64/hw/keystore.mt6763.so'}.get(path, path)
        elif group == 'volla12-wifi':
            path = {'lib64/libwifi-hal.so': 'lib64/liba83_wifi12_hal.so',
                    'bin/hw/android.hardware.wifi@1.0-service-lazy':
                    'bin/hw/android.hardware.wifi@1.0-service-mediatek'}[path]
        elif path == 'etc/audio_device/oppo6763_17101/audio_device.xml':
            path = 'etc/audio_device.xml'
        if path in targets:
            raise ValueError(f'conflicting targets: {path}')
        targets[path] = (key, source, digest)
    return targets


def provenance(image, out, dest):
    resolve = inputs(out)
    targets = raw_targets()
    counts = Counter()
    with dest.open('w') as stream:
        print('vendor_path', 'class', 'source', 'build_input', 'lock_key', 'stable_sha256', sep='\t', file=stream)
        for name, meta in sorted(image.items()):
            link, digest = meta['link'], meta['sha256']
            if not link and not digest:
                continue
            src = resolve(name)
            key = '-'
            if link:
                kind, origin = 'symlink', link
            elif name in targets:
                key, origin, before = targets.pop(name)
                kind = 'raw' if digest == before else 'fixup'
                if not src.startswith('vendor/oppo/a83_17101/'):
                    raise ValueError((name, src))
            elif src.startswith('vendor/oppo/a83_17101/ims/'):
                kind, origin = 'device', 'los19/ims/' + Path(src).name
            elif name in ('etc/fs_config_dirs', 'etc/fs_config_files', 'etc/selinux/selinux_denial_metadata'):
                kind, origin = 'generated', src
            elif src.endswith(('.cpp', '.cc', '.c')):
                kind, origin = 'make', str(Path(src).parent)
            elif src.startswith('device/oppo/'):
                kind, origin = 'device', src
            elif src.startswith('out/soong/.intermediates/'):
                kind, origin = 'soong', src.split('.intermediates/')[1].split('/android_')[0]
            elif src.startswith('out/'):
                kind, origin = 'generated', src.removeprefix(PREFIX)
            elif src.startswith('vendor/oppo/a83_17101/'):
                raise ValueError(f'untracked proprietary input {src}')
            else:
                kind, origin = 'source', src
            counts[kind] += 1
            print(name, kind, origin, src, key, digest or '-', sep='\t', file=stream)
    if targets:
        raise ValueError(f'not installed: {list(targets)}')
    print(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('system', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--map', type=Path)
    parser.add_argument('--save', type=Path)
    parser.add_argument('--compare', type=Path)
    args = parser.parse_args()
    tree = snapshot(args.system)
    print(len(tree), 'entries including directories')
    if args.save:
        args.save.write_text(json.dumps(tree, sort_keys=True, indent=2) + '\n')
    if args.map:
        if not args.out:
            parser.error('--map requires --out')
        provenance(tree, args.out, args.map)
    if args.compare:
        old = json.loads(args.compare.read_text())
        changes = sorted(k for k in tree.keys() | old.keys() if tree.get(k) != old.get(k))
        for name in changes:
            print(name, [field for field in tree.get(name, old.get(name))
                         if tree.get(name, {}).get(field) != old.get(name, {}).get(field)])
        if changes:
            raise SystemExit(f'{len(changes)} changed vendor entries')
        print('identical contents, links, modes, owners and extended attributes')


if __name__ == '__main__':
    main()
