"""Real Docker C++ output protocol checks; run explicitly, outside offline suites."""
import copy
import json
import unittest
from local.common import TESTCASES_DIR, load_reference, load_snippet
from local.harness import runner, identity
from local.harness.output_drivers import render_output_driver
from local.harness.output_protocol import OutputVerifier
from local.harness.render import extract_plain_entry
from local.harness.typespec import PlainSig, parse_python_snippet


class CppOutputTest(unittest.TestCase):
    language = 'cpp'
    @classmethod
    def setUpClass(cls):
        runner.DOCKER_IMAGE = identity.image_digest()

    def execute(self, qid, code, cases):
        sig = parse_python_snippet(load_snippet(qid, 'python3'))
        lang = self.language
        entry = extract_plain_entry(lang, load_snippet(qid, lang)) if isinstance(sig, PlainSig) else {}
        source = render_output_driver(lang, sig, entry, cases, code)
        changed = copy.deepcopy(cases)
        for case in changed:
            case['expected'] = 'SECRET_NOT_IN_DRIVER'
        self.assertEqual(source, render_output_driver(lang, sig, entry, changed, code))
        result = runner.run_submission(lang, source, len(cases), backend='docker', run_timeout_s=10)
        self.assertNotEqual(result.status, 'Compile Error', result.log)
        verifier = OutputVerifier(qid, cases)
        for line in result.stdout.splitlines():
            verifier.feed(line)
        # Legacy runner calls successful exit 0 RE; the new host verifier owns AC.
        failure = result.status if result.status in ('Time Limit Exceeded', 'Memory Limit Exceeded') else None
        return verifier.finish(result.exit_code, execution_failure=failure)

    def test_reference_return_shapes_and_all_design_classes(self):
        for qid in (2140, 1304, 2610, 1957, 1227, 1146, 1472, 2080, 2241):
            with self.subTest(qid=qid):
                cases = json.loads((TESTCASES_DIR / str(qid) / 'cases.json').read_text(encoding='utf-8'))[:2]
                verdict = self.execute(qid, load_reference(qid, self.language), cases)
                self.assertEqual(verdict.status, 'Accepted', verdict)

    def test_early_exit_and_wrong_return_rejected(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        for body, expected in [('exit(42);', 'Runtime Error'), ('exit(0);', 'Runtime Error'),
                               ('return 9;', 'Wrong Answer')]:
            with self.subTest(body=body):
                code = 'class Solution { public: long long mostPoints(vector<vector<int>>& q) {' + body + '} };'
                self.assertEqual(self.execute(2140, code, cases).status, expected)


class CsharpOutputTest(CppOutputTest):
    language = 'csharp'

    def test_early_exit_and_wrong_return_rejected(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        for body, expected in [('System.Environment.Exit(42); return 10;', 'Runtime Error'),
                               ('System.Environment.Exit(0); return 10;', 'Runtime Error'),
                               ('return 9;', 'Wrong Answer')]:
            with self.subTest(body=body):
                code = 'public class Solution { public long MostPoints(int[][] q) {' + body + '} }'
                self.assertEqual(self.execute(2140, code, cases).status, expected)


class GoOutputTest(CppOutputTest):
    language = 'golang'

    def test_early_exit_and_wrong_return_rejected(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        for body, expected in [('os.Exit(42); return 10', 'Runtime Error'),
                               ('os.Exit(0); return 10', 'Runtime Error'),
                               ('return 9', 'Wrong Answer')]:
            with self.subTest(body=body):
                imports = 'import "os"\n' if 'os.' in body else ''
                code = imports + 'func mostPoints(q [][]int) int64 { ' + body + ' }'
                self.assertEqual(self.execute(2140, code, cases).status, expected)

    def test_import_aliases(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        code = ('import ( f "fmt"; j "encoding/json" )\n'
                'func mostPoints(q [][]int) int64 { b,_ := j.Marshal(10); f.Println(string(b)); return 10 }')
        self.assertEqual(self.execute(2140, code, cases).status, 'Accepted')

    def test_nil_slice_serializes_as_empty_array(self):
        cases = [{'args': {'nums': []}, 'expected': []}]
        code = 'func sortArrayByParityII(nums []int) []int { return nil }'
        self.assertEqual(self.execute(922, code, cases).status, 'Accepted')


class JavaOutputTest(CppOutputTest):
    language = 'java'

    def test_character_inputs(self):
        for qid in (2138, 2278):
            cases = json.loads((TESTCASES_DIR / str(qid) / 'cases.json').read_text(encoding='utf-8'))[:2]
            self.assertEqual(self.execute(qid, load_reference(qid, self.language), cases).status, 'Accepted')

    def test_early_exit_and_wrong_return_rejected(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        for body, expected in [('System.exit(42); return 10;', 'Runtime Error'),
                               ('System.exit(0); return 10;', 'Runtime Error'),
                               ('return 9;', 'Wrong Answer')]:
            with self.subTest(body=body):
                code = 'class Solution { public long mostPoints(int[][] q) {' + body + '} }'
                self.assertEqual(self.execute(2140, code, cases).status, expected)

    def test_large_encoded_inputs(self):
        qid = 2179
        cases = json.loads((TESTCASES_DIR / str(qid) / 'cases.json').read_text(encoding='utf-8'))
        self.assertEqual(self.execute(qid, load_reference(qid, self.language), cases).status, 'Accepted')


class RustOutputTest(CppOutputTest):
    language = 'rust'

    def test_character_inputs(self):
        for qid in (2138, 2278):
            cases = json.loads((TESTCASES_DIR / str(qid) / 'cases.json').read_text(encoding='utf-8'))[:2]
            self.assertEqual(self.execute(qid, load_reference(qid, self.language), cases).status, 'Accepted')

    def test_early_exit_and_wrong_return_rejected(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        for body, expected in [('std::process::exit(42)', 'Runtime Error'),
                               ('std::process::exit(0)', 'Runtime Error'), ('9', 'Wrong Answer')]:
            with self.subTest(body=body):
                code = 'impl Solution { pub fn most_points(q: Vec<Vec<i32>>) -> i64 { ' + body + ' } }'
                self.assertEqual(self.execute(2140, code, cases).status, expected)

    def test_large_encoded_inputs(self):
        qid = 2179
        cases = json.loads((TESTCASES_DIR / str(qid) / 'cases.json').read_text(encoding='utf-8'))
        self.assertEqual(self.execute(qid, load_reference(qid, self.language), cases).status, 'Accepted')


class COutputTest(CppOutputTest):
    language = 'c'

    def test_early_exit_and_wrong_return_rejected(self):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}]
        for body, expected in [('exit(42);', 'Runtime Error'), ('exit(0);', 'Runtime Error'),
                               ('return 9;', 'Wrong Answer')]:
            with self.subTest(body=body):
                code = 'long long mostPoints(int** q, int n, int* cols) {' + body + '}'
                self.assertEqual(self.execute(2140, code, cases).status, expected)

    def test_string_array_and_boolean_returns(self):
        for qid in (2138, 1550):
            cases = json.loads((TESTCASES_DIR / str(qid) / 'cases.json').read_text(encoding='utf-8'))[:2]
            self.assertEqual(self.execute(qid, load_reference(qid, self.language), cases).status, 'Accepted')


if __name__ == '__main__':
    unittest.main()
