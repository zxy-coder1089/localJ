"""Trusted host verifier tests, including actual child-process early exits."""
import copy
import json
import subprocess
import sys
import unittest

from local.common import load_reference, load_snippet
from local.harness.output_drivers import render_output_driver
from local.harness.output_protocol import OutputVerifier, PREFIX
from local.harness.render import extract_plain_entry
from local.harness.typespec import parse_python_snippet, UnsupportedProblemError


def record(case, value, op=0):
    return PREFIX + json.dumps({'case': case, 'op': op, 'value': value})


class OutputProtocolTest(unittest.TestCase):
    def setUp(self):
        self.cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]

    def test_complete_correct_outputs_are_required(self):
        v = OutputVerifier(2140, self.cases)
        self.assertEqual(v.finish(0).status, 'Runtime Error')
        v.feed(record(0, 10))
        self.assertEqual(v.finish(0).status, 'Accepted')
        self.assertEqual(v.finish(0).total_correct, 1)

    def test_exit42_with_old_ok_marker_cannot_forge_acceptance(self):
        v = OutputVerifier(2140, self.cases)
        v.feed('OK')
        self.assertEqual(v.finish(42).status, 'Runtime Error')
        self.assertEqual(v.finish(42).total_correct, 0)

    def test_duplicate_out_of_order_and_extra_records_fail(self):
        for records in ([record(1,10)], [record(0,10),record(0,10)], [record(0,10),record(1,10)]):
            with self.subTest(records=records):
                v = OutputVerifier(2140, self.cases)
                for line in records:
                    v.feed(line)
                self.assertEqual(v.finish(0).status, 'Runtime Error')

    def test_malformed_envelopes_and_nonfinite_values_fail(self):
        for payload in ['{"case":0,"case":0,"op":0,"value":10}',
                        '{"case":true,"op":0,"value":10}',
                        '{"case":0,"op":0,"value":NaN}',
                        '{"case":0,"op":0}', '[]', 'not JSON']:
            with self.subTest(payload=payload):
                v = OutputVerifier(2140, self.cases)
                v.feed(PREFIX + payload)
                self.assertEqual(v.finish(0).status, 'Runtime Error')

    def test_first_wrong_answer_precedes_later_timeout(self):
        v = OutputVerifier(2140, self.cases * 2)
        v.feed(record(0, 9))
        verdict = v.finish(124, execution_failure='Time Limit Exceeded')
        self.assertEqual(verdict.status, 'Wrong Answer')
        self.assertEqual(verdict.failed_case, 0)

    def test_timeout_after_correct_prefix_cannot_be_accepted(self):
        v = OutputVerifier(2140, self.cases * 2)
        v.feed(record(0, 10))
        self.assertEqual(v.finish(124, execution_failure='Time Limit Exceeded').status, 'Time Limit Exceeded')

    def test_design_requires_every_operation_and_counts_complete_cases(self):
        cases = [{'ops':['SnapshotArray','snap'], 'args':[[3],[]], 'expected':[None,0]}]
        v = OutputVerifier(1146, cases)
        v.feed(record(0, None, 0))
        self.assertEqual(v.finish(0).total_correct, 0)
        self.assertEqual(v.finish(0).status, 'Runtime Error')
        v.feed(record(0, 0, 1))
        self.assertEqual(v.finish(0).status, 'Accepted')
        self.assertEqual(v.finish(0).total_correct, 1)

    def test_multisolution_checker_is_host_side(self):
        cases = [{'args':{'n':3}, 'expected':[-1,0,1]}]
        for got, expected in [([-3,1,2],'Accepted'), ([0,0,0],'Wrong Answer'), ([{},1,2],'Wrong Answer')]:
            with self.subTest(got=got):
                v = OutputVerifier(1304, cases)
                v.feed(record(0, got))
                self.assertEqual(v.finish(0).status, expected)

    def test_host_corpus_cannot_be_changed_through_callers_reference(self):
        cases = copy.deepcopy(self.cases)
        v = OutputVerifier(2140, cases)
        cases[0]['expected'] = 999
        v.feed(record(0, 10))
        self.assertEqual(v.finish(0).status, 'Accepted')

    def test_return_types_and_multisolution_integer_contract(self):
        for qid, args, expected, got in [
            (2140, {}, 1, True),
            (1304, {'n': 2}, [-1, 1], [-0.5, 0.5]),
            (1317, {'n': 2}, [1, 1], [True, True]),
            (1304, {'n': 2}, [-1, 1], ['-1', '1']),
        ]:
            with self.subTest(qid=qid, got=got):
                v = OutputVerifier(qid, [{'args': args, 'expected': expected}])
                v.feed(record(0, got))
                self.assertEqual(v.finish(0).status, 'Wrong Answer')

    def test_decimal_wire_integers_are_exact(self):
        for raw, status in [('9007199254740993.0', 'Accepted'),
                            ('9007199254740992.0', 'Wrong Answer')]:
            v = OutputVerifier(2140, [{'args': {}, 'expected': 9007199254740993}])
            v.feed(PREFIX + '{"case":0,"op":0,"value":' + raw + '}')
            self.assertEqual(v.finish(0).status, status)

    def test_design_operation_return_type_checked(self):
        cases = [{'ops':['SnapshotArray','snap'], 'args':[[3],[]], 'expected':[None,0]}]
        v = OutputVerifier(1146, cases)
        v.feed(record(0, None, 0))
        v.feed(record(0, False, 1))
        self.assertEqual(v.finish(0).status, 'Wrong Answer')

    def test_unsupported_adapter_fails_explicitly(self):
        sig = parse_python_snippet(load_snippet(2140,'python3'))
        with self.assertRaises(UnsupportedProblemError):
            render_output_driver('unsupported', sig, {}, self.cases, '')

    def test_go_single_line_import_block_preserves_submission(self):
        from local.harness.render import clean_go_user_code, harvest_go_imports
        code = 'import ( f "fmt"; j "encoding/json" )\nfunc answer() int { return 1 }'
        self.assertIn('func answer()', clean_go_user_code(code))
        self.assertEqual(harvest_go_imports(code), ['f "fmt"', 'j "encoding/json"'])


