import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from local.audit import wide_cases as wide
from local.audit.coverage_audit import classify


class WideEvidenceTest(unittest.TestCase):
    def test_unversioned_cache_rebuilt_and_inconclusive_not_returned(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '2140.json').write_text(json.dumps({'cases': ['stale']}))
            with patch.object(wide, 'WIDE_CACHE', root), patch.object(wide, 'cache_identity', return_value='new'), patch.object(wide, 'build_wide_cases', return_value={'cases': [], 'status': 'inconclusive'}) as build:
                with self.assertRaises(wide.WideInconclusive):
                    wide.get_wide_cases(2140)
                build.assert_called_once()

    def test_disagreeing_or_unavailable_references_are_not_ignored(self):
        cases = [{'args': {}, 'expected': 10}]
        for status in ('Wrong Answer', 'Compile Error', 'Runtime Error'):
            with self.subTest(status=status), patch.object(wide, 'all_candidates', return_value=(cases, 0)), patch.object(wide, 'drop_unrepresentable', return_value=(cases, [])), patch.object(wide, 'python_outputs', return_value=[10]), patch.object(wide, '_run_lang', return_value=[status]):
                result = wide.build_wide_cases(2140)
                self.assertEqual(result['status'], 'inconclusive')
                self.assertEqual(result['diagnostics']['cpp'], [status])

    def test_audit_errors_are_not_claimed_as_closed_gaps(self):
        for status in ('error:WideInconclusive', 'error:InfrastructureError', 'INCOMPLETE'):
            self.assertEqual(classify('Wrong Answer', 'Accepted', status), 'inconclusive')

