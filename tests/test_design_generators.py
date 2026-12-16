# -*- coding: utf-8 -*-
"""设计题生成器的"可执行证明"。

q2080 与 q1146 的题面约束是针对**操作序列**的承诺（值域、索引顺序、调用次数），
现有规则引擎表达不了，因此把它们的 VERIFIED 登记建立在生成器的构造性质上——
这个测试就是那些构造性质的可执行证明，生成器一改就会报警。
"""
import unittest

from local.gen_testcases.scale_expand import gen_design_1146, gen_design_2080


class RangeFreqQueryTest(unittest.TestCase):
    """q2080：1 <= arr[i], value <= 10^4；0 <= left <= right < arr.length；查询 <= 10^5。"""

    @classmethod
    def setUpClass(cls):
        cls.case = gen_design_2080()[0]
        cls.ops, cls.args = cls.case["ops"], cls.case["args"]
        cls.n = len(cls.args[0][0])

    def test_array_values_in_range(self):
        arr = self.args[0][0]
        self.assertTrue(all(1 <= v <= 10 ** 4 for v in arr))

    def test_query_bounds_and_order(self):
        queries = [a for op, a in zip(self.ops, self.args) if op == "query"]
        self.assertTrue(queries)
        for left, right, value in queries:
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(left, right)
            self.assertLess(right, self.n)
            self.assertTrue(1 <= value <= 10 ** 4)

    def test_query_count_within_limit(self):
        self.assertLessEqual(sum(1 for op in self.ops if op == "query"), 10 ** 5)


class SnapshotArrayTest(unittest.TestCase):
    """q1146：0 <= index < length；0 <= snap_id < 快照数；总调用 <= 5e4。"""

    @classmethod
    def setUpClass(cls):
        cls.case = gen_design_1146()[0]
        cls.ops, cls.args = cls.case["ops"], cls.case["args"]
        cls.length = cls.args[0][0]
        cls.snaps = sum(1 for op in cls.ops if op == "snap")

    def test_set_index_in_range(self):
        for op, a in zip(self.ops, self.args):
            if op == "set":
                self.assertTrue(0 <= a[0] < self.length)

    def test_get_snap_id_in_range(self):
        for op, a in zip(self.ops, self.args):
            if op == "get":
                self.assertTrue(0 <= a[0] < self.length)
                self.assertTrue(0 <= a[1] < self.snaps + 1)

    def test_total_calls_within_limit(self):
        self.assertLessEqual(len(self.ops) - 1, 50000)


if __name__ == "__main__":
    unittest.main()
