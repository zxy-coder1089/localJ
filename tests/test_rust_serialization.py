"""Exercise character output using the same Rust serializer as the judge."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from local.harness.output_rust import SERIALIZER
from local.harness.output_protocol import PREFIX


@unittest.skipUnless(shutil.which("rustc"), "requires rustc")
class RustSerializationTests(unittest.TestCase):
    def test_char_and_char_vector(self):
        main = r'''
fn main() {
    mci_emit(0, 0, &'0');
    mci_emit(1, 0, &vec!['"', '\\', '\n', '界', '🦀']);
}
'''
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "chars.rs"
            source.write_text(SERIALIZER + main, encoding="utf-8")
            exe = source.with_suffix(".exe" if os.name == "nt" else "")
            # Type-check first, even on Windows hosts without the MSVC linker.
            subprocess.run(["rustc", "--emit=metadata", str(source),
                            "-o", str(source.with_suffix(".rmeta"))], check=True, timeout=60)
            compiled = subprocess.run(["rustc", str(source), "-o", str(exe)],
                                      stderr=subprocess.PIPE, timeout=60)
            if compiled.returncode:
                errors = compiled.stderr.decode("utf-8", "replace")
                if os.name == "nt" and "link.exe" in errors and "Visual Studio" in errors:
                    self.skipTest("Rust types checked, MSVC linker unavailable")
                self.fail(errors)
            output = subprocess.check_output([str(exe)], encoding="utf-8", timeout=10)
        lines = output.splitlines()
        self.assertEqual(len(lines), 2)
        for i, expected in enumerate(["0", ['"', "\\", "\n", "界", "🦀"]]):
            self.assertTrue(lines[i].startswith(PREFIX))
            self.assertEqual(json.loads(lines[i][len(PREFIX):]),
                             {"case": i, "op": 0, "value": expected})
