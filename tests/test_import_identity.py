"""Small real-file/SQLite import regression, independent of production databases."""
import json
import sqlite3
import unittest
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

from local.dashboard.scripts import import_local_results as importer
from local.tests.test_identity_production import IdentityFixture


class ImportIdentityTest(IdentityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.args.max_cases = importer.CURRENT_CONFIG["max_cases"]
        self.out = self.root / "imported.db"
        skeleton = [dict(model="model", qid=2616, task="gen", source_type="generation",
                         lang="python3", src_lang="", tgt_lang="", cand=i,
                         leetcode="Accepted", origin="submissions") for i in (1, 2)]
        for key, value in [("REPO", self.root), ("ORIG_DB", self.db),
                           ("OUT_DB", self.out), ("ALL_MODELS", self.root / "all_models"),
                           ("EXCLUDED_MODELS", {})]:
            self.stack.enter_context(patch.object(importer, key, value))
        for key, value in [("load_ft_test_qids", [2616]), ("load_split", {}),
                           ("load_leetcode_side", skeleton), ("load_problem_meta", {}),
                           ("load_audit_cache", []), ("load_local_early", [])]:
            self.stack.enter_context(patch.object(importer, key, return_value=value))
        importer.corpus_size.cache_clear()
        self.addCleanup(importer.corpus_size.cache_clear)

    def run_import(self):
        importer.import_database(SimpleNamespace(show=False))

    def rows(self, table="slots"):
        with closing(sqlite3.connect(self.out)) as con:
            return con.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()

    def statuses(self):
        with closing(sqlite3.connect(self.out)) as con:
            return con.execute("SELECT cand,stale,identity_status FROM slots ORDER BY cand").fetchall()

    def test_full_incremental_match_current_stale_missing(self):
        self.write()
        self.run_import()
        self.assertEqual(self.statuses(), [(1, 0, "current"), (2, 1, "missing")])
        with closing(sqlite3.connect(self.out)) as con:
            self.assertEqual(con.execute("SELECT klass FROM slots WHERE cand=1").fetchone()[0], "agrees")
        self.corpus.write_text('[{"args":{"nums":[7],"p":0},"expected":0}]')
        importer.refresh_local_only()
        incremental = {t: self.rows(t) for t in ("slots", "local_results", "problems", "runs")}
        # An unadmitted edit is stronger than ordinary staleness: its corpus
        # no longer matches either publication evidence or the legacy manifest.
        self.assertEqual(self.statuses(), [(1, 1, "unverifiable"), (2, 1, "missing")])
        self.run_import()
        self.assertEqual(incremental, {t: self.rows(t) for t in incremental})

    def test_old_result_is_retained_but_unverifiable(self):
        result = self.write()
        result.pop("_identity")
        self.result.write_text(json.dumps(result))
        self.run_import()
        self.assertEqual(self.statuses()[0], (1, 1, "unverifiable"))
        with closing(sqlite3.connect(self.out)) as con:
            self.assertEqual(con.execute("SELECT local FROM slots WHERE cand=1").fetchone()[0], "Accepted")

    def test_removed_result_does_not_leave_current_ghost(self):
        self.write()
        self.run_import()
        self.result.unlink()
        importer.refresh_local_only()
        self.assertEqual(self.statuses(), [(1, 1, "missing"), (2, 1, "missing")])

    def test_wrong_profile_is_stale(self):
        self.args.run_timeout_s = 10
        self.write()
        self.run_import()
        self.assertEqual(self.statuses()[0], (1, 1, "stale"))

    def test_incomplete_result_not_current(self):
        result = self.write()
        result["state"] = "UNKNOWN"
        self.result.write_text(json.dumps(result))
        self.run_import()
        self.assertEqual(self.statuses()[0], (1, 1, "unverifiable"))


if __name__ == "__main__":
    import unittest
    unittest.main()
