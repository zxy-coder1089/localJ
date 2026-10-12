"""Admission uses real files and identity; execution is explicitly stubbed."""
import hashlib
import json
import unittest
from unittest.mock import patch

from local.gen_testcases import corpus_io as c
from local.harness.identity import corpus_admission
from local.tests.test_identity_production import IdentityFixture


class CheckedPublicationTest(IdentityFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.references = self.stack.enter_context(patch(
            'local.gen_testcases.validate.validate_expected', return_value={'test_execution_stub': True}))
        self.models = self.stack.enter_context(patch(
            'local.gen_testcases.apply_found.verify_candidate', return_value={
                'planned': 1, 'executed': 1, 'missing': 0, 'judge_error': 0,
                'broken': 0, 'regressed': 0}))
        self.before = self.corpus.read_bytes()
        self.cases = [{'args': {'nums': [0, 1], 'p': 1}, 'expected': 1}]

    def admission(self):
        return corpus_admission(2616, self.corpus.parent.parent)

    def test_complete_checked_publication_binds_exact_written_bytes(self):
        c.publish_checked_cases(self.corpus, self.cases, self.before, 'test')
        self.assertEqual(self.admission(), 'verified')
        meta = json.loads(self.corpus.with_name('meta.json').read_text())
        self.assertEqual(meta['publications'][-1]['new_sha256'], hashlib.sha256(self.corpus.read_bytes()).hexdigest())
        self.references.assert_called_once()
        self.models.assert_called_once()
        self.assertEqual(self.models.call_args.kwargs['baseline_corpus'], json.loads(self.before))

    def test_unchecked_edit_cannot_inherit_verified(self):
        c.publish_checked_cases(self.corpus, self.cases, self.before, 'test')
        self.corpus.write_text('[]')
        self.assertEqual(self.admission(), 'unverifiable')

    def test_legacy_is_an_exact_frozen_allowlist(self):
        self.assertEqual(self.admission(), 'legacy')
        self.corpus.write_text('[]')
        self.assertEqual(self.admission(), 'unverifiable')
        self.corpus.write_bytes(self.before)
        (self.corpus.parent.parent / '_legacy_admission.json').unlink()
        self.assertEqual(self.admission(), 'unverifiable')

    def test_reference_failure_preserves_files(self):
        self.references.side_effect = ValueError('wrong expected')
        with self.assertRaisesRegex(ValueError, 'wrong expected'):
            c.publish_checked_cases(self.corpus, self.cases, self.before, 'test')
        self.models.assert_not_called()
        self.assertEqual(self.corpus.read_bytes(), self.before)

    def test_every_model_admission_failure_blocks_write(self):
        good = dict(self.models.return_value)
        for change in ({'planned': 0, 'executed': 0}, {'executed': 0},
                       {'missing': 1}, {'judge_error': 1}, {'broken': 1},
                       {'regressed': 1}, {'skipped': 'no database'}):
            with self.subTest(change=change):
                self.models.return_value = dict(good, **change)
                with self.assertRaisesRegex(ValueError, 'model admission failed'):
                    c.publish_checked_cases(self.corpus, self.cases, self.before, 'test')
                self.assertEqual(self.corpus.read_bytes(), self.before)

    def test_explicit_unknown_override_never_enters_current(self):
        with patch('local.gen_testcases.constraints.unparsed', return_value=['unknown rule']):
            with self.assertRaisesRegex(ValueError, 'unparsed constraints'):
                c.publish_checked_cases(self.corpus, self.cases, self.before, 'test')
            c.publish_checked_cases(self.corpus, self.cases, self.before, 'test', allow_unparsed=True)
        self.assertEqual(self.admission(), 'unverified')


if __name__ == '__main__':
    unittest.main()