class OutputDriverProcessTest(unittest.TestCase):
    def run_driver(self, lang, qid, code, cases):
        sig = parse_python_snippet(load_snippet(qid, 'python3'))
        entry = extract_plain_entry(lang, load_snippet(qid, lang)) if 'ops' not in cases[0] else {}
        source = render_output_driver(lang, sig, entry, cases, code)
        altered = copy.deepcopy(cases)
        for c in altered:
            c['expected'] = 'SECRET_EXPECTED_MUST_NOT_ENTER_SANDBOX'
        self.assertEqual(source, render_output_driver(lang, sig, entry, altered, code))
        command = [sys.executable, '-X', 'utf8', '-c', source] if lang == 'python3' else ['node', '-e', source]
        process = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=10)
        verifier = OutputVerifier(qid, cases)
        for line in process.stdout.splitlines():
            verifier.feed(line)
        return verifier.finish(process.returncode), process.stderr

    def test_python_and_js_plain_reference_outputs(self):
        cases = [{'args':{'questions':[[10,1]]}, 'expected':10}]
        for lang in ('python3','javascript'):
            with self.subTest(lang=lang):
                result, error = self.run_driver(lang, 2140, load_reference(2140,lang), cases)
                self.assertEqual(result.status, 'Accepted', error)

    def test_actual_python_and_js_forged_exit42_rejected(self):
        cases = [{'args':{'questions':[[10,1]]}, 'expected':10}]
        submissions = {'python3':'class Solution:\n    def mostPoints(self, questions):\n        print("OK"); raise SystemExit(42)',
                       'javascript':'var mostPoints = function(questions) { console.log("OK"); process.exit(42); };'}
        for lang, code in submissions.items():
            with self.subTest(lang=lang):
                result, _ = self.run_driver(lang, 2140, code, cases)
                self.assertEqual(result.status, 'Runtime Error')

    def test_python_and_js_design_preserve_object_state(self):
        cases = [{'ops':['SnapshotArray','set','snap','set','get'],
                  'args':[[3],[0,5],[],[0,6],[0,0]], 'expected':[None,None,0,None,5]}]
        for lang in ('python3','javascript'):
            with self.subTest(lang=lang):
                result, error = self.run_driver(lang,1146,load_reference(1146,lang),cases)
                self.assertEqual(result.status,'Accepted',error)


if __name__ == '__main__':
    unittest.main()
