from copy import deepcopy
import unittest

from local.lab.probes import select, digest, inputs


class ProbeSelectionTests(unittest.TestCase):
    def cases(self):
        return [{'args': {'values': values}, 'expected': index} for index, values in enumerate(
            [[1, 1], [1000] * 50000, [2, 3, 4], [9, 8, 7], [4, 8, 2]])]

    def test_boundary_coverage_and_reserved_validation(self):
        probes, validation, meta = select(1014, self.cases(), 2)
        self.assertEqual({len(p['args']['values']) for p in probes}, {2, 50000})
        self.assertEqual(len(validation), 3)
        self.assertIn('boundary:values:max_len', {f for p in meta['selected'] for f in p['features']})
        self.assertFalse(meta['answers_used_for_selection'])
        self.assertTrue(all('expected' not in p for p in probes))
        self.assertFalse({digest(p) for p in probes} & {digest(inputs(p)) for p in validation})

    def test_input_order_and_answers_do_not_change_selection(self):
        cases = self.cases()
        a = select(1014, cases, 2)
        shuffled = list(reversed(deepcopy(cases)))
        for case in shuffled:
            case['expected'] = 'changed correctness label'
        b = select(1014, shuffled, 2)
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[2], b[2])

    def test_actual_k_adjusts_to_keep_validation(self):
        cases = [{'args': {'values': [i + 1, 2]}, 'expected': i} for i in range(10)]
        probes, validation, meta = select(1014, cases, 20)
        self.assertEqual((len(probes), len(validation)), (7, 3))
        self.assertTrue(meta['warnings'])

    def test_tiny_corpus_is_explicitly_weak(self):
        probes, validation, meta = select(1014, self.cases()[2:], 8)
        self.assertEqual((len(probes), len(validation)), (2, 1))
        self.assertIn('独立验证输入少于三个，正确性证据有限', meta['warnings'])

    def test_hash_strategy_reproduces_legacy_input_order(self):
        cases = self.cases()
        probes, validation, meta = select(1014, cases, 4, strategy='hash')
        self.assertEqual(probes, sorted([inputs(c) for c in cases], key=digest)[:4])
        self.assertEqual(len(validation), 1)
        self.assertEqual(meta['strategy'], 'hash')

    def test_illegal_duplicates_and_conflicting_labels(self):
        cases = self.cases()
        cases += [deepcopy(cases[0]), {'args': {'values': []}, 'expected': 0}]
        probes, validation, meta = select(1014, cases, 2)
        self.assertEqual(meta['duplicate_input_count'], 1)
        self.assertEqual(meta['rejected_input_count'], 1)
        self.assertEqual(len(probes) + len(validation), 5)
        cases[-2]['expected'] = 'conflicting answer'
        with self.assertRaisesRegex(ValueError, '冲突'):
            select(1014, cases, 2)


if __name__ == '__main__':
    unittest.main()
