"""Real judge_one integration for all eight output adapters."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from local import judge
from local.common import LANGS, KEY_TO_LABEL, load_reference
from local.harness import runner, identity
from local.harness.output_protocol import PROTOCOL


class JudgeOutputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner.DOCKER_IMAGE = identity.image_digest()

    def execute(self, lang, code, chunked=False):
        cases = [{'args': {'questions': [[10, 1]]}, 'expected': 10}] * 2
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / f'2140_{KEY_TO_LABEL[lang]}_1.txt'
            path.write_text(code, encoding='utf-8')
            with patch.object(judge, 'chunk_indices', return_value=[[0], [1]] if chunked else [[0, 1]]):
                return judge.judge_one(path, 'gen', 1000, 'docker', 5, cases_override=cases)

    def test_all_language_references(self):
        # 仓颉/ArkTS 的参考解尚未生成（由 Agent+Skill 流程后补），先跳过。
        missing = []
        for lang in LANGS:
            try:
                code = load_reference(2140, lang)
            except (FileNotFoundError, OSError):
                missing.append(lang)
                continue
            with self.subTest(lang=lang):
                result = self.execute(lang, code)
                self.assertEqual(result['state'], 'SUCCESS', result)
                self.assertEqual(result['ac_status'], 'Accepted', result)
                self.assertEqual(result['total_correct'], 2)
                self.assertEqual(result['_meta']['output_protocol'], PROTOCOL)
                if lang in ('c', 'cpp'):
                    self.assertEqual(result['_meta']['asan_status'], 'passed', result)
        if missing:
            self.skipTest(f"no reference solution yet for: {', '.join(missing)}")

    def test_full_corpus_compatibility_regressions(self):
        from local.gen_testcases.validate import load_corpus, _run_reference
        corpus = load_corpus()
        for qid, lang in ((1969, 'javascript'), (2288, 'golang'), (2327, 'javascript')):
            with self.subTest(qid=qid, lang=lang):
                result = _run_reference(qid, lang, corpus[qid], 'docker')
                self.assertEqual(result.status, 'Accepted', result)

    def test_javascript_exact_bigint_and_deque_operations(self):
        from local.harness.output_drivers import render_output_driver
        from local.harness.output_protocol import OutputVerifier
        from local.harness.typespec import parse_python_snippet
        from local.common import load_snippet
        sig = parse_python_snippet(load_snippet(2140, 'python3'))
        expected = 9007199254740993
        cases = [{'args': {'questions': [[1, 1]]}, 'expected': expected}]
        code = '''var mostPoints = function(q) {
            const d = new Deque([1, 2]); d.pushFront(0); d.pushBack(3);
            if (d.popFront() !== 0 || d.popBack() !== 3 || d.front() !== 1 || d.back() !== 2 || d.at(1) !== 2 || d.size() !== 2) return 0;
            d.clear(); if (!d.isEmpty() || d.popFront() !== undefined || d.popBack() !== undefined) return 0;
            return 9007199254740993n;
        };'''
        driver = render_output_driver('javascript', sig, {'method_name': 'mostPoints'}, cases, code)
        result = runner.run_submission('javascript', driver, limit=1, backend='docker',
                                       output_verifier=OutputVerifier(2140, cases, signature=sig))
        self.assertEqual(result.status, 'Accepted', result)

    def test_exit42_submissions_all_languages(self):
        sources = {
            'python3': 'class Solution:\n def mostPoints(self, q): raise SystemExit(42)',
            'javascript': 'var mostPoints = function(q) { process.exit(42); };',
            'cpp': 'class Solution { public: long long mostPoints(vector<vector<int>>& q) { exit(42); } };',
            'c': 'long long mostPoints(int** q, int n, int* cols) { exit(42); }',
            'java': 'class Solution { public long mostPoints(int[][] q) { System.exit(42); return 0; } }',
            'csharp': 'class Solution { public long MostPoints(int[][] q) { System.Environment.Exit(42); return 0; } }',
            'golang': 'import "os"\nfunc mostPoints(q [][]int) int64 { os.Exit(42); return 0 }',
            'rust': 'impl Solution { pub fn most_points(q: Vec<Vec<i32>>) -> i64 { std::process::exit(42) } }',
        }
        for lang, code in sources.items():
            with self.subTest(lang=lang):
                result = self.execute(lang, code)
                self.assertEqual(result['ac_status'], 'Runtime Error', result)
                self.assertEqual(result['total_correct'], 0)

    def test_chunked_reference_and_asan(self):
        for lang in ('python3', 'cpp'):
            with self.subTest(lang=lang):
                result = self.execute(lang, load_reference(2140, lang), chunked=True)
                self.assertEqual(result['state'], 'SUCCESS', result)
                self.assertEqual(result['ac_status'], 'Accepted', result)
                self.assertEqual(result['total_correct'], 2)
                self.assertEqual(result['_meta']['chunks'], 2)
                if lang == 'cpp':
                    self.assertEqual(result['_meta']['asan_status'], 'passed')


if __name__ == '__main__':
    unittest.main()
