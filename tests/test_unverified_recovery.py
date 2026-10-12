"""Real publication/identity integration; Docker execution alone is stubbed."""
import hashlib
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from local.tests.test_identity_production import IdentityFixture
from local.gen_testcases import apply_found, corpus_io
from local.harness.identity import corpus_admission, identity_errors


class RecoveryTest(IdentityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.before = self.corpus.read_bytes()
        self.cases = json.loads(self.before)
        self.corpus.with_name('meta.json').write_text(json.dumps({'publications': [{
            'status': 'unverified', 'new_sha256': hashlib.sha256(self.before).hexdigest()
        }]}))
        db = self.root / 'local.db'
        with closing(sqlite3.connect(db)) as con, con:
            con.execute('CREATE TABLE slots(qid,model,lang,cand,task,leetcode,lc_origin,local_origin)')
            con.execute("INSERT INTO slots VALUES(2616,'model','python3',1,'gen','Accepted','submissions','all_models')")
        self.stack.enter_context(patch.object(apply_found, 'LOCAL_DB', db))
        self.stack.enter_context(patch.object(apply_found, 'ALL_MODELS', self.root / 'all_models'))
        self.stack.enter_context(patch('local.gen_testcases.validate.validate_expected',
                                      return_value={'execution_stub': True}))
        self.judge = self.stack.enter_context(patch('local.judge.judge_one', side_effect=self.accept))

    def publish(self):
        corpus_io.publish_checked_cases(self.corpus, self.cases, self.before, 'repair')

    def test_repair_unverified_and_keep_execution_evidence_nonpublishable(self):
        self.publish()
        self.assertEqual(self.judge.call_count, 2)
        self.assertEqual(corpus_admission(2616, self.corpus.parent.parent), 'verified')
        meta = json.loads(self.corpus.with_name('meta.json').read_text())
        result = meta['publications'][-1]['verification']['results'][0]
        self.assertIn('corpus_admission', identity_errors(result['identity']))
        self.assertEqual(result['candidate_sha256'], result['baseline_sha256'])

    def test_execution_failure_preserves_unverified_files(self):
        old_meta = self.corpus.with_name('meta.json').read_bytes()
        self.judge.side_effect = RuntimeError('execution unavailable')
        with self.assertRaisesRegex(ValueError, 'model admission failed'):
            self.publish()
        self.assertEqual(self.corpus.read_bytes(), self.before)
        self.assertEqual(self.corpus.with_name('meta.json').read_bytes(), old_meta)

    def test_concurrent_corpus_change_prevents_publication(self):
        def mutate(*args, **kwargs):
            self.corpus.write_text('[]')
            return self.accept()
        self.judge.side_effect = mutate
        with self.assertRaisesRegex(ValueError, 'model admission failed'):
            self.publish()
        self.assertEqual(self.corpus.read_text(), '[]')
        self.assertEqual(corpus_admission(2616, self.corpus.parent.parent), 'unverifiable')

    def test_active_publication_does_not_execute(self):
        (self.corpus.parent.parent / '.publishing').write_text('active')
        with self.assertRaisesRegex(ValueError, 'model admission failed'):
            self.publish()
        self.judge.assert_not_called()


if __name__ == '__main__':
    unittest.main()
