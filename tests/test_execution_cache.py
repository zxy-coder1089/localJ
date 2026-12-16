import base64
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from local.lab.behavior import sha
from local.lab.execution import CachedExecution, valid_files, cache_eligible


class CacheTests(unittest.TestCase):
    def test_integrity_and_exact_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = CachedExecution(tmp, 'sha256:'+'a'*64)
            data = b'compiled artifact'
            files = [{'name': 'driver_bin', 'bytes': len(data), 'sha256': sha(data.decode()), 'data': base64.b64encode(data).decode()}]
            folder = Path(tmp)/('b'*64)
            cache.publish(folder, 'b'*64, files)
            self.assertTrue(cache.cached(folder, 'b'*64))
            self.assertFalse(cache.cached(folder, 'c'*64))
            (folder/'driver_bin').write_bytes(b'corrupted')
            self.assertFalse(cache.cached(folder, 'b'*64))

    def test_reject_path_traversal_and_oversize(self):
        item = {'name':'driver_bin', 'bytes':1, 'sha256':'a'*64}
        for path in ('../outside', '/absolute', 'C:/outside', 'bin\\escape', 'manifest.json'):
            bad = dict(item, name=path)
            with self.subTest(path=path), self.assertRaises(ValueError):
                valid_files([bad])
        with self.assertRaises(ValueError):
            valid_files([dict(item, bytes=65*1024*1024)])
        with self.assertRaises(ValueError):
            valid_files([deepcopy(item), deepcopy(item)])

    def test_compile_time_observations_are_not_reused(self):
        self.assertTrue(cache_eligible('cpp','class Solution {};'))
        self.assertFalse(cache_eligible('python3','class Solution: pass'))
        for marker in ('__TIME__','__DATE__','__TIMESTAMP__'):
            self.assertFalse(cache_eligible('cpp',f'const char *time = {marker};'))
