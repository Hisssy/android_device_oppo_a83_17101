"""Validate donor files without trusting directory names or following external links."""
from hashlib import sha256
from pathlib import Path
import os
import csv
import re

ROOT = Path(__file__).resolve().parents[3]
LOCK = ROOT / 'los19/vendor-inputs/blobs.lock'
DEFAULT = ROOT.parent / 'proprietary_vendor_oppo_a83_17101'


def records():
    result = {}
    for line in LOCK.read_text().splitlines():
        digest, path, key = line.split('\t')
        for name in (path, key):
            if not re.fullmatch(r'[A-Za-z0-9_.+@/-]+', name) or name == '.':
                raise ValueError(name)
            if Path(name).is_absolute() or '..' in Path(name).parts or str(Path(name)) != name:
                raise ValueError(name)
        if path.split('/')[0] not in ('a40', 'pie', 'volla12') or not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError(path)
        if key in result:
            raise ValueError(f'duplicate key: {key}')
        result[key] = (path, digest)
    return result


def verify(path, digest, base):
    if not path.resolve().is_relative_to(base.resolve()) or not path.is_file():
        raise ValueError(f'missing or redirected input: {path}')
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f'unexpected donor version: {path}')
    return data


def cache():
    base = Path(os.environ.get('A83_VENDOR_INPUTS', DEFAULT)).resolve()
    for path, digest in set(records().values()):
        verify(base / path, digest, base)
    return base


def check_staged(source, copies, entries, tee):
    """Check actual copy destinations and final bytes against the reviewed build."""
    pending = {key for key in entries if not key.startswith('ims/')}
    staged = {}
    for pair in copies:
        src, dest = pair.split(':vendor/')
        if dest in staged:
            raise ValueError(f'duplicate vendor path: {dest}')
        staged[dest] = src
    with (LOCK.parent / 'vendor-map.tsv').open() as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            key = row['lock_key']
            if key == '-':
                continue
            pending.remove(key)
            if row['source'] != entries[key][0]:
                raise ValueError(f'unreviewed donor change: {key}')
            if not tee and key.startswith('tee/'):
                continue
            dest = row['vendor_path']
            if staged.get(dest) != row['build_input']:
                raise ValueError(f'missing or changed vendor mapping: {dest}')
            if sha256((source / staged[dest]).read_bytes()).hexdigest() != row['stable_sha256']:
                raise ValueError(f'final blob differs from reviewed vendor: {dest}')
    if pending:
        raise ValueError(f'unmapped inputs: {sorted(pending)}')
