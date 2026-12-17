# -*- coding: utf-8 -*-
"""Regression tests for the 2026-12-17 full-reference-run P0 fixes."""
import unittest

from local.gen_testcases.constraints import check
from local.harness.answer_rules import valid
from local.harness.output_go import render_go_output
from local.harness.typespec import Int, ListT, Param, PlainSig


class FullRefP0Tests(unittest.TestCase):
    def test_candy_swap_accepts_any_valid_pair(self):
        args = {'aliceSizes': [1, 2], 'bobSizes': [2, 3]}
        self.assertTrue(valid(888, [1, 2], args, [1, 2]))
        self.assertTrue(valid(888, [2, 3], args, [1, 2]))
        self.assertFalse(valid(888, [1, 3], args, [1, 2]))
        self.assertFalse(valid(888, [1, 4], args, [1, 2]))
        self.assertFalse(valid(888, [1], args, [1, 2]))
        args2 = {'aliceSizes': [1, 2, 5], 'bobSizes': [2, 4]}
        self.assertTrue(valid(888, [5, 4], args2, [5, 4]))
        self.assertFalse(valid(888, [1, 2], args2, [5, 4]))

    def test_go_driver_imports_math_bits_for_code_using_bits(self):
        sig = PlainSig(None, 'f', (Param('nums', ListT(Int())),), Int())
        entry = {'method_name': 'f', 'param_types': ['[]int'], 'ret_type': 'int'}
        code = 'func f(nums []int) int { return bits.OnesCount(1) }'
        driver = render_go_output(sig, entry, [{'args': {'nums': [1]}}], code)
        self.assertIn('"math/bits"', driver)

    def test_go_large_integer_matrix_uses_compact_reader(self):
        sig = PlainSig(None, 'f', (Param('n', Int()), Param('rows', ListT(ListT(Int())))), Int())
        entry = {'method_name': 'f', 'param_types': ['int', '[][]int'], 'ret_type': 'int'}
        big = [[i, (i * 7) % 100] for i in range(2048)]
        args = {'n': 2048, 'rows': big}
        code = 'func f(n int, rows [][]int) int { return n }'
        driver = render_go_output(sig, entry, [{'args': args}], code)
        self.assertIn('_mciRows', driver)
        self.assertIn('"strings"', driver)
        self.assertIn('"strconv"', driver)
        self.assertLess(len(driver), 200000)
        small = {'n': 3, 'rows': [[1, 2], [3, 4]]}
        driver2 = render_go_output(sig, entry, [{'args': small}], code)
        self.assertNotIn('_mciRows', driver2)

    def test_q373_equal_sum_order_and_selection_are_both_valid(self):
        args = {'nums1': [-3, -3, -2, -1, 0, 1, 2], 'nums2': [-1, 0, 0, 3], 'k': 8}
        expected = [[-3, -1], [-3, -1], [-3, 0], [-3, 0], [-3, 0], [-3, 0], [-2, -1], [-2, 0]]
        go_output = [[-3, -1], [-3, -1], [-3, 0], [-3, 0], [-3, 0], [-3, 0], [-2, -1], [-1, -1]]
        self.assertTrue(valid(373, expected, args, expected))
        self.assertTrue(valid(373, go_output, args, expected))
        bad = go_output[:-1] + [[-1, 0]]           # sum -1 is not among k smallest
        self.assertFalse(valid(373, bad, args, expected))
        self.assertFalse(valid(373, go_output[:-1], args, expected))
        args6 = {'nums1': [-1000000000, -999999999, 0, 1000000000], 'nums2': [-1000000000, 1000000000], 'k': 6}
        exp6 = [[-1000000000, -1000000000], [-999999999, -1000000000], [0, -1000000000], [-1000000000, 1000000000], [1000000000, -1000000000], [-999999999, 1000000000]]
        alt6 = [[-1000000000, -1000000000], [-999999999, -1000000000], [0, -1000000000], [1000000000, -1000000000], [-1000000000, 1000000000], [-999999999, 1000000000]]
        self.assertTrue(valid(373, alt6, args6, exp6))

    def test_q2032_q2215_any_order(self):
        import itertools
        args = {'nums1': [1, 2], 'nums2': [2, 3], 'nums3': [3, 4]}
        expected = [2, 3]
        for order in ([2, 3], [3, 2]):
            self.assertTrue(valid(2032, order, args, expected))
        self.assertFalse(valid(2032, [2, 3, 2], args, expected))
        self.assertFalse(valid(2032, [2], args, expected))
        a = {'nums1': [1, 2, 3], 'nums2': [2, 4, 6]}
        e = [[1, 3], [4, 6]]
        self.assertTrue(valid(2215, [[3, 1], [6, 4]], a, e))
        self.assertFalse(valid(2215, [[1], [4, 6]], a, e))
        self.assertFalse(valid(2215, [[1, 3], [4, 4, 6]], a, e))
        self.assertFalse(valid(2215, [[1, 3]], a, e))

    def test_q3011_constraint_uses_two_to_the_eight(self):
        self.assertEqual(check(3011, {'args': {'nums': [256]}, 'expected': True}), [])
        self.assertEqual(check(3011, {'args': {'nums': [1, 2, 4]}, 'expected': True}), [])
        self.assertTrue(check(3011, {'args': {'nums': [257]}, 'expected': True}))
        self.assertEqual(check(3011, {'args': {'nums': [29, 249]}, 'expected': True}), [])


if __name__ == '__main__':
    unittest.main()