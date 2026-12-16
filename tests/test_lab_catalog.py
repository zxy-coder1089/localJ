"""Expanded questions must fail closed on stale evidence and unsupported languages."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local.lab import catalog
from local.lab.behavior import partition_cases
from local.lab.jobs import validate_spec
from local.lab.storage import Store, LabError


class CatalogTests(unittest.TestCase):
    def test_protocol_evidence_is_separate_and_stale_evidence_is_hidden(self):
        from local.lab import problem_packages
        with tempfile.TemporaryDirectory() as tmp,patch.object(problem_packages,'DATA_DIR',Path(tmp)):
            self.assertIsNone(catalog.protocol_evidence(2630))
            (Path(tmp)/'2630.json').write_text(json.dumps({'binding':{'image':'fixture'},'descriptor':{'qid':2630}}),encoding='utf8')
            with patch.object(problem_packages,'read',return_value=None):self.assertIsNone(catalog.protocol_evidence(2630))
            row={'evidence_level':'reviewed_protocol_oracles','cases':[{}]*15,'generated_count':12,'package_sha256':'verified',
                 'reference_languages':['python3','javascript'],'execution_protocol':{'version':'test','clock':None},'limitations':['finite_tests_not_proof'],
                 'descriptor':problem_packages.describe(2630)}
            with patch.object(problem_packages,'read',return_value=row):
                out=catalog.protocol_evidence(2630);self.assertEqual(out['case_count'],15);self.assertEqual(out['reference_languages'],['python3','javascript'])
            self.assertIsNone(catalog.protocol_evidence(42))

    def row(self):
        rows, _ = catalog._extension()
        self.assertTrue(rows, 'run the extension reference gates before integration testing')
        return rows[min(rows)]

    def test_expansion_preserves_historical_scope_and_reports_readiness(self):
        data = catalog.catalog()
        self.assertGreater(data['counts']['ready'], 100)
        self.assertEqual(data['counts']['historical'], 100)
        self.assertGreater(data['counts']['total'], data['counts']['ready'])
        for row in data['problems']:
            self.assertEqual(row['ready'], bool(row['corpus_cases'] and row['available_languages']))
            if row['scope'] == 'extension':
                self.assertEqual(row['evidence_level'], 'independent_oracle_and_references' if row['generated_cases'] else 'official_examples_only')

    def test_corrupt_case_or_reference_binding_rejects_evidence(self):
        row = self.row()
        self.assertTrue(catalog._fresh(row))
        changed = deepcopy(row)
        changed['cases'][0]['expected'] = 'tampered'
        self.assertFalse(catalog._fresh(changed))
        changed['cases_sha256'] = catalog.sha(changed['cases'])
        self.assertFalse(catalog._fresh(changed))  # A new checksum cannot invent an official answer.
        changed = deepcopy(row)
        changed['bindings']['references_sha256']['cpp'] = '0' * 64
        self.assertFalse(catalog._fresh(changed))
        changed = deepcopy(row)
        changed['gates'][0]['total'] -= 1
        self.assertFalse(catalog._fresh(changed))

    def test_unverified_language_and_image_rejected_before_api_call(self):
        row = self.row()
        with self.assertRaises(ValueError):
            catalog.require_languages(row['qid'], ['java'])
        with self.assertRaises(ValueError):
            catalog.require_languages(row['qid'], ['python3'], image='sha256:changed')
        catalog.require_languages(row['qid'], ['python3', 'cpp'], image=row['gate_image'])

    def test_missing_and_stale_manifest_cannot_open_new_questions(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / 'missing.json'
            with patch.object(catalog, 'EXTENSION_FILE', missing):
                self.assertIsNone(catalog.load_cases(3))
                self.assertTrue(catalog.load_cases(1014))
            data = json.loads(catalog.EXTENSION_FILE.read_text(encoding='utf-8'))
            data['identity']['host_python'] = 'changed'
            missing.write_text(json.dumps(data), encoding='utf-8')
            with patch.object(catalog, 'EXTENSION_FILE', missing):
                self.assertIsNone(catalog.load_cases(3))

    def test_expanded_spec_and_disjoint_answer_blind_partition(self):
        row = self.row()
        qid = row['qid']
        cases = catalog.load_cases(qid)
        probes, validation, meta = partition_cases(qid, cases, 8, return_metadata=True)
        self.assertEqual(len(probes) + len(validation), len(cases))
        self.assertTrue(validation)
        self.assertFalse(meta['answers_used_for_selection'])
        self.assertFalse({catalog.sha(p['args']) for p in probes} & {catalog.sha(c['args']) for c in validation})
        self.assertTrue(all(set(p) == {'args'} for p in probes))
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'lab.db')
            model = store.save_profile({'name': 'offline', 'model_name': 'test', 'api_url': 'http://localhost:8000/v1'})
            spec = {'qids': [qid], 'model_ids': [model['id']], 'languages': ['python3', 'cpp']}
            self.assertEqual(validate_spec(spec, store)['qids'], [qid])
            with self.assertRaises(LabError):
                validate_spec({**spec, 'languages': ['java']}, store)
            with self.assertRaises(LabError):
                validate_spec({**spec, 'task': 'trans', 'source_language': 'java'}, store)


if __name__ == '__main__':
    unittest.main()
