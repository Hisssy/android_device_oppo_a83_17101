#!/usr/bin/env python3
"""Import locked files from authorized firmware archives or directories, or verify a cache."""
import argparse
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/a83'))
from blob_fixups.firmware import materialize
from blob_fixups.inputs import DEFAULT, records, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--oppo-a40', type=Path)
    parser.add_argument('--volla-pie', type=Path)
    parser.add_argument('--volla-12', type=Path)
    parser.add_argument('--from-cache', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    roots = dict(a40=args.oppo_a40, pie=args.volla_pie, volla12=args.volla_12)
    if args.from_cache:
        if any(roots.values()):
            parser.error('select cache or three donor roots')
        roots = {key: args.from_cache / key for key in roots}
    elif not all(roots.values()):
        parser.error('provide all three donor directories or archives')
    output = args.output or (None if args.from_cache else DEFAULT)
    if output and (output.exists() or output.is_symlink()):
        parser.error('output exists, use --from-cache to verify or choose a fresh path')
    unique = sorted(set(records().values()))
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent if output else None) as tmp:
        stage = Path(tmp) / 'cache'
        if not args.from_cache:
            for donor, root in roots.items():
                needed = [path.split('/', 1)[1] for path, _ in unique if path.startswith(donor + '/')]
                roots[donor] = materialize(donor, root, Path(tmp) / donor, needed)
        for path, digest in unique:
            donor, relative = path.split('/', 1)
            base = roots[donor]
            data = verify(base / relative, digest, base)
            if output:
                dest = stage / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
        if output:
            stage.chmod(0o700)
            stage.rename(output)
    print(f'{len(unique)} raw files verified; {output or args.from_cache}')


if __name__ == '__main__':
    main()
