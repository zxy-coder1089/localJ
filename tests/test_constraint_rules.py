# -*- coding: utf-8 -*-
"""新增约束规则的回归测试。

这些规则是 2026-10-28 批量扩面时加的，为的是把"解析不出的题面约束"真正核验掉，
让对应题能以 verified 发布。此前只有"跑现有语料不报错"的临时验证，没有固定测试。

注意：必须用**真实题号**。check(qid, ...) 会从该题签名里取参数列表，
qid=0 时参数列表为空，参数级规则一条都不会执行（第一版测试就是这么全挂的）。
规则本身通过 rules= 覆盖传入，因此这些用例不依赖 VERIFIED 表的内容。
"""
import unittest

from local.gen_testcases.constraints import check


def violations(qid: int, rules: dict, args: dict) -> list[str]:
    return check(qid, {"args": args}, rules=rules)


class LenEvenTest(unittest.TestCase):
    """q1338：arr.length is even。"""

    RULES = {"arr": {"len_even": True}}

    def test_odd_length_rejected(self):
        self.assertTrue(violations(1338, self.RULES, {"arr": [1, 2, 3]}))

    def test_even_length_ok(self):
        self.assertEqual(violations(1338, self.RULES, {"arr": [1, 2]}), [])


class EvenScalarTest(unittest.TestCase):
    """q1963：题面 "n is even." 而签名只有一个字符串 s，n 指 len(s)。"""

    RULES = {"s": {"len_even": True}}

    def test_odd_length_rejected(self):
        self.assertTrue(violations(1963, self.RULES, {"s": "abc"}))

    def test_even_length_ok(self):
        self.assertEqual(violations(1963, self.RULES, {"s": "abcd"}), [])


class DigitsTest(unittest.TestCase):
    """q1323：num consists of only 6 and 9 digits。"""

    RULES = {"num": {"digits": "69"}}

    def test_foreign_digit_rejected(self):
        self.assertTrue(violations(1323, self.RULES, {"num": 6910}))

    def test_allowed_digits_ok(self):
        self.assertEqual(violations(1323, self.RULES, {"num": 6996}), [])


class OrderingTest(unittest.TestCase):
    """q2327：1 <= delay < forget <= n。"""

    RULES = {"delay": {"lt": "forget"}, "forget": {"le": "n"}}

    def test_lt_violation(self):
        self.assertTrue(violations(2327, self.RULES, {"delay": 5, "forget": 3, "n": 9}))

    def test_le_violation(self):
        self.assertTrue(violations(2327, self.RULES, {"delay": 1, "forget": 5, "n": 4}))

    def test_equal_allowed_for_le(self):
        self.assertEqual(violations(2327, self.RULES, {"delay": 1, "forget": 4, "n": 4}), [])


class TriangularTest(unittest.TestCase):
    """q120：triangle[i].length == triangle[i-1].length + 1。"""

    RULES = {"triangle": {"rows_triangular": True}}

    def test_ragged_rows_ok(self):
        self.assertEqual(violations(120, self.RULES, {"triangle": [[1], [2, 3]]}), [])

    def test_bad_shape_rejected(self):
        self.assertTrue(violations(120, self.RULES, {"triangle": [[1, 2], [3]]}))


class RowsEqualLenTest(unittest.TestCase):
    """q1366：votes[i].length == votes[j].length。"""

    RULES = {"votes": {"rows_equal_len": True}}

    def test_unequal_rows_rejected(self):
        # 行内元素个数不同（2 个 vs 1 个），不是字符串长度不同
        self.assertTrue(violations(1366, self.RULES, {"votes": [["ab", "cd"], ["ef"]]}))

    def test_equal_rows_ok(self):
        self.assertEqual(violations(1366, self.RULES, {"votes": [["ab", "cd"], ["ef", "gh"]]}), [])


class RowSpanTest(unittest.TestCase):
    """q2589：durationi <= endi - starti + 1。"""

    RULES = {"tasks": {"row_le_span": [0, 1, 2]}}

    def test_duration_exceeds_span(self):
        self.assertTrue(violations(2589, self.RULES, {"tasks": [[1, 2, 3]]}))

    def test_duration_within_span(self):
        self.assertEqual(violations(2589, self.RULES, {"tasks": [[1, 5, 3]]}), [])


class MaxValueFromLenTest(unittest.TestCase):
    """q1920：0 <= nums[i] < nums.length。"""

    RULES = {"nums": {"max_v_from_len": "nums"}}

    def test_value_not_less_than_length(self):
        self.assertTrue(violations(1920, self.RULES, {"nums": [0, 1, 5]}))

    def test_values_below_length_ok(self):
        self.assertEqual(violations(1920, self.RULES, {"nums": [0, 1, 2]}), [])


if __name__ == "__main__":
    unittest.main()
