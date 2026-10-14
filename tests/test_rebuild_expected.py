"""Real rebuild admission with an independent tiny oracle at execution boundary."""
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from local.gen_testcases import validate
from local.harness import identity, runner


class RebuildExpectedTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.corpus = self.root / "testcases"
        self.source = self.root / "differential.json"
        self.stack.enter_context(patch.object(validate, "TESTCASES_DIR", self.corpus))
        self.stack.enter_context(patch.object(validate, "REPO_ROOT", self.root))
        self.stack.enter_context(patch.object(identity, "image_digest", return_value="sha256:" + "a" * 64))
        self.stack.enter_context(patch.object(runner, "DOCKER_IMAGE", "test-tag"))
        self.run = self.stack.enter_context(patch.object(validate, "_run_reference", side_effect=self.oracle))
        # Rebuild tests isolate the reference boundary; production model coverage
        # is exercised separately by test_publication and test_checked_publication.
        self.model_check = self.stack.enter_context(patch(
            "local.gen_testcases.apply_found.verify_candidate",
            return_value={"planned": 1, "executed": 1, "missing": 0,
                          "judge_error": 0, "broken": 0, "regressed": 0}))

    @staticmethod
    def oracle(qid, lang, cases, backend):
        # An independent exact solution for the one-question q2140 fixture.
        for i, case in enumerate(cases):
            questions = case["args"]["questions"]
            assert len(questions) == 1
            if case["expected"] != questions[0][0]:
                return SimpleNamespace(status="Wrong Answer", failed_case=i, log="wrong expected")
        return SimpleNamespace(status="Accepted", failed_case=None, log="")

    def prepare(self, qid, old, new):
        path = self.corpus / str(qid) / "cases.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps([old]), encoding="utf-8")
        self.source.write_text(json.dumps([{"qid": qid, "ok": True, "cases": [new]}]), encoding="utf-8")
        return path

    def rebuild(self):
        return validate.rebuild(self.source, True,
            SimpleNamespace(allow_stale_source=True, allow_drop=False, backend="docker"))

    def test_wrong_expected_same_input_rejected_without_writing(self):
        case = {"args": {"questions": [[10, 1]]}, "expected": 10}
        path = self.prepare(2140, case, dict(case, expected=999))
        original = path.read_bytes()
        with self.assertRaises(SystemExit) as raised:
            self.rebuild()
        self.assertEqual(raised.exception.code, 3)
        self.assertEqual(path.read_bytes(), original)
        self.run.assert_called_once()

    def test_correct_expected_publishes_complete_evidence(self):
        case = {"args": {"questions": [[10, 1]]}, "expected": 10}
        path = self.prepare(2140, case, case)
        self.rebuild()
        self.assertEqual(self.run.call_count, 8)
        meta = json.loads(path.with_name("meta.json").read_text(encoding="utf-8"))
        evidence = meta["expected_validation"]
        self.assertEqual(set(evidence["statuses"].values()), {"Accepted"})
        self.assertEqual(len(evidence["inputs"]["references"]), 8)

    def test_unparsed_rule_blocks_before_reference_execution(self):
        case = {"args": {"chargeTimes": [1], "runningCosts": [1], "budget": 2}, "expected": 1}
        path = self.prepare(2398, case, case)
        original = path.read_bytes()
        with patch('local.gen_testcases.constraints.unparsed',return_value=['unreviewed constraint']), \
                self.assertRaises(SystemExit) as raised:
            self.rebuild()
        self.assertEqual(raised.exception.code, 3)
        self.run.assert_not_called()
        self.assertEqual(path.read_bytes(), original)

    def test_reference_exception_preserves_original(self):
        case = {"args": {"questions": [[10, 1]]}, "expected": 10}
        path = self.prepare(2140, case, case)
        original = path.read_bytes()
        self.run.side_effect = runner.InfrastructureError("test execution unavailable")
        with self.assertRaises(SystemExit):
            self.rebuild()
        self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
