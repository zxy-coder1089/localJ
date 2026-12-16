import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local.common import LANGS, load_snippet
from local.tools import batch_inputs, run_batch
from local.tools.submission_format import adapt, generation_prompt, CONTRACT
from local.tools.gen_pilot import clean_code
from local.tools.behavior_matrix import load_codes


class TestBatchIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "local/results/runs/test"
        self.batches = self.base / "local/results/batches"
        self.batches.mkdir(parents=True)
        self.record = {"problem_id": 40, "target_lang": "C++"}
        self.raw = self.batches / "test.model.s1.json"

    def test_interfaces(self):
        for lang in LANGS:
            with self.subTest(lang=lang):
                snippet = load_snippet(40, lang)
                self.assertEqual(adapt(40, lang, snippet)[0], snippet)
                wrapped, kind = adapt(40, lang, "return 1")
                self.assertEqual(kind, "body")
                self.assertIn("return 1", wrapped)
                self.assertEqual(adapt(40, lang, wrapped)[0], wrapped)
        fixed, kind = adapt(40, "C++", "vector<vector<int>> combinationSum2(vector<int>& v, int n) {return {};}")
        self.assertEqual(kind, "method")
        self.assertEqual(fixed.count("combinationSum2"), 1)
        self.assertIn("public:", fixed)
        self.assertEqual(adapt(40, "C++", "")[1], "unsupported")

    def test_java_braced_body_keeps_helper_at_class_scope(self):
        raw = "{ return helper(); }\nprivate List<List<Integer>> helper() { return null; }"
        code, kind = adapt(40, "Java", raw)
        self.assertEqual(kind, "body")
        self.assertIn(raw, code)
        before = code.split("private List", 1)[0]
        self.assertEqual(before.count("{") - before.count("}"), 1)
        self.assertEqual(adapt(40, "Java", code), (code, "complete"))

    def test_python_indentation(self):
        src = clean_code("    if target:\n        return []\n    return [[1]]")
        code, kind = adapt(40, "Python3", src)
        self.assertEqual(kind, "body")
        compile(code, "<submission>", "exec")
        self.assertIn("            return []\n        return [[1]]", code)

    def test_prompt(self):
        p = ("Example\n- Strictly follow the interface: abc\n"
             "Output ONLY the code of the function body\nFunction/Class Interface:\nclass Solution")
        self.assertIn(CONTRACT, generation_prompt(p))
        self.assertTrue(generation_prompt(p).endswith("class Solution"))
        self.assertIn(CONTRACT, run_batch._trans_prompt("src", "header", "C", "C++"))

    def test_all_pairs_and_single_direction(self):
        self.assertEqual(run_batch.translation_slots(range(100), LANGS, LANGS, 1), 9000)
        self.assertEqual(run_batch.translation_slots([40], ["c"], ["c", "cpp"], 5), 5)

    def test_failed_command_does_not_continue_or_log_key(self):
        log = self.base / "test.log"
        with patch.object(run_batch.subprocess, "call", return_value=1):
            with self.assertRaises(RuntimeError):
                run_batch.run(["python", "-m", "fake", "--key", "secret"], log)
        self.assertNotIn("secret", log.read_text())

    def test_missing_source_verdict_never_falls_back_to_another_program(self):
        path = self.base / "source.json"
        path.write_text(json.dumps(dict(state="SUCCESS", ac_status="Accepted", total_correct=2,
                                        total_testcases=2, _identity={"submission": {"sha": "old"}})))
        self.assertIsNone(batch_inputs.verdict(path, "new code"))

    def test_frozen_inputs(self):
        data = dict(model="model", results=[dict(self.record, code="{ return {}; }")], failed=[])
        self.raw.write_text(json.dumps(data))
        self.assertEqual(batch_inputs.stage(self.root, self.raw, "model", 1, [self.record]), 1)
        with self.assertRaises(sqlite3.IntegrityError):
            batch_inputs.stage(self.root, self.raw, "model", 1, [self.record])
        with patch("local.tools.behavior_matrix.ROOT", self.base):
            self.assertIn("class Solution", load_codes("model", 40, 1, "test")["C++", 1])
        data["failed"] = [self.record]
        self.raw.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            batch_inputs.stage(self.root, self.raw, "model", 2, [self.record])
        data["results"] = []
        self.raw.write_text(json.dumps(data))
        self.assertEqual(batch_inputs.stage(self.root, self.raw, "model", 2, [self.record]), 0)
        (self.batches / "test.status.json").write_text(json.dumps(dict(
            models={"model": {"samples": 2}}, languages=["C++"], qids=[40],
            state="done", updated_at="2026")))
        with patch.object(batch_inputs, "LOCAL_DIR", self.base / "local"), \
             patch.object(batch_inputs, "RUNS", self.root.parent):
            src = batch_inputs.source_index("model", [40], ["C++"], 2, self.base / "missing")
            self.assertEqual(set(src), {(40, "C++", 1)})

    def test_missing_never_counts(self):
        path = self.root / "model/results/40"
        path.mkdir(parents=True)
        result = dict(state="SUCCESS", ac_status="Accepted", total_testcases=1, total_correct=1)
        def metrics():
            return run_batch.compute_metrics(["model"], [40], ["C++"], 2,
                                             result_root=self.root)["models"]
        (path / "40_cpp_1.json").write_text(json.dumps(result))
        self.assertFalse(metrics())
        (path / "40_cpp_2.json").write_text(json.dumps(dict(result, state="INCOMPLETE")))
        self.assertFalse(metrics())
        (path / "40_cpp_2.json").write_text(json.dumps(dict(result, ac_status="Wrong Answer", total_correct=0)))
        self.assertEqual(metrics()["model"]["pass1"], .5)
        self.assertEqual(metrics()["model"]["passN_rate"], 1.)
        self.assertEqual(metrics()["model"]["unstable"], 1)
        (path / "40_c_cpp_1.json").write_text(json.dumps(result))
        pairs = run_batch.compute_trans_metrics("model", [40], "c", ["cpp"], 2, path.parent)
        self.assertEqual(pairs["models"]["model"]["pairs"], {})


if __name__ == "__main__":
    unittest.main()
