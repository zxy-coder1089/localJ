import copy
import unittest
from unittest.mock import patch

from local.gen_testcases.validate import golden_one, REFERENCE_PROTOCOL
from local.harness.runner import ExecResult
from local.tools.verify_release import golden_errors
from local.harness.evidence import valid_measurement


class ReleaseEvidenceTest(unittest.TestCase):
    def test_invalid_measurements_cannot_pass_artifact_gate(self):
        for value in (float('nan'), float('inf'), -float('inf'), -1, True, None):
            with self.subTest(value=value):
                self.assertFalse(valid_measurement(value))
                row = dict(qid=1, lang='python3', status_full='Accepted',
                           runtime_ms=value, protocol=REFERENCE_PROTOCOL, fingerprint='fp')
                self.assertTrue(golden_errors([row], {(1, 'python3')}, 'fp', REFERENCE_PROTOCOL))
        for value in (0, 0.0, 1.25):
            self.assertTrue(valid_measurement(value))

    def test_reference_matrix_requires_exact_pairs_all_accepted_and_runtime(self):
        row = {"qid": 1, "lang": "python3", "status_full": "Accepted", "runtime_ms": 0.0,
               "protocol": REFERENCE_PROTOCOL, "fingerprint": "fp"}
        expected = {(1, "python3")}
        self.assertEqual(golden_errors([row], expected, "fp", REFERENCE_PROTOCOL), [])
        for change in ({"qid": 2}, {"status_full": "Wrong Answer"}, {"runtime_ms": None},
                       {"fingerprint": "old"}, {"protocol": -1}):
            bad = dict(row, **change)
            self.assertTrue(golden_errors([bad], expected, "fp", REFERENCE_PROTOCOL))
        self.assertTrue(golden_errors([row, copy.deepcopy(row)], expected, "fp", REFERENCE_PROTOCOL))

    def test_observed_zero_differs_from_missing_timing(self):
        cases = [{"args": {}, "expected": 0, "votes": ["python3"]}]
        for observed, expected in [(True, 0.0), (False, None)]:
            result = ExecResult("Accepted", runtime_ms=0, runtime_available=observed,
                                memory_available=observed, wall_ms=10)
            with patch("local.gen_testcases.validate._run_reference", return_value=result) as execute:
                row = golden_one(1, "python3", cases, "docker")
            self.assertEqual(row["runtime_ms"], expected)
            self.assertEqual(row["runtime"], "0 ms" if observed else "")
            self.assertEqual(execute.call_count, 1)


if __name__ == "__main__":
    unittest.main()
