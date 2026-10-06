# -*- coding: utf-8 -*-
"""按题生成"大规模用例"并把通过校验的追加进语料。

背景：审计显示 83–96% 的覆盖缺口是**输入规模不足**——
语料 n 往往比题面约束小 3~4 个数量级，模型的窄整型累加在真实规模下会溢出，
但在我们的规模下碰不到。加"更多同规模用例"无效，必须加"更大规模的用例"。

与 `differential.py` 的关系：这里**复用**它的校验逻辑
（`python_outputs` + `verify_with_lang`，后者已含多语言投票与崩溃守卫），
但不走 `max_cases=30` 截断——大规模用例是**追加**到现有语料，而不是参与筛选。
这正是它能生效的原因：现有 30 个用例保持不变，历史数字仍可比。

用法：
    python -m local.gen_testcases.scale_expand --qids 2270 --dry_run
    python -m local.gen_testcases.scale_expand --qids 2270 --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import TESTCASES_DIR, load_json, load_snippet, save_json  # noqa: E402
from local.gen_testcases.differential import (MIN_VOTES, WIDTH_SAFE_LANGS,  # noqa: E402
                                              python_outputs, verify_with_lang)
from local.harness.typespec import drop_unrepresentable, parse_python_snippet  # noqa: E402

# --------------------------------------------------------------------------
# 每题的规模生成器：只产出 args，期望值由 Python 参考解推导（与主管线一致）
# --------------------------------------------------------------------------

def gen_2270() -> list[dict]:
    """q2270 waysToSplitArray: 1<=n<=1e5, -1e5<=nums[i]<=1e5.

    失效模式：把前缀和/总和累加进 32 位 int，n*|nums[i]| 超过 2^31 时溢出。
    2^31-1 = 2147483647，用 |nums[i]|=1e5 时阈值恰在 n=21474/21475 之间，
    所以围绕这个边界给用例。
    """
    B = 100000
    out = [
        {"args": {"nums": [B] * 100000}},                       # 极限：和 1e10
        {"args": {"nums": [-B] * 100000}},
        {"args": {"nums": [B if i % 2 == 0 else -B for i in range(100000)]}},
        {"args": {"nums": [B] * 21474}},                        # 2147400000 < 2^31-1
        {"args": {"nums": [B] * 21475}},                        # 2147500000 > 2^31-1
        {"args": {"nums": [B] * 30000}},
        {"args": {"nums": [-B] * 30000}},
        {"args": {"nums": [B] * 50000 + [-B] * 50000}},
        {"args": {"nums": [1] * 99999 + [B]}},
        {"args": {"nums": [B] + [0] * 99998 + [B]}},
    ]
    return out


def gen_2187() -> list[dict]:
    """q2187 minimumTime: 1<=time.length<=1e5, 1<=time[i],totalTrips<=1e7.

    失效模式：每次二分检查算 Σ(mid // time[i])，规模大时该和可达 1e12，
    32 位累加器溢出。time 取值拉满、长度拉满都能触发。
    """
    T = 10 ** 7
    B = 10 ** 7
    return [
        {"args": {"time": [1] * 100000, "totalTrips": T}},
        {"args": {"time": [B] * 100000, "totalTrips": T}},
        {"args": {"time": [B] * 99999 + [1], "totalTrips": T}},
        {"args": {"time": [B // 2] * 100000, "totalTrips": T}},
        {"args": {"time": [1] * 50000 + [B] * 50000, "totalTrips": T}},
        {"args": {"time": [9999999] * 100000, "totalTrips": 1}},
    ]


def gen_2575() -> list[dict]:
    """q2575 divisibilityArray: word 为数字串，1<=n<=1e5, 1<=m<=1e9.

    失效模式：前缀余数按 (rem*10 + digit) % m 递推，rem 可达 1e9-1，
    rem*10 超过 2^31 时 32 位溢出。

    **用例必须"敏感"**：全 9 串 + m=1e9 的正确答案是恒 0，溢出后的值也几乎不可能
    恰好为 0，于是正确解与溢出解结果相同，用例白加。要让答案真的出现 1，
    前缀必须能被 m 整除——所以用**尾随若干个 0** 且 **m 取 10 的幂**。
    """
    n = 10 ** 5
    M = 10 ** 9
    return [
        # 末尾 9 个 0 -> 第 n-9 位起余数为 0（真值出现 1）
        {"args": {"word": "9" * (n - 9) + "0" * 9, "m": M}},
        # 18 个 0 -> 连续 18 个位置判 1
        {"args": {"word": "9" * (n - 18) + "0" * 18, "m": M}},
        # 前 9 个 9，其后全 0
        {"args": {"word": "9" * 9 + "0" * (n - 9), "m": M}},
        # 不同数字模式 + 尾随 0
        {"args": {"word": "123456789" * ((n - 9) // 9) + "0" * 9, "m": M}},
        # 低一档的 10 的幂
        {"args": {"word": "9" * (n - 8) + "0" * 8, "m": 10 ** 8}},
        {"args": {"word": "7" * (n - 6) + "0" * 6, "m": 10 ** 6}},
    ]


def gen_1922() -> list[dict]:
    """q1922 countGoodNumbers: 1<=n<=1e15（受 int32 限制取到 2^31-1）。

    失效模式：答案要模 1e9+7 的快速幂；写成对 n 线性循环会超时，
    快速幂里不取模的乘法会溢出。
    """
    M = 2 ** 31 - 1
    return [
        {"args": {"n": M}},
        {"args": {"n": M - 1}},
        {"args": {"n": 10 ** 9}},
        {"args": {"n": 999999999}},
        {"args": {"n": 65536}},
    ]


def gen_2616() -> list[dict]:
    """q2616 minimizeMax: 1<=n<=1e5, 0<=nums[i]<=1e9, 0<=p<=n/2.

    失效模式（**不是溢出，是二分上界取错**）：模型常写
        right = nums[p] - nums[0]
    而正确上界是 nums[n-1] - nums[0]。要让答案**超过** nums[p]-nums[0]，
    得让"被迫配对"里出现一个跨越 p 的大间隔。

    构造（n=2p，p 为偶数）：前 p+1 个元素紧凑（0..p），第 p+1 个元素起跳到
    BIG，于是贪心必须把 (nums[p], BIG) 配成一对，答案 = BIG - p，
    而模型的上界只有 p。取 BIG=1e9、p=50000 -> 真答案 999950000，模型最多搜到 50000。
    """
    n = 100000
    p = n // 2
    BIG = 10 ** 9
    forced = (list(range(p + 1)) + [BIG]
              + [BIG + i for i in range(1, n - p - 1)])
    assert len(forced) == n, len(forced)
    return [
        # 决定性反例：答案远大于 nums[p]-nums[0]
        {"args": {"nums": forced, "p": p}},
        # 同一构造的小尺寸版本，便于定位
        {"args": {"nums": [0, 10, 11, 100], "p": 2}},
        {"args": {"nums": [0, 1, 2, 3, 1000, 1001], "p": 3}},
        # 规模类（覆盖计数/差值溢出）
        {"args": {"nums": list(range(n)), "p": p}},
        {"args": {"nums": [BIG - i for i in range(n)], "p": p}},
        {"args": {"nums": [0] * n, "p": p}},
    ]


def gen_1550() -> list[dict]:
    """q1550 threeConsecutiveOdds: 1<=arr.length<=1000, 1<=arr[i]<=1000.

    两类缺口，都要补：

    1. **下溢边界**：模型常写 `0..=arr.len()-3` / `i <= arr.size()-3`，
       n<3 时无符号下溢成巨大值，随后越界访问 -> LeetCode 判 RE。
       而原语料最短只有 n=3，永远碰不到 -> 必须补 n=1、n=2。
    2. **规模**：拉满 n 与取值。

    （C 的 `for(i=2;i<arrSize;i++) arr[i-3]` 在 n>=3 时读 arr[-1]，
      属越界读但无符号检查时结果不变；LeetCode 靠 sanitizer 报 RE，
      本地无 sanitizer，**这类靠加用例修不了**——见文档。）
    """
    out = []
    for n in (1, 2, 3):
        for pat in ([1] * n, [2] * n, [1] * (n - 1) + [2] if n > 1 else [1]):
            out.append({"args": {"arr": list(pat)}})
    out.append({"args": {"arr": [1, 1, 2]}})
    out.append({"args": {"arr": [2, 1, 1]}})
    out += [
        {"args": {"arr": [1] * 1000}},
        {"args": {"arr": [2] * 1000}},
        {"args": {"arr": [1, 1] + [2] * 998}},
        {"args": {"arr": [2] * 997 + [1, 1, 1]}},
        {"args": {"arr": [1, 2] * 500}},
        {"args": {"arr": [999] * 1000}},
    ]
    # de-duplicate while keeping order
    seen, uniq = set(), []
    for c in out:
        k = tuple(c["args"]["arr"])
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


SCALE_GENERATORS: dict[int, callable] = {
    2270: gen_2270,
    2187: gen_2187,
    2575: gen_2575,
    1922: gen_1922,
    2616: gen_2616,
    1550: gen_1550,
}


# --------------------------------------------------------------------------

def validate(qid: int, candidates: list[dict], backend: str,
             verbose: bool) -> tuple[list[dict], dict]:
    """跑与主管线相同的校验，返回 (可入库用例, 统计)。"""
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    kept, dropped_oom = drop_unrepresentable(sig, candidates)
    stats = {"candidates": len(candidates),
             "dropped_unrepresentable": len(dropped_oom)}

    py = python_outputs(qid, kept, backend)
    idx = [i for i, o in enumerate(py) if o is not None]
    stats["dropped_python_failed"] = len(kept) - len(idx)
    cases = [dict(kept[i], expected=py[i]) for i in idx]
    expected = [c["expected"] for c in cases]

    voters: list[list[str]] = [["python3"] for _ in cases]
    for lang in ("c", "cpp", "java", "rust", "csharp"):
        if not cases:
            break
        agreed, reason, crashed = verify_with_lang(
            qid, lang, cases, expected, backend, verbose)
        if not agreed:
            if verbose and reason:
                print(f"    {lang}: 不投票 ({reason[:90]})")
            continue
        for i in agreed:
            voters[i].append(lang)
        if verbose:
            print(f"    {lang}: 认可 {len(agreed)}/{len(cases)}，"
                  f"崩溃用例 {len(crashed)}")

    accepted, rejected = [], {"low_votes": 0, "no_width_safe": 0}
    for i, c in enumerate(cases):
        v = voters[i]
        if len(v) < MIN_VOTES:
            rejected["low_votes"] += 1
            continue
        if not (set(v) & set(WIDTH_SAFE_LANGS)):
            rejected["no_width_safe"] += 1
            continue
        accepted.append(dict(c, votes=v))
    stats.update(rejected)
    stats["accepted"] = len(accepted)
    return accepted, stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", required=True)
    ap.add_argument("--backend", default="docker")
    ap.add_argument("--dry_run", action="store_true",
                    help="只生成并校验，不写入语料")
    ap.add_argument("--apply", action="store_true", help="把通过的用例追加进语料")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    qids = [int(x) for x in args.qids.split(",") if x.strip()]
    for qid in qids:
        gen = SCALE_GENERATORS.get(qid)
        if gen is None:
            print(f"q{qid}: 没有规模生成器，跳过")
            continue
        cand = gen()
        print(f"\nq{qid}: 生成 {len(cand)} 个大规模候选")
        accepted, stats = validate(qid, cand, args.backend, args.verbose)
        print(f"  校验通过 {stats['accepted']}/{stats['candidates']}  {stats}")
        for c in accepted[:3]:
            dims = ", ".join(
                f"{k}={len(v)}" if isinstance(v, (list, str)) else f"{k}={v}"
                for k, v in c["args"].items())
            exp = str(c["expected"])
            print(f"    {dims}  ->  expected={exp[:40]}"
                  f"{'...' if len(exp) > 40 else ''}")

        if args.apply and accepted:
            p = TESTCASES_DIR / str(qid) / "cases.json"
            old = load_json(p) if p.exists() else []
            save_json(p, old + accepted, indent=1)
            print(f"  已追加 {len(accepted)} 条 -> {p}（原 {len(old)} 条）")


if __name__ == "__main__":
    main()
