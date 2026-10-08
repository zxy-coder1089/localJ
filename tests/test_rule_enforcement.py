# -*- coding: utf-8 -*-
r"""批次 2 的规则执行测试：字符集、唯一性、长度跟随、按行有序、未知约束通道。

对应审查发现
------------
- **B-006**：字符集约束**从未生效** —— `parse` 里 `_charset` 先被初始化成 None，
  之后又用 `setdefault` 赋值（键已存在 → 不生效），而且 `check` 根本不读它。
  实测 `check(1717, {"s": "AAA"})` 返回空（= 合法）。
- **B-002**：唯一性保证（q1298/q2225/q2332）**没有任何实现执行**，
  于是 ≥15 条违反题面保证的用例入库、`scan_corpus` 还报"0 条非法"。
- **B-008**：`len_from`（长度跟随另一参数）生成器在用、检查器不执行。
- **B-010**：本批次新增的 `_sorted` 被 `all(isinstance(x, int))` 守卫排除，
  对唯一有该保证的 q624 零覆盖（行序违例检不出）。
- **B-001**：`_unparsed` 只被 `scan_corpus` 打印，`check` 完全不看。
  **注意默认语义**：未知 ≠ 违规。`check` 默认 `strict_unparsed=False`
  （否则 45 道题的语料会被整批删光）；"未知不得发布"由**发布闸门**负责。

用法
----
    python -m local.tests.test_rule_enforcement
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.gen_testcases import constraints as K  # noqa: E402


def test_charset_enforced() -> None:
    """B-006：字符集必须真的被执行。"""
    # q1717 题面：s consists of lowercase English letters only.
    assert K.check(1717, {"args": {"s": "AAA", "x": 1, "y": 1}}), \
        "q1717 的 s='AAA' 应因含大写字母被拒"
    assert not K.check(1717, {"args": {"s": "abc", "x": 1, "y": 1}}), \
        "q1717 的 s='abc' 应合法"
    # q2138 语料 case[5]/[7] 的 s 含空格 —— 审查代理 B 指出这两条已入库
    v = K.check(2138, {"args": {"s": "hello world", "k": 4, "fill": "_"}})
    assert v, "q2138 的 s 含空格应被拒（题面限定小写字母）"
    print(f"    字符集生效 OK（q2138 空格 -> {v[0][:44]}…）")

    # 反向：并集语义。q2288 题面同时提到 letters 与 digits，
    # 若取"首个匹配"会误拒数字。
    cs = K.parse(2288).get("_charset") or ""
    assert "0" in cs and "a" in cs, f"q2288 的字符集应是并集，实际 {cs!r}"
    print(f"    并集语义 OK（q2288 charset={cs!r}）")


def test_uniqueness_enforced() -> None:
    """B-002：唯一性必须真的被执行（这是 ≥15 条已入库违例的根因）。"""
    # q1298：All values of containedBoxes[i] are unique.
    assert K.check(1298, {"args": {
        "status": [1, 1], "candies": [1, 1], "keys": [[1], [0]],
        "containedBoxes": [[1, 1], [0]], "initialBoxes": [0]}}), \
        "q1298 的 containedBoxes[0]=[1,1] 行内重复应被拒"
    assert not K.check(1298, {"args": {
        "status": [1, 1], "candies": [1, 1], "keys": [[1], [0]],
        "containedBoxes": [[1], [0]], "initialBoxes": [0]}}), \
        "q1298 无重复应合法"
    # q2225：All matches[i] are unique.
    assert K.check(2225, {"args": {"matches": [[5, 6], [5, 6]]}}), \
        "q2225 重复的 matches 行应被拒"
    assert not K.check(2225, {"args": {"matches": [[1, 2], [3, 4]]}}), \
        "q2225 不重复应合法"
    # q2332：Each element in passengers is unique.
    assert K.check(2332, {"args": {"buses": [1, 2], "passengers": [3, 3],
                                   "capacity": 5}}), \
        "q2332 的 passengers 元素重复应被拒"
    assert not K.check(2332, {"args": {"buses": [1, 2], "passengers": [3, 4],
                                       "capacity": 5}}), \
        "q2332 元素不重复应合法"
    print("    唯一性生效 OK（q1298 行内 / q2225 行 / q2332 元素）")


def test_len_from_enforced() -> None:
    """B-007 / B-008：长度关系要按「整数的值」比，**不能取十进制位数**。

    B-007 原缺陷：`_lenof` 对整数返回 `len(str(abs(n)))`，于是
        q1298 `n == status.length`，n=2 被算成长度 **1**
        -> `status.length=2 != n.length=1` 误判非法
    一旦触发，所有 len>=10 的合法用例都会被误拒（scan 会误删）。

    我第一版改成「整数返回 None（不可比）」**更糟**：它让 q624 的
    `arrays.length=1 != m.length=None` 变成误报。
    正确语义是 **整数取它的值**（`_lenval`）。
    """
    # q1298：n 的值 == 各数组长度。n=2 + 两个长度 2 的数组 -> 合法
    legal = {"args": {"n": 2, "status": [1, 1], "candies": [1, 1],
                      "keys": [[1], [0]], "containedBoxes": [[1], [0]],
                      "initialBoxes": [0]}}
    assert not K.check(1298, legal), (
        f"q1298 n=2 与长度 2 应合法（旧 _lenof 会算成 n.length=1 误拒）："
        f"{K.check(1298, legal)}")
    # 长度不等 -> 非法
    bad = {"args": {"n": 3, "status": [1, 1], "candies": [1, 1],
                    "keys": [[1], [0]], "containedBoxes": [[1], [0]],
                    "initialBoxes": [0]}}
    assert K.check(1298, bad), "q1298 n=3 与长度 2 应非法"

    # q624：`m == arrays.length`，m 是**整数**，值就是长度
    assert not K.check(624, {"args": {"arrays": [[1, 3]], "m": 1}}), (
        f"q624 arrays 长度 1 == m=1 应合法（不可比会误报）："
        f"{K.check(624, {'args': {'arrays': [[1, 3]], 'm': 1}})}")
    r = K.parse(624)
    assert any(v.get("len_from") == "m" for v in r.values()
               if isinstance(v, dict)), "q624 应解析出 len_from=m"
    print("    长度关系按整数值比较 OK（q1298 链式 / q624 len_from）")


def test_sorted_per_row_enforced() -> None:
    """B-010：q624 的 `arrays[i] is sorted in ascending order` 要按**行**查。"""
    assert K.parse(624).get("_sorted"), "q624 应解析出 _sorted"
    v = K.check(624, {"args": {"arrays": [[3, 1]], "m": 1}})
    assert v, "q624 的降序行 [3,1] 应被拒（旧实现因参数类型守卫检不出）"
    assert not K.check(624, {"args": {"arrays": [[1, 3]], "m": 1}}), \
        "q624 的升序行 [1,3] 应合法"
    print(f"    按行有序生效 OK（降序行 -> {v[0][:44]}…）")


def test_unparsed_is_a_separate_channel() -> None:
    """B-001：未知约束走独立通道，**不**当成违规。

    把它当成违规会让 45 道题的语料被 `scan_corpus --apply` 整批删光
    （本函数第一版就是这么写的，被自测立刻抓到）。
    """
    q = 2398
    lines = K.unparsed(q)
    assert lines, f"q{q} 应有未解析的约束行"
    # 默认（strict_unparsed=False）：未知 ≠ 违规
    assert not K.check(q, {"args": {"chargeTimes": [1] * 100,
                                    "runningCosts": [1] * 100,
                                    "budget": 10}}), \
        "默认不应把未知约束当违规（否则会误删整题语料）"
    # 显式 strict：未知 → 不通过（供入库前逐条复核使用）
    assert K.check(q, {"args": {"chargeTimes": [1] * 100,
                                "runningCosts": [1] * 100, "budget": 10}},
                   strict_unparsed=True), \
        "显式 strict_unparsed=True 时应把未知记为不通过"
    print(f"    未知约束通道 OK（q{q} 有 {len(lines)} 行未解析）")


TESTS = {
    "charset_enforced": test_charset_enforced,
    "uniqueness_enforced": test_uniqueness_enforced,
    "len_from_enforced": test_len_from_enforced,
    "sorted_per_row_enforced": test_sorted_per_row_enforced,
    "unparsed_separate_channel": test_unparsed_is_a_separate_channel,
}


def main() -> None:
    passed = failed = 0
    for name, fn in TESTS.items():
        print(f"\n[{name}]")
        try:
            fn()
            passed += 1
        except AssertionError as e:
            print(f"    **失败**：{e}")
            failed += 1
        except Exception as e:  # noqa: BLE001
            print(f"    **异常**：{type(e).__name__}: {e}")
            failed += 1
    print(f"\n=== {passed} 通过 / {failed} 失败 ===")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
