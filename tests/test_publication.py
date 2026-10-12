"""Offline admission tests using real CLI, source DB, identities and file writes.

Both execution boundaries are explicit stubs. No Docker call is hidden here.
"""
import json
import sqlite3
import sys
import unittest
from contextlib import closing
from unittest.mock import patch

from local import judge
from local.gen_testcases import apply_found as apply
from local.gen_testcases import corpus_io
from local.harness.identity import IdentityUnavailable
from local.tests.test_identity_production import IdentityFixture


class PublicationTest(IdentityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.slots = self.root / "slots.db"
        with closing(sqlite3.connect(self.slots)) as con, con:
            con.execute("CREATE TABLE slots(model TEXT,lang TEXT,cand INT,task TEXT,"
                        "leetcode TEXT,qid INT,lc_origin TEXT,local_origin TEXT)")
            con.execute("INSERT INTO slots VALUES('model','python3',1,'gen','Accepted',"
                        "2616,'submissions','all_models')")
        self.source = self.root / "found.json"
        self.source.write_text(json.dumps({"2616": [
            {"args": {"nums": [0, 1], "p": 1}, "expected": 1}]}))
        for key, value in [("LOCAL_DB", self.slots), ("ALL_MODELS", self.root / "all_models"),
                           ("TESTCASES_DIR", self.root / "testcases"), ("FOUND", self.source)]:
            self.stack.enter_context(patch.object(apply, key, value))
        self.stack.enter_context(patch.object(apply, "validate",
            side_effect=lambda q, cases, *a, **k: (cases, {"execution_stub": True})))
        self.judge = self.stack.enter_context(patch.object(judge, "judge_one", side_effect=self.verdict))

    @staticmethod
    def verdict(*a, cases_override, **kw):
        n = len(cases_override)
        from local.harness.output_protocol import PROTOCOL
        from local.harness.supervised_runner import SUPERVISOR_PROTOCOL
        return {"state": "SUCCESS", "ac_status": "Accepted", "total_testcases": n, "total_correct": n,
                "_meta": {"output_protocol": PROTOCOL, "execution_supervisor": SUPERVISOR_PROTOCOL}}

    def command(self, *args):
        with patch.object(sys, "argv", ["apply_found", *args]):
            try:
                apply.main()
            except SystemExit as error:
                return error.code
        return 0

    def test_default_apply_requires_verification(self):
        original = self.corpus.read_bytes()
        self.assertEqual(self.command("--apply"), 3)
        self.assertEqual(self.corpus.read_bytes(), original)

    def test_zero_plan_is_not_success(self):
        with closing(sqlite3.connect(self.slots)) as con, con:
            con.execute("DELETE FROM slots")
        original = self.corpus.read_bytes()
        self.assertEqual(self.command("--apply", "--verify"), 3)
        self.assertEqual(self.corpus.read_bytes(), original)

    def test_missing_accepted_submission_blocks_publication(self):
        with closing(sqlite3.connect(self.slots)) as con, con:
            con.execute("INSERT INTO slots VALUES('missing','cpp',1,'gen','Accepted',"
                        "2616,'submissions','all_models')")
        original = self.corpus.read_bytes()
        self.assertEqual(self.command("--apply", "--verify"), 3)
        self.assertEqual(self.corpus.read_bytes(), original)

    def test_success_persists_verification_and_backup(self):
        self.assertEqual(self.command("--apply", "--verify"), 0)
        meta = json.loads(self.corpus.with_name("meta.json").read_text(encoding="utf-8"))
        evidence = meta["publications"][-1]
        self.assertEqual(evidence["status"], "verified")
        self.assertEqual(evidence["verification"]["planned"], evidence["verification"]["executed"])
        self.assertTrue(list(self.corpus.parent.glob("cases.json.bak_publication*")))
        self.assertEqual(meta["n_cases"], 2)

    def test_unknown_state_and_execution_exception_are_errors(self):
        original = self.corpus.read_bytes()
        for effect in (lambda *a, **k: {"state": "UNKNOWN", "ac_status": "Wrong Answer"},
                       RuntimeError("test failure")):
            self.judge.side_effect = effect
            self.assertEqual(self.command("--apply", "--verify"), 3)
            self.assertEqual(self.corpus.read_bytes(), original)

    def test_recovery_classified_from_lc_not_historical_klass(self):
        def verdict(*a, cases_override, **kw):
            out = self.verdict(cases_override=cases_override)
            if len(cases_override) == 1:
                out.update(ac_status="Wrong Answer", total_correct=0)
            return out
        self.judge.side_effect = verdict
        baseline = json.loads(self.corpus.read_text())
        stats = apply.verify_candidate(2616, baseline * 2, "docker", baseline_corpus=baseline)
        self.assertEqual(stats["recovered"], 1)
        self.assertEqual(stats["regressed"], 0)

    def test_fresh_baseline_required(self):
        self.assertIn("skipped", apply.verify_candidate(2616, [], "docker"))
        self.judge.assert_not_called()

    def test_changed_disk_code_cannot_validate(self):
        self.code.write_text("different code")
        self.assertEqual(self.command("--apply", "--verify"), 3)
        self.judge.assert_not_called()

    def test_forced_skip_is_persisted_and_corpus_not_current(self):
        self.assertEqual(self.command("--apply", "--no-verify", "--force"), 0)
        meta = json.loads(self.corpus.with_name("meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["publications"][-1]["status"], "unverified")
        self.assertTrue(meta["publications"][-1]["reasons"])
        with self.assertRaises(IdentityUnavailable):
            self.write()

    def test_metadata_failure_rolls_back_cases(self):
        original = self.corpus.read_bytes()
        real = corpus_io.atomic_save
        def fail_meta(path, *args, **kwargs):
            if path.name == "meta.json":
                raise OSError("injected metadata write failure")
            return real(path, *args, **kwargs)
        with patch.object(corpus_io, "atomic_save", side_effect=fail_meta):
            with self.assertRaises(OSError):
                self.command("--apply", "--verify")
        self.assertEqual(self.corpus.read_bytes(), original)
        self.assertFalse(self.corpus.with_name(".publishing").exists())

    def test_batch_failure_rolls_back_previously_published_problem(self):
        second = self.corpus.parent.parent / "2140" / "cases.json"
        second.parent.mkdir()
        second.write_text("[]")
        original = self.corpus.read_bytes()
        real = corpus_io.atomic_save
        def fail_second_meta(path, *args, **kwargs):
            if path.parent.name == "2140" and path.name == "meta.json":
                raise OSError("injected second problem failure")
            return real(path, *args, **kwargs)
        updates = [(self.corpus, [], {"n_cases": 0}, original),
                   (second, [{"new": True}], {"n_cases": 1}, b"[]")]
        with patch.object(corpus_io, "atomic_save", side_effect=fail_second_meta):
            with self.assertRaises(OSError):
                corpus_io.publish_batch(self.corpus.parent.parent, updates)
        self.assertEqual(self.corpus.read_bytes(), original)
        self.assertEqual(second.read_bytes(), b"[]")
        self.assertFalse((self.corpus.parent.parent / ".publishing").exists())

    def test_unfinished_batch_blocks_current_results(self):
        (self.corpus.parent.parent / ".publishing").write_text("incomplete batch")
        with self.assertRaises(IdentityUnavailable):
            self.write()


if __name__ == "__main__":
    unittest.main()
