# -*- coding: utf-8 -*-
import unittest
from local.harness.answer_rules import valid
from local.harness.output_c import _c_leetcode_types
from local.harness.output_cpp import SERIALIZER
from local.harness.render import _GO_USER_PKG_MARKERS

class Round2TestFixes(unittest.TestCase):
    def test_c_listnode_only_when_used_and_undefined(self):
        self.assertIn('struct ListNode', _c_leetcode_types('struct ListNode *f(...)'))
        self.assertEqual(_c_leetcode_types('int f(int n) { return n; }'), '')
        self.assertEqual(_c_leetcode_types('struct ListNode { int val; struct ListNode *next; };\n...'), '')

    def test_cpp_char_return_is_json_string(self):
        self.assertIn('std::is_same_v<T, char>', SERIALIZER)
        self.assertIn('string_value(std::string(1, v))', SERIALIZER)

    def test_q241_any_order(self):
        args = {'expression': '2-1-1'}
        self.assertTrue(valid(241, [0, 2], args, [2, 0]))
        self.assertFalse(valid(241, [0, 3], args, [2, 0]))

    def test_go_math_big_marker(self):
        self.assertIn(('"math/big"', 'big.'), _GO_USER_PKG_MARKERS)

if __name__ == '__main__':
    unittest.main()