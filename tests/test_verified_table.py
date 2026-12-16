# -*- coding: utf-8 -*-
"""VERIFIED 表的结构性守护测试。

历史上踩过的坑（2026-10-28）：q1963 的 "n is even." 被登记成参数 n 上的规则，
而该题签名只有字符串 s —— 规则永远不执行，却显示"已核验"。这类**静默失效**
无法通过"跑一遍现有语料"发现（语料本来就合法），只能靠结构性检查。
"""
import unittest

from local.gen_testcases.constraints import VERIFIED, _params
from local.harness.typespec import Float, Int, ListT, Str

LIST_RULES = {
    "min_len", "max_len", "min_v", "max_v", "uniq_elem", "uniq_row_elems",
    "uniq_rows", "uniq_global", "row_op", "row_len", "ordered_rows",
    "len_even", "rows_triangular", "rows_equal_len", "row_le_span",
    "max_v_from_len", "max_from_len", "len_from", "len_eq",
    "_perm", "_sorted", "_charset",
}
STR_RULES = {"min_len", "max_len", "_charset", "len_even", "len_eq", "len_from"}
INT_RULES = {"min_v", "max_v", "even", "digits", "lt", "le", "max_from_len",
             "max_half_of", "min_half_of", "max_v_from_len", "member_of"}


def kind(typ) -> str:
    if isinstance(typ, ListT):
        return "list2d" if isinstance(typ.inner, ListT) else "list"
    if isinstance(typ, Str):
        return "str"
    if isinstance(typ, (Int, Float)):
        return "int"
    return "other"


ALLOWED = {"list": LIST_RULES, "list2d": LIST_RULES, "str": STR_RULES, "int": INT_RULES}


class VerifiedTableTest(unittest.TestCase):
    def test_rule_parameters_exist(self):
        """每条规则的参数名必须真实存在于该题签名里。"""
        problems = []
        for qid, rules in sorted(VERIFIED.items()):
            names = {p.name for p in _params(qid)}
            for key in rules:
                if key.startswith("_"):
                    continue
                if key not in names:
                    problems.append(f"q{qid}: 规则挂在 {key!r}，实际参数 {sorted(names)}")
        self.assertEqual(problems, [], "规则挂在不存在的参数上（静默失效）：" + "; ".join(problems))

    def test_rule_keys_match_parameter_type(self):
        """规则键必须对该参数类型有效，否则同样静默失效。"""
        problems = []
        for qid, rules in sorted(VERIFIED.items()):
            kinds = {p.name: kind(p.typ) for p in _params(qid)}
            for key, spec in rules.items():
                if key.startswith("_") or not isinstance(spec, dict):
                    continue
                k = kinds.get(key)
                if k is None or k == "other":
                    continue
                allowed = ALLOWED[k]
                for rk in spec:
                    if rk in ("min_v", "max_v") and k in ("list", "list2d", "int"):
                        continue
                    if rk not in allowed:
                        problems.append(f"q{qid}: 参数 {key} 是 {k}，规则 {rk!r} 无效")
        self.assertEqual(problems, [], "规则与参数类型不匹配：" + "; ".join(problems))


if __name__ == "__main__":
    unittest.main()
