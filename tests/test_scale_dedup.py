# -*- coding: utf-8 -*-
"""发布前去重的单元测试（2026-10-28 新增）。

背景：q1014 的生成器造出的 [1000]*50000 与语料里已有的那条完全相同，
发布时被原样追加，产生 4 条重复用例。重复只会白跑，并让通过率权重失真。
"""
import unittest

from local.gen_testcases.scale_expand import dedup_against


class DedupTest(unittest.TestCase):
    def test_drops_case_identical_to_existing(self):
        old = [{"args": {"a": 1}}]
        new = [{"args": {"a": 1}}]
        self.assertEqual(dedup_against(old, new), [])

    def test_drops_duplicates_within_new(self):
        new = [{"args": {"a": 2}}, {"args": {"a": 2}}]
        self.assertEqual(dedup_against([], new), [{"args": {"a": 2}}])

    def test_keeps_distinct_cases(self):
        old = [{"args": {"a": 1}}]
        new = [{"args": {"a": 1}}, {"args": {"a": 2}}]
        self.assertEqual(dedup_against(old, new), [{"args": {"a": 2}}])

    def test_key_order_does_not_matter(self):
        old = [{"args": {"a": 1, "b": 2}}]
        new = [{"args": {"b": 2, "a": 1}}]
        self.assertEqual(dedup_against(old, new), [])


if __name__ == "__main__":
    unittest.main()
