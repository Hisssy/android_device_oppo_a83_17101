#!/usr/bin/env python3
"""Exercise the public importer using a private cache and disposable copies."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from blob_fixups.inputs import DEFAULT, ROOT, records


class VendorInputs(unittest.TestCase):
    def test_cache(self):
        cache = Path(os.environ.get('A83_VENDOR_INPUTS', DEFAULT)).resolve()
        importer = ROOT / 'los19/extract-files.py'

        def invoke(src, dest, ok):
            result = subprocess.run([importer, '--from-cache', src, '--output', dest],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, ok, result.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp) / 'clone'
            invoke(cache, clone, True)
            self.assertEqual({str(p.relative_to(clone)) for p in clone.rglob('*') if p.is_file()},
                             {path for path, _ in records().values()})
            self.assertEqual(clone.stat().st_mode & 0o777, 0o700)
            invoke(cache, clone, False)
            path = records()['ims/ImsService.apk'][0]
            target = clone / path
            dest = Path(tmp) / 'failed'
            target.unlink()
            invoke(clone, dest, False)
            self.assertFalse(dest.exists())
            target.symlink_to(cache / path)
            invoke(clone, dest, False)
            self.assertFalse(dest.exists())
            target.unlink()
            target.write_bytes(b'wrong donor version')
            invoke(clone, dest, False)
            self.assertFalse(dest.exists())
            shutil.copyfile(cache / path, target)
            invoke(clone, dest, True)


if __name__ == '__main__':
    unittest.main()
