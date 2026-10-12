"""Production extraction -> writer -> cache tests; only execution/image are stubbed."""
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from local import common
from local.dashboard.scripts import judge_all_models as batch
from local.harness import identity as identity


class IdentityFixture:
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = root
        self.db = root / "source.db"
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("CREATE TABLE gen_codes(id INTEGER PRIMARY KEY, qid INTEGER, "
                        "model_name TEXT, language TEXT, attempt_num INTEGER, code TEXT)")
            con.execute("INSERT INTO gen_codes VALUES(1,2616,'model','Python3',1,?)",
                        ("class Solution:\r\n    pass\r\n",))
        corpus = root / "testcases" / "2616"
        corpus.mkdir(parents=True)
        self.corpus = corpus / "cases.json"
        self.corpus.write_text('[{"args":{"nums":[1],"p":0},"expected":0}]', encoding="utf-8")
        import hashlib
        (corpus.parent / "_legacy_admission.json").write_text(json.dumps({
            "corpus_sha256": {"2616": hashlib.sha256(self.corpus.read_bytes()).hexdigest()}
        }), encoding="utf-8")
        snippets = root / "snippets" / "2616"
        snippets.mkdir(parents=True)
        for label in common.LANG_LABELS:
            (snippets / f"{label}.json").write_text(json.dumps("template " + label), encoding="utf-8")
        self.snippets = snippets
        self.args = SimpleNamespace(max_cases=1000, run_timeout_s=5, attempt=1)
        for target, key, value in [
            (batch, "ORIG_DB", self.db), (batch, "OUT_ROOT", root / "all_models"),
            (common, "TESTCASES_DIR", root / "testcases"),
            (common, "SNIPPETS_DIR", root / "snippets"),
        ]:
            self.stack.enter_context(patch.object(target, key, value))
        self.stack.enter_context(patch.object(batch, "load_ft_test_qids", return_value=[2616]))
        self.stack.enter_context(patch.object(identity, "image_digest", return_value="sha256:" + "a" * 64))
        self.execution = self.stack.enter_context(patch.object(batch, "judge_one", side_effect=self.accept))
        self.code = batch.extract("model", 1)[0]
        self.result = root / "all_models/model/results/2616/2616_python3_1.json"

    @staticmethod
    def accept(*args, **kwargs):
        from local.harness.output_protocol import PROTOCOL
        from local.harness.supervised_runner import SUPERVISOR_PROTOCOL
        return {"state": "SUCCESS", "ac_status": "Accepted", "total_testcases": 1,
                "total_correct": 1, "_meta": {"completed": True, "output_protocol": PROTOCOL,
                                               "execution_supervisor": SUPERVISOR_PROTOCOL}}

    def write(self):
        return batch.judge_slot(self.code, self.result, self.args)[0]

    def current(self):
        return batch._result_is_current(self.result, 2616, self.args)


class ProductionIdentityTest(IdentityFixture, unittest.TestCase):
    def test_missing_output_protocol_cannot_be_published(self):
        result = self.accept()
        result['_meta'].pop('output_protocol')
        self.execution.side_effect = None
        self.execution.return_value = result
        with self.assertRaises(identity.IdentityUnavailable):
            self.write()
        self.assertFalse(self.result.exists())

    def test_real_writer_then_resume_and_explicit_slot(self):
        result = self.write()
        self.assertTrue(self.current())
        self.assertEqual(result["_identity"]["slot"],
                         {"qid": 2616, "model": "model", "lang": "python3", "attempt": 1, "task": "gen"})
        self.assertTrue(result["_meta"]["completed"])
        self.assertEqual(result["_identity"]["submission"]["gen_codes_id"], 1)

    def test_language_keys_and_labels_resolve_same_code(self):
        a = identity.submission_sha_from_db(self.db, 2616, "model", "python3")
        b = identity.submission_sha_from_db(self.db, 2616, "model", "Python3")
        self.assertEqual(a, b)
        self.assertTrue(a["found"])
        self.assertEqual(a["sha"], identity.code_sha(self.code.read_text()))

    def test_database_code_change_invalidates_real_cache(self):
        self.write()
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("UPDATE gen_codes SET code='different code'")
        self.assertFalse(self.current())

    def test_committed_wal_code_change_is_visible(self):
        self.write()
        con = sqlite3.connect(self.db)
        self.addCleanup(con.close)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("UPDATE gen_codes SET code='committed WAL change'")
        con.commit()
        self.assertFalse(self.current())

    def test_wrong_disk_code_cannot_be_published(self):
        self.code.write_text("different code", encoding="utf-8")
        with self.assertRaises(identity.IdentityUnavailable):
            self.write()
        self.execution.assert_not_called()
        self.assertFalse(self.result.exists())

    def test_same_count_corpus_edit_invalidates(self):
        self.write()
        self.corpus.write_text('[{"args":{"nums":[2],"p":0},"expected":0}]', encoding="utf-8")
        self.assertFalse(self.current())

    def test_other_problem_does_not_invalidate(self):
        self.write()
        other = self.corpus.parent.parent / "99"
        other.mkdir()
        (other / "cases.json").write_text("[]")
        self.assertTrue(self.current())

    def test_other_language_template_used_for_representability_invalidates(self):
        self.write()
        (self.snippets / "C++.json").write_text(json.dumps("new C++ template"))
        self.assertFalse(self.current())

    def test_missing_nested_evidence_never_compares_equal(self):
        good = self.write()["_identity"]
        for field, value in [("submission", {"sha": None, "found": False}),
                             ("template", {"signature": None, "target": None}),
                             ("image", "unavailable:ImageUnavailable"), ("slot", {})]:
            with self.subTest(field=field):
                bad = copy.deepcopy(good)
                bad[field] = value
                self.assertTrue(identity.identity_mismatch(bad, bad))

    def test_missing_template_and_image_fail_closed(self):
        self.write()
        with patch.object(identity, "image_digest", side_effect=identity.ImageUnavailable("offline")):
            self.assertFalse(self.current())
        (self.snippets / "Python3.json").unlink()
        self.assertFalse(self.current())

    def test_changes_during_execution_do_not_overwrite_old_result(self):
        self.write()
        old = self.result.read_bytes()
        def mutate(*a, **k):
            self.corpus.write_text("[]")
            return self.accept()
        self.execution.side_effect = mutate
        with self.assertRaises(identity.IdentityUnavailable):
            self.write()
        self.assertEqual(self.result.read_bytes(), old)

    def test_incomplete_execution_not_published(self):
        self.execution.side_effect = lambda *a, **k: {"state": "UNSUPPORTED", "ac_status": "Compile Error"}
        with self.assertRaises(identity.IdentityUnavailable):
            self.write()
        self.assertFalse(self.result.exists())

    def test_attempt_selection_ignores_residual_files_and_chooses_latest_row(self):
        self.code.with_name("2616_Python3_2.txt").write_text("old attempt")
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("INSERT INTO gen_codes VALUES(2,2616,'model','Python3',1,'new code')")
        files = batch.extract("model", 1)
        self.assertEqual(files, [self.code])
        self.assertEqual(self.code.read_text(), "new code")
        result = self.write()
        self.assertEqual(result["_identity"]["submission"]["gen_codes_id"], 2)

    def test_effective_config_change_invalidates(self):
        self.write()
        self.args.run_timeout_s = 6
        self.assertFalse(self.current())


if __name__ == "__main__":
    unittest.main()
