# -*- coding: utf-8 -*-
r"""约束检查器的独立测试。

为什么独立
----------
用例**不来自生成器**——全部手写。生成器与检查器若共享同一个错误
（比如都把 `5 * 104` 读成 5），用生成器产出的用例去测检查器是测不出来的。
本文件里的每一个"合法/非法"标注都对照题面原文人工确认过。

覆盖的三类
----------
  1. 评审指出的 4 个实际反例（曾真实存在于语料里）
  2. 反向问题：表达式截断导致的**误拒**（`5 * 104` 应读作 50000）
  3. 未解析约束必须被显式报告，而不是默认通过

用法
----
    python -m local.tests.test_constraints
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.gen_testcases.constraints import check, parse, unparsed  # noqa: E402

# (题号, 用例, 期望: True=合法 / False=非法, 说明)
# 期望值全部对照题面 Constraints 原文人工核验。
CASES: list[tuple[int, dict, bool, str]] = [
    # ---- 评审指出的 4 个实际反例（都曾在语料里）----
    (2616, {"args": {"nums": [0], "p": 10}}, False,
     "题面 `0 <= p <= (nums.length)/2`，n=1 时 p 只能是 0"),
    (2616, {"args": {"nums": [1, 2, 3, 4], "p": 2}}, True,
     "n=4，p<=2，取到上界"),
    (2616, {"args": {"nums": [1, 2, 3, 4], "p": 3}}, False,
     "n=4，p<=2，3 越界"),
    (1922, {"args": {"n": 9007199254740991}}, False,
     "题面 `1 <= n <= 10^15`，9007199254740991 约为 9.0e15"),
    (1922, {"args": {"n": 10 ** 15}}, True, "正好等于上界"),
    (2140, {"args": {"questions": [[10, 0]]}}, False,
     "题面 `1 <= pointsi, brainpoweri <= 105`，brainpower=0 非法"),
    (2140, {"args": {"questions": [[10, 1]]}}, True, "brainpower=1 是下界"),
    (2140, {"args": {"questions": [[0, 2]]}}, False, "points=0 非法"),

    # ---- B-011：这两条专治「真实发生过的那次回归」----
    # 曾经 `VERIFIED[2140]` 把 brainpower 上界**凭空写成 4**（题面是两个 10^5），
    # 于是 scan_corpus --apply 把 q2140 语料从 30 条删到 6 条、删掉了合法用例。
    # 当时的 22 个手写样例**全部通过** —— 因为没有一个样例的 brainpower > 4。
    # 审查代理 B 用猴子补丁证明了这个测试缺口，这两条把它堵上。
    (2140, {"args": {"questions": [[5, 100000]]}}, True,
     "**回归守卫**：brainpower=100000 等于题面上界。旧表把上界误写成 4 会判非法"),
    (2140, {"args": {"questions": [[100001, 1]]}}, False,
     "points=100001 超过上界 10^5"),
    (2140, {"args": {"questions": [[5, 10], [10, 5], [15, 1]]}}, True,
     "**回归守卫**：这就是被旧表误删的那条合法用例之一"),
    (1014, {"args": {"values": [50000, 1]}}, False,
     "题面 `1 <= values[i] <= 1000`"),
    (1014, {"args": {"values": [1000, 1]}}, True, "正好等于上界"),

    # ---- 反向问题：表达式截断导致的误拒 ----
    # 题面 `2 <= values.length <= 5 * 104`（即 50000），长度 100 必须**合法**。
    # 旧解析把上界读成 5，会误拒。
    (1014, {"args": {"values": [1] * 100}}, True,
     "长度 100 在 [2, 50000] 内；旧解析误读上界为 5 会误拒"),
    (1014, {"args": {"values": [1]}}, False, "长度 1 < 2"),
    (2398, {"args": {"chargeTimes": [1] * 100, "runningCosts": [1] * 100,
                     "budget": 10}}, True,
     "题面 `1 <= n <= 5 * 104`；旧解析误读上界为 5 会误拒"),

    # ---- 跨参数关系 ----
    (2179, {"args": {"nums1": [0, 1, 2], "nums2": [2, 1, 0]}}, True,
     "`n == nums1.length == nums2.length`"),
    (2179, {"args": {"nums1": [0, 1, 2], "nums2": [2, 1]}}, False,
     "两个数组长度不等"),

    # ---- 行长度 ----
    (2070, {"args": {"items": [[1, 2]], "queries": [1]}}, True,
     "`items[i].length == 2`"),
    (2070, {"args": {"items": [[1, 2, 3]], "queries": [1]}}, False,
     "行长度 3 != 2"),

    # ---- 上界引用另一参数的长度 ----
    (1673, {"args": {"nums": [1, 2, 3], "k": 3}}, True,
     "`1 <= k <= nums.length`，k=3 是上界"),
    (1673, {"args": {"nums": [1, 2, 3], "k": 4}}, False, "k > nums.length"),

    # ---- 普通界 ----
    (1550, {"args": {"arr": [1, 2, 3]}}, True, "`1 <= arr[i] <= 1000`"),
    (1550, {"args": {"arr": [1001]}}, False, "元素越界"),
    (1550, {"args": {"arr": []}}, False, "`1 <= arr.length`"),
]


def test_cases() -> None:
    bad = []
    for q, case, want_ok, why in CASES:
        v = check(q, case)
        got_ok = not v
        if got_ok != want_ok:
            bad.append((q, case["args"], want_ok, v or "合法", why))
    assert not bad, "\n".join(
        f"  q{q} {a} 期望{'合法' if w else '非法'}，实际 {g}   ({why})"
        for q, a, w, g, why in bad)
    print(f"    {len(CASES)} 个手写样例全部符合预期")


def test_truncation_fixed() -> None:
    """`5 * 104` 必须解析成 50000，不能截断成 5。"""
    for q, field, want in ((1014, "max_len", 50000), (2398, "max_v", 50000)):
        rules = parse(q)
        # 找持有该字段的参数
        got = [r.get(field) for r in rules.values()
               if isinstance(r, dict) and field in r]
        assert want in got, (
            f"q{q} 的 {field} 应为 {want}，实际 {got}"
            "（乘法表达式被截断了）")
    print("    表达式截断已修（5 * 104 -> 50000）")


def test_unparsed_is_reported() -> None:
    """无法解析的约束必须显式报告，不能默默当作通过。"""
    from unittest.mock import patch
    from local.gen_testcases.constraints import _desc_text
    text = _desc_text(1298) + "\nThe boxes satisfy an unreviewed relationship.\n"
    with patch('local.gen_testcases.constraints._desc_text', return_value=text):
        u = unparsed(1298)
    assert u, "未知保证必须被报告为未解析"
    print(f"    未解析约束被报告 OK：{u[0][:52]}")


def test_verified_override_wins() -> None:
    """人工核验的约束必须生效（q2140 的行元素界）。"""
    rules = parse(2140)
    assert (rules.get("_rows") or {}).get("questions"), \
        "q2140 应有 _rows 人工核验规则"
    print("    q2140 的人工核验规则生效 OK")


TESTS = {
    "handwritten_cases": test_cases,
    "truncation_fixed": test_truncation_fixed,
    "unparsed_reported": test_unparsed_is_reported,
    "verified_override": test_verified_override_wins,
}


def main() -> None:
    passed = failed = 0
    for name, fn in TESTS.items():
        print(f"\n[{name}]")
        try:
            fn()
            passed += 1
        except AssertionError as e:
            print(f"    **失败**：\n{e}")
            failed += 1
        except Exception as e:  # noqa: BLE001
            print(f"    **异常**：{type(e).__name__}: {e}")
            failed += 1
    print(f"\n=== {passed} 通过 / {failed} 失败 ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
