"""Read authorized, unpacked A.40 files and full Volla block OTA packages offline."""
from contextlib import contextmanager
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
from zipfile import ZipFile

from .inputs import LOCK


def fuelgauge(boot):
    if boot[:8] != b'ANDROID!':
        raise ValueError('A.40 boot image expected')
    kernel_size, _, size = struct.unpack_from('<3I', boot, 8)
    page, = struct.unpack_from('<I', boot, 36)
    if page != 2048:
        raise ValueError('unexpected A.40 page size')
    offset = page + (kernel_size + page - 1) // page * page
    ramdisk = gzip.decompress(boot[offset:offset + size])
    return subprocess.check_output(['cpio', '-i', '--quiet', '--to-stdout',
                                    'sbin/fuelgauged_static'], input=ramdisk)


def expand(data, transfer, image):
    """Rebuild only the new blocks of these locked, non-incremental v4 OTAs."""
    lines = transfer.read_text().splitlines()
    if lines[0] != '4' or lines[2:4] != ['0', '0']:
        raise ValueError('expected a full v4 transfer list')
    with subprocess.Popen(['brotli', '-dc', data], stdout=subprocess.PIPE) as br, image.open('xb') as out:
        for command in lines[4:]:
            op, ranges = command.split()
            count, *blocks = map(int, ranges.split(','))
            if op not in ('new', 'erase', 'zero') or count != len(blocks) or count % 2:
                raise ValueError(command)
            for start, end in zip(blocks[::2], blocks[1::2]):
                if not 0 <= start < end <= 2**20:
                    raise ValueError(command)
                if op != 'new':
                    out.truncate(max(end * 4096, out.seek(0, 2)))
                    continue
                out.seek(start * 4096)
                left = (end - start) * 4096
                while left:
                    chunk = br.stdout.read(min(left, 1024 * 1024))
                    if not chunk:
                        raise EOFError(command)
                    out.write(chunk)
                    left -= len(chunk)
        if br.stdout.read(1) or br.wait():
            raise ValueError('invalid block stream')


@contextmanager
def package(path):
    if path.is_dir():
        yield lambda name: (path / name).open('rb')
    else:
        with ZipFile(path) as archive:
            yield archive.open


def materialize(donor, path, work, needed):
    """Never extract archive-supplied paths. Only use names from the source lock."""
    if path.is_dir() and (path / 'vendor').is_dir() and (
            donor != 'a40' or (path / 'ramdisk/sbin/fuelgauged_static').is_file()):
        return path
    work.mkdir()
    with package(path) as read:
        if donor == 'a40':
            for name in needed:
                dest = work / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if name == 'ramdisk/sbin/fuelgauged_static':
                    with read('boot.img') as f:
                        dest.write_bytes(fuelgauge(f.read()))
                    continue
                source = 'system/' + name if name.startswith('vendor/') else name
                if path.is_dir() and (path / name).is_file():
                    source = name
                with read(source) as f, dest.open('xb') as out:
                    shutil.copyfileobj(f, out)
            return work
        spec = json.loads((LOCK.parent / 'sources.json').read_text())[donor]
        for part in sorted({name.split('/')[0] for name in needed}):
            for ext in ('.transfer.list', '.new.dat.br'):
                member = part + ext
                with read(member) as src, (work / member).open('xb') as out:
                    shutil.copyfileobj(src, out)
                with (work / member).open('rb') as f:
                    if hashlib.file_digest(f, 'sha256').hexdigest() != spec['blocks'][member]:
                        raise ValueError(f'{donor}: wrong {member}')
            image = work / (part + '.img')
            expand(work / (part + '.new.dat.br'), work / (part + '.transfer.list'), image)
            commands = []
            for name in needed:
                if not name.startswith(part + '/'):
                    continue
                (work / name).parent.mkdir(parents=True, exist_ok=True)
                inside = name if part == 'system' else name.split('/', 1)[1]
                commands.append(f'dump /{inside} {name}')
            subprocess.run(['debugfs', '-f', '-', image.resolve()], input='\n'.join(commands)+'\n',
                           cwd=work, text=True, check=True, stdout=subprocess.DEVNULL)
            image.unlink()
    return work
