import unittest

from local.lab.metamorphic import proposals, evaluate
from local.gen_testcases.constraints import check


def value(result):
    return {'kind': 'value', 'value': result, 'status': 'Collected'}


class MetamorphicTests(unittest.TestCase):
    def test_sightseeing_relations_are_legal_and_correct_on_independent_small_oracle(self):
        source = {'args': {'values': [8, 1, 5, 2, 6]}}
        def brute(values):
            return max(values[i] + values[j] + i - j for i in range(len(values)) for j in range(i + 1, len(values)))
        relations = proposals(1014, [source])
        self.assertEqual({r['name'] for r in relations}, {'reverse_values', 'shift_values'})
        for relation in relations:
            self.assertFalse(check(1014, relation['input']))
            self.assertTrue(evaluate(relation, value(brute(source['args']['values'])), value(brute(relation['input']['args']['values'])))['passed'])
        shifted = next(r for r in relations if r['name'] == 'shift_values')
        self.assertEqual(evaluate(shifted, value(11), value(11))['state'], 'violated')

    def test_shift_does_not_cross_constraints_or_repeat_identical_inputs(self):
        source = {'args': {'values': [1, 1000, 1]}}
        self.assertEqual(proposals(1014, [source]), [])
        for relation in proposals(1014, [{'args': {'values': [1000, 1000]}}]):
            self.assertTrue(all(1 <= x <= 1000 for x in relation['input']['args']['values']))

    def test_string_relations_against_explicit_outputs(self):
        source = {'args': {'s': 'aaabaaaa'}}
        base = 'aabaa'
        relations = proposals(1957, [source])
        for relation in relations:
            output = 'aabaa' if relation['name'] == 'reverse_string' else 'bbcbb'
            self.assertTrue(evaluate(relation, value(base), value(output))['passed'])
        self.assertEqual(proposals(40, [{'args': {'candidates': [1], 'target': 1}}]), [])

    def test_distinct_relations_are_preferred_across_probe_inputs(self):
        relations = proposals(1014, [{'args': {'values': [1, 1000, 2]}}, {'args': {'values': [8, 1, 5, 2, 6]}}])
        self.assertEqual({r['name'] for r in relations}, {'reverse_values', 'shift_values'})

    def test_runtime_failure_or_wrong_type_is_not_claimed_as_correctness(self):
        relation = proposals(1014, [{'args': {'values': [3, 2]}}])[0]
        result = evaluate(relation, value(4), {'kind': 'timeout', 'status': 'Time Limit Exceeded'})
        self.assertIsNone(result['passed'])
        self.assertEqual(result['state'], 'execution_failure')
        self.assertIsNone(evaluate(relation, value('wrong type'), value(3))['passed'])


if __name__ == '__main__':
    unittest.main()
