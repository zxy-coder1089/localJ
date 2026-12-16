"""Catalog batching must retain the same admission checks as a live read."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from local.lab import catalog, problem_packages as packages, testcase_workflow as flow
from local.lab.behavior import sha


class CatalogSnapshotTests(unittest.TestCase):
    def test_snapshot_and_live_binding_have_identical_identity(self):
        from local.lab import mysql_runtime
        descriptor = {'official': [], 'kind': 'database'}
        with patch.object(mysql_runtime, 'identity', return_value={'image': 'native-fixture'}):
            context = packages.CatalogReadContext()
            for qid in (42, 1693, 1211, 1633, 1661):
                self.assertEqual(context.binding(qid, 'fixture', descriptor),
                                 packages.binding(qid, 'fixture', descriptor))
            context.verify()

    def test_valid_and_tampered_packages_agree_in_both_read_paths(self):
        descriptor = {'official': [], 'kind': 'algorithm'}
        with tempfile.TemporaryDirectory() as folder:
            context = packages.CatalogReadContext()
            row = {'version': packages.VERSION, 'binding': packages.binding(42, 'fixture', descriptor),
                   'descriptor': descriptor, 'cases': [{'args': {}, 'expected': 1}], 'gates_passed': True}
            row['package_sha256'] = sha(row)
            path = Path(folder) / '42.json'
            path.write_text(json.dumps(row), encoding='utf8')
            self.assertIsNotNone(packages.read(42, 'fixture', directory=folder))
            self.assertEqual(packages.read(42, 'fixture', directory=folder),
                             packages.read(42, 'fixture', directory=folder, _catalog_context=context))
            row['cases'][0]['expected'] = 2
            path.write_text(json.dumps(row), encoding='utf8')
            self.assertIsNone(packages.read(42, 'fixture', directory=folder))
            self.assertIsNone(packages.read(42, 'fixture', directory=folder, _catalog_context=context))

    def test_changed_source_cannot_leave_a_successful_directory_response(self):
        from local.lab import source_guard
        with tempfile.TemporaryDirectory() as folder, patch.object(source_guard, '_loaded', {}):
            source = Path(folder) / 'worker.py'
            source.write_text('VERSION = 1', encoding='utf8')
            source_guard.register(source)
            context = packages.CatalogReadContext()
            source.write_text('VERSION = 2', encoding='utf8')
            with self.assertRaisesRegex(ValueError, '源码已改变'):
                context.verify()
            with self.assertRaisesRegex(ValueError, '源码已改变'):
                packages.binding(42, 'fixture')

    def test_catalog_checks_formal_sources_again_before_returning(self):
        closure = dict(catalog.judge_source_closure())
        changed = {**closure, 'fixture.py': 'changed'}
        with patch.object(catalog, 'judge_source_closure', side_effect=[closure, changed]):
            with self.assertRaisesRegex(ValueError, '正式判题来源已变化'):
                catalog.catalog()

    def test_bundle_snapshot_keeps_all_reference_gate_checks(self):
        from local.tests.test_testcase_workflow import accepted, proposals, response
        with tempfile.TemporaryDirectory() as folder:
            with (patch.object(flow, 'generate', return_value=response(proposals())),
                  patch.object(flow, 'judge_one', side_effect=accepted)):
                row = flow.build(20, {}, 12, ['python3', 'cpp'], 'fixture', data_dir=folder)
            base = catalog.base_cases(20) or []
            closure = dict(catalog.judge_source_closure())
            live = flow.read_bundle(20, data_dir=folder)
            snapshot = flow.read_bundle(20, data_dir=folder, _base_cases=base, _judge_closure=closure)
            self.assertIsNotNone(live)
            self.assertEqual(live, snapshot)
            damaged = deepcopy(row)
            damaged['gates'][0]['correct'] -= 1
            (Path(folder) / '20.json').write_text(json.dumps(damaged), encoding='utf8')
            self.assertIsNone(flow.read_bundle(20, data_dir=folder))
            self.assertIsNone(flow.read_bundle(20, data_dir=folder, _base_cases=base, _judge_closure=closure))


if __name__ == '__main__':
    unittest.main()
