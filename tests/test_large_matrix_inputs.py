import unittest

from local.common import load_snippet
from local.harness.dataio import large_integer_matrix
from local.harness.output_drivers import render_output_driver
from local.harness.render import extract_plain_entry
from local.harness.typespec import parse_python_snippet


class LargeMatrixInputs(unittest.TestCase):
    def test_integer_rows_round_trip(self):
        rows = [[], [-2147483648], [0, 1, 2147483647]] * 700
        it = iter(map(int, large_integer_matrix(rows).split()))
        self.assertEqual([[next(it) for _ in range(next(it))] for _ in rows], rows)
        self.assertEqual(list(it), [])
        self.assertIsNone(large_integer_matrix([[1, 2]]))
        self.assertIsNone(large_integer_matrix([[1.5]] * 2048))

    def test_only_large_matrices_use_runtime_decoding(self):
        sig = parse_python_snippet(load_snippet(2140, "python3"))
        for lang, decoder in (("c", "strtoll(mci_cursor"), ("cpp", "mci_in >> mci_value")):
            entry = extract_plain_entry(lang, load_snippet(2140, lang))
            def render(rows, expected):
                return render_output_driver(lang, sig, entry,
                                            [{"args": {"questions": rows}, "expected": expected}], "")
            self.assertNotIn(decoder, render([[2, 1]], 2))
            matrix = [[2, 1]] * 3000
            driver = render(matrix, 10)
            self.assertIn(decoder, driver)
            self.assertEqual(driver, render(matrix, 999999))
            self.assertLess(driver.count("(int[]){"), 5)
