from contextlib import ExitStack
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from local.tools import run_batch as rb, translation_references as refs


class SharedReferences(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / "local/results/trans/test"
        self.bank = self.root / "solutions/reference"
        self.db = self.root / "main.db"
        self.args = SimpleNamespace(batch="test", src_lang="python3", languages="C,Java",
                                    temperature=0, samples=2, source_mode=refs.MODE,
                                    key="offline-stub", workers=1, max_tokens=128)
        self.models = ["one", "two"]
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE "references"(id INTEGER, qid, language, attempt_num, code)')
            db.execute('INSERT INTO "references" VALUES (7, 10, "Python3", 1, "same reference")')
        db.close()
        stack = ExitStack()
        self.addCleanup(stack.close)
        for mod, name, value in [
            (rb, "ROOT", self.root), (rb, "MAIN_DB", self.db), (rb, "DATA", self.root),
            (rb, "BATCH_DIR", self.root), (refs, "REFERENCE_DIR", self.bank),
            (refs.identity, "image_digest", lambda: "sha256:" + "b"*64),
            (refs.identity, "judge_source_closure", lambda: ()),
            (refs.identity, "corpus_admission", lambda q: "verified"),
            (refs.identity, "corpus_content_sha", lambda q: "c"*64),
            (refs.identity, "template_sha", lambda q, s: {"target": "d"*64}),
        ]:
            stack.enter_context(patch.object(mod, name, value))
        stack.enter_context(patch("local.common.load_snippet", return_value="stub interface"))
        stack.enter_context(patch.object(rb, "source_index", side_effect=AssertionError("legacy source")))
        self.judge = stack.enter_context(patch.object(refs, "judge_one", side_effect=self.check))
        self.run = stack.enter_context(patch.object(rb, "run", side_effect=self.translate))
        self.status = rb.Status("test", self.models)

    def check(self, path, task, *args, **kwargs):
        ok = not path.name.startswith("11_")
        return dict(state="SUCCESS", ac_status="Accepted" if ok else "Wrong Answer",
                    total_correct=int(ok), total_testcases=1,
                    _meta=dict(output_protocol=refs.PROTOCOL, execution_supervisor=refs.SUPERVISOR_PROTOCOL))

    def translate(self, cmd, log):
        self.assertIn("local.tools.trans_pilot", cmd)
        dest = self.root / cmd[cmd.index("--out-dir")+1]
        records = self.root / cmd[cmd.index("--records")+1]
        rows = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["qid"] for r in rows], [10, 10])
        for r in rows:
            self.assertIn("same reference", r["prompt"])
            target = refs.KEY_TO_LABEL[r["tgt"]]
            (dest / f"10_Python3_{target}_{r['attempt']}.txt").write_text("translated")

    def execute(self, qids):
        rb.run_trans(self.args, self.models, qids, None, self.status, self.root/"log")

    def test_shared_across_models_targets_and_attempts(self):
        (self.bank/"11").mkdir(parents=True)
        (self.bank/"11/11_Python3_ans1.txt").write_text("incorrect")
        self.execute([10, 11, 12])
        self.assertEqual(self.run.call_count, 4)
        self.assertEqual(sum(c.args[1] == "gen" for c in self.judge.call_args_list), 2)
        digest = hashlib.sha256(b"same reference").hexdigest()
        snapshots = list((self.work/"sources").glob("*/*.txt"))
        self.assertEqual(len(snapshots), 4)
        self.assertEqual({hashlib.sha256(p.read_bytes()).hexdigest() for p in snapshots}, {digest})
        metrics = json.loads((self.root/"test.metrics.json").read_text(encoding="utf-8"))
        self.assertEqual(metrics["source_mode"], refs.MODE)
        self.assertEqual(metrics["reference_sources"][0]["sha256"], digest)
        self.assertIn("references/7", metrics["reference_sources"][0]["origin"])
        self.assertEqual([x["reason"] for x in metrics["references"]["skipped"]], ["rejected", "missing"])
        for m in self.models:
            self.assertEqual(self.status.data["models"][m]["missing_source"], 8)
            self.assertEqual(metrics["models"][m]["pairs"]["python3->c"]["slots"], 1)
            result = json.loads((self.work/f"results/{m}/10/10_python3_c_1.json").read_text())
            self.assertEqual(result["reference_sha256"], digest)

    def test_no_eligible_source(self):
        self.execute([12])
        self.run.assert_not_called()
        self.judge.assert_not_called()
        self.assertEqual(self.status.data["state"], "failed")
        self.assertEqual(self.status.data["references"]["skipped"][0]["qid"], 12)

    def test_corrected_attempt_and_asan_required(self):
        (self.bank/"47").mkdir(parents=True)
        (self.bank/"47/47_C++_ans2.txt").write_text("corrected")
        self.assertEqual(refs.candidate(None, 47, "cpp")[0], "corrected")
        self.args.src_lang = "cpp"
        self.execute([47])
        self.assertIn("asan_incomplete", self.status.data["references"]["skipped"][0]["detail"])
        self.run.assert_not_called()

    def test_bad_corpus_and_legacy_modes_fail_closed(self):
        for mode in ("generate", "existing"):
            self.args.source_mode = mode
            with self.assertRaises(ValueError):
                self.execute([10])
        self.args.source_mode = refs.MODE
        with patch.object(refs.identity, "corpus_admission", return_value="publishing"):
            self.execute([10])
        self.run.assert_not_called()
        self.judge.assert_not_called()

    def test_incomplete_target_does_not_erase_other_results(self):
        def check(path, task, *args, **kw):
            if task == "trans" and path.name.endswith("Java_1.txt"):
                raise refs.runner.InfrastructureError("compiler memory exhaustion")
            return self.check(path, task, *args, **kw)
        self.judge.side_effect = check
        self.execute([10])
        metrics = json.loads((self.root/"test.metrics.json").read_text(encoding="utf-8"))
        for model in self.models:
            self.assertEqual(self.status.data["models"][model]["judge_failed"], 1)
            self.assertEqual(list(metrics["models"][model]["pairs"]), ["python3->c"])

    def test_compiler_memory_is_not_a_model_failure(self):
        self.judge.side_effect = refs.runner.InfrastructureError("compiler memory exhaustion")
        self.execute([10])
        self.assertEqual(self.status.data["references"]["skipped"][0]["detail"], "compiler_memory")
        self.run.assert_not_called()
