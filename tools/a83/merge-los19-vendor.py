#!/usr/bin/env python3
"""Copy an A83 vendor ext4 into a disposable, raw SAR system image and verify it."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

DEST = '/system/vendor'


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def debug(image, commands, cwd, write=False):
    # No host path from the image is used as a local file name.
    args = ['debugfs', *(['-w'] if write else []), '-f', '-', image]
    p = subprocess.run(args, cwd=cwd, input='\n'.join(commands) + '\n',
                       env=dict(os.environ, LC_ALL='C'), capture_output=True,
                       text=True, check=True)
    errors = [s for s in p.stderr.splitlines() if not s.startswith('debugfs ')]
    require(not errors, '\n'.join(errors[:10]))
    replies = p.stdout.split('debugfs: ')[1:]
    require(len(replies) == len(commands), 'incomplete debugfs batch')
    return [r.partition('\n')[2] for r in replies]


def inventory(image, root, tmp):
    """Return metadata and contents keyed by path, without following symlinks."""
    entries = {}
    pending = ['']
    while pending:
        batch, pending = pending, []
        for parent, reply in zip(batch, debug(image, ['ls -p ' + root + x for x in batch], tmp)):
            for line in reply.splitlines():
                if not line:
                    continue
                _, ino, mode, uid, gid, name, size, _ = line.split('/')
                if name == '..' or (parent and name == '.') or (not parent and name == 'lost+found'):
                    continue
                require(re.fullmatch(r'[-a-zA-Z0-9_.+@,=:\[\]]+', name), 'unsafe path: ' + name)
                path = '' if name == '.' else parent + '/' + name
                mode = int(mode, 8)
                require(path not in entries and int(ino) > 0, 'duplicate/invalid entry ' + path)
                entries[path] = (mode, int(uid), int(gid), int(size or 0))
                if path and stat.S_ISDIR(mode):
                    pending.append(path)
    paths = sorted(entries)
    require('' in entries and '/etc/vintf/manifest.xml' in entries, 'missing vendor manifest')
    commands, contents = [], {}
    for i, (path, info) in enumerate(zip(paths, debug(image, ['stat ' + (root + x or '/') for x in paths], tmp))):
        mode, uid, gid, size = entries[path]
        attrs = re.findall(r'^  ([\w.]+) \(\d+\)', info, re.M)
        require('security.selinux' in attrs, 'missing label: ' + path)
        for name in attrs:
            commands.append(f"ea_get -f {i}.{name} {root + path or '/'} {name}")
        link = None
        if stat.S_ISLNK(mode):
            m = re.search(r'^Fast link dest: "([-a-zA-Z0-9_./+@]+)"$', info, re.M)
            require(m and len(m[1]) == size, 'unsupported link: ' + path)
            link = m[1]
        elif stat.S_ISREG(mode):
            require('Links: 1 ' in info, 'unexpected hardlink: ' + path)
            commands.append(f'dump {root}{path} {i}.data')
        else:
            require(stat.S_ISDIR(mode), 'unsupported inode: ' + path)
        contents[path] = (link, attrs)
    debug(image, commands, tmp)
    result = {}
    for i, path in enumerate(paths):
        link, attrs = contents[path]
        data = None
        if stat.S_ISREG(entries[path][0]):
            f = tmp / f'{i}.data'
            require(f.stat().st_size == entries[path][3], 'short file: ' + path)
            with f.open('rb') as stream:
                data = hashlib.file_digest(stream, 'sha256').digest()
        values = {key: (tmp / f'{i}.{key}').read_bytes() for key in attrs}
        result[path] = (entries[path], link, values, data)
    return result


def merge(system, vendor, tmp):
    old, mountpoint, props = debug(system, ['stat /system/vendor', 'stat /vendor',
                                           'cat /system/build.prop'], tmp)
    require('Fast link dest: "/vendor"' in old and 'Type: directory' in mountpoint,
            'unexpected SAR mount points')
    require('ro.treble.enabled=true' in props.splitlines(), 'Treble disabled')
    src, dst = tmp / 'src', tmp / 'dst'
    src.mkdir()
    dst.mkdir()
    tree = inventory(vendor, '', src)
    ops = ['rm /system/vendor']
    for i, (path, ((mode, uid, gid, _), link, attrs, _digest)) in enumerate(tree.items()):
        target = DEST + path
        if stat.S_ISDIR(mode):
            ops.append('mkdir ' + target)
        elif link:
            ops.append(f'symlink {target} {link}')
        else:
            ops.append(f'write {i}.data {target}')
        for field, value in [('mode', oct(mode).replace('0o', '0')), ('uid', uid), ('gid', gid)]:
            ops.append(f'set_inode_field {target} {field} {value}')
        for name in attrs:
            ops.append(f'ea_set -f {i}.{name} {target} {name}')
    debug(system, ops, src, write=True)
    actual = inventory(system, DEST, dst)
    require(tree.keys() == actual.keys(), 'vendor paths changed')
    for path, record in tree.items():
        require(record == actual[path], 'vendor verification failed: ' + path)
    print(f'Verified {len(tree)} vendor entries including labels, permissions, links and file hashes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('system', type=Path, help='temporary raw system image, modified in place')
    parser.add_argument('vendor', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=args.system.parent) as tmp:
        merge(args.system.resolve(), args.vendor.resolve(), Path(tmp).resolve())
