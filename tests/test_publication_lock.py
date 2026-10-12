"""Real file writes and cross-process contention, isolated from production corpus."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local.gen_testcases import corpus_io as c


class PublicationLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.a, self.b = [self.root / str(q) / 'cases.json' for q in (1, 2)]
        for path in (self.a, self.b):
            path.parent.mkdir()
            path.write_text('[0]', encoding='utf-8')
            path.with_name('meta.json').write_text('{}', encoding='utf-8')

    def updates(self):
        return [(self.a, [1], {}, b'[0]'), (self.b, [2], {}, b'[0]')]

    def test_other_process_cannot_commit_between_questions(self):
        real = c.atomic_save
        seen = []

        def interleave(path, data, **kw):
            if path == self.b:
                child = subprocess.run([sys.executable, '-B', '-c',
                    'import sys; from pathlib import Path; '
                    'from local.gen_testcases.corpus_io import publish_cases; '
                    'p=Path(sys.argv[1]); publish_cases(p,[99],{},p.read_bytes())', str(self.a)],
                    cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True)
                self.assertNotEqual(child.returncode, 0)
                self.assertIn('FileExistsError', child.stderr)
                seen.append(json.loads(self.a.read_text()))
                raise OSError('second question failed')
            return real(path, data, **kw)

        with patch.object(c, 'atomic_save', side_effect=interleave):
            with self.assertRaises(OSError):
                c.publish_batch(self.root, self.updates())
        self.assertEqual(seen, [[1]])
        self.assertEqual(self.a.read_bytes(), b'[0]')
        self.assertFalse((self.root / '.publishing').exists())

    def test_existing_root_lock_prevents_snapshot_and_write(self):
        (self.root / '.publishing').write_text('other transaction')
        with self.assertRaises(FileExistsError):
            c.publish_cases(self.a, [1], {}, b'[0]')
        self.assertFalse((self.root / '.publication_history').exists())
        self.assertEqual(self.a.read_bytes(), b'[0]')

    def test_foreign_write_is_preserved_and_lock_retained(self):
        real = c.atomic_save

        def foreign(path, data, **kw):
            if path == self.b:
                self.a.write_text('[99]')  # deliberately violates the writer protocol
                raise OSError('second question failed')
            return real(path, data, **kw)

        with patch.object(c, 'atomic_save', side_effect=foreign):
            with self.assertRaisesRegex(RuntimeError, 'Foreign write detected'):
                c.publish_batch(self.root, self.updates())
        self.assertEqual(json.loads(self.a.read_text()), [99])
        self.assertTrue((self.root / '.publishing').exists())

    def test_all_preconditions_checked_before_any_write(self):
        self.b.write_text('[77]')
        with self.assertRaisesRegex(ValueError, 'Corpus changed'):
            c.publish_batch(self.root, self.updates())
        self.assertEqual(self.a.read_bytes(), b'[0]')
        self.assertFalse((self.root / '.publishing').exists())

    def test_process_crash_leaves_admission_lock_and_recovery(self):
        code = '''
import os, sys
from pathlib import Path
from local.gen_testcases import corpus_io as c
p = Path(sys.argv[1])
real = c.atomic_save
def crash(path, data, **kw):
    real(path, data, **kw)
    if path == p:
        os._exit(23)
c.atomic_save = crash
c.publish_cases(p, [7], {}, b'[0]')
'''
        child = subprocess.run([sys.executable, '-B', '-c', code, str(self.a)],
                               cwd=Path(__file__).resolve().parents[2], capture_output=True)
        self.assertEqual(child.returncode, 23)
        self.assertEqual(json.loads(self.a.read_text()), [7])
        record = json.loads((self.root / '.publishing').read_text())
        self.assertEqual((Path(record['recovery']) / '1/cases.json').read_bytes(), b'[0]')
        with self.assertRaises(FileExistsError):
            c.publish_cases(self.a, [9], {}, self.a.read_bytes())

    def test_rollback_failure_retains_recovery_manifest(self):
        real_save, real_replace = c.atomic_save, Path.replace

        def fail_write(path, data, **kw):
            if path == self.b:
                raise OSError('failed write')
            return real_save(path, data, **kw)

        def fail_rollback(path, target):
            if path.name.endswith('.rollback'):
                raise OSError('failed rollback')
            return real_replace(path, target)

        with patch.object(c, 'atomic_save', side_effect=fail_write), patch.object(Path, 'replace', fail_rollback):
            with self.assertRaisesRegex(OSError, 'failed rollback'):
                c.publish_batch(self.root, self.updates())
        record = json.loads((self.root / '.publishing').read_text())
        recovery = Path(record['recovery'])
        self.assertEqual((recovery / '1/cases.json').read_bytes(), b'[0]')
        self.assertTrue((recovery / 'manifest.json').exists())


if __name__ == '__main__':
    unittest.main()
