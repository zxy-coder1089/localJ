"""Bounded capture tested with actual child processes, not mocked pipes."""
from pathlib import Path
import sys
import tempfile
import unittest
from local.harness.process_capture import capture, OUTPUT_LIMIT_RC


class CaptureTest(unittest.TestCase):
    def run_child(self, source, **limits):
        with tempfile.TemporaryDirectory() as directory:
            return capture([sys.executable, '-u', '-c', source], Path(directory),
                           limits.pop('timeout_s', 5), **limits)

    def test_success_and_nonzero_exit_preserved(self):
        for code in (0, 42):
            result = self.run_child(f'import sys; print("ready"); sys.exit({code})')
            self.assertEqual(result.returncode, code)
            self.assertEqual(result.stdout, b'ready\r\n' if sys.platform == 'win32' else b'ready\n')
            self.assertFalse(result.output_limited)

    def test_stdout_flood_is_bounded(self):
        result = self.run_child('import os\nwhile True: os.write(1,b"x"*65536)', stdout_limit=4096)
        self.assertEqual(result.returncode, OUTPUT_LIMIT_RC)
        self.assertEqual(len(result.stdout), 4096)

    def test_stderr_flood_does_not_deadlock(self):
        result = self.run_child('import os\nwhile True: os.write(2,b"x"*65536)', stderr_limit=2048)
        self.assertEqual(result.returncode, OUTPUT_LIMIT_RC)
        self.assertEqual(len(result.stderr), 2048)

    def test_timeout_preserves_partial_output(self):
        result = self.run_child('import time; print("partial",flush=True); time.sleep(30)', timeout_s=0.5)
        self.assertTrue(result.timed_out)
        self.assertEqual(result.returncode, 124)
        self.assertIn(b'partial', result.stdout)

    def test_exact_limit_is_allowed_and_both_pipes_are_drained(self):
        result = self.run_child('import os; os.write(1,b"a"*4096); os.write(2,b"b"*2048)',
                                stdout_limit=4096, stderr_limit=2048)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout), 4096)
        self.assertEqual(len(result.stderr), 2048)


if __name__ == '__main__':
    unittest.main()
