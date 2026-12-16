# -*- coding: utf-8 -*-
"""按签名 + 约束自动生成"大规模用例"，替代一题一写的生成器。

设计约束：
  * 只处理 PlainSig（单方法）且参数类型在 int/float/str/bool/List[int|float|str] 内；
    树、链表、设计题、二维数组直接返回 None。
  * 值一律落在 constraints.parse(qid) 给出的区间内；最终仍要过 constraints.check()。
  * 字符串参数若题面没给长度上限，按 1 个字符处理（这类参数通常是 letter 之类）。
  * 支持参数间依赖：len_from / len_eq / member_of / max_from_len / max_half_of。
"""
from __future__ import annotations

import json
import random
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import load_snippet  # noqa: E402
from local.gen_testcases import constraints  # noqa: E402
from local.harness.typespec import (Bool, Float, Int, ListT, PlainSig, Str,  # noqa: E402
                                    UnsupportedProblemError, parse_python_snippet)

# 驱动把用例以**源码字面量**嵌进各语言程序：1e5 个元素意味着每个语言要编译一个
# 几百 KB 的源文件，6 个语言 × 5 个轮廓会把单题校验拖到 10 分钟量级（实测 q134）。
# 2e4 已足够触发 32 位溢出（2e4 × 1e5 = 2e9 > 2^31）与 O(n^2) 超时，取 2 万。
MAX_ELEMS = 20_000
MAX_2D_ELEMS = 20_000        # 二维用例的驱动源码是逐元素字面量，太大 C/C++ 会编译不动
DEFAULT_LIST_LEN = 2_000
DEFAULT_STR_CHARS = string.ascii_lowercase
DEP_KEYS = ("len_from", "len_eq", "member_of", "max_from_len", "max_half_of")


def _bounds(rule: dict, ref_len: int | None = None) -> tuple[int, int]:
    lo = rule.get("min_v", 1)
    hi = rule.get("max_v", 1000)
    if not isinstance(lo, int):
        lo = 1
    if ref_len is not None:
        for key, calc in (("max_from_len", ref_len), ("max_v_from_len", ref_len),
                          ("max_half_of", ref_len // 2)):
            if key in rule:
                hi = calc
        if "min_half_of" in rule:
            lo = ref_len // 2
    if not isinstance(hi, int):
        hi = 1000
    if hi < lo:
        lo, hi = hi, lo
    return lo, hi


def _length(rule: dict, lengths: dict, rules: dict | None = None) -> int:
    for key in ("len_from", "len_eq"):
        ref = rule.get(key)
        if isinstance(ref, str) and ref in lengths:
            return lengths[ref]
        # 参考的是"题面变量"（如 q134 的 n）而不是参数名：用它的上界当长度
        if isinstance(ref, str) and rules and isinstance(rules.get(ref), dict):
            hi = rules[ref].get("max_v")
            if isinstance(hi, int) and hi > 0:
                return min(hi, MAX_ELEMS)
    hi = rule.get("max_len")
    if isinstance(hi, int) and hi > 0:
        return min(hi, MAX_ELEMS)
    return DEFAULT_LIST_LEN


def _profile_values(profile, n, lo, hi, rng, uniq):
    if n <= 0:
        return []
    if profile == "max":
        vals = [hi] * n
    elif profile == "min":
        vals = [lo] * n
    elif profile == "alt":
        vals = [lo if i % 2 else hi for i in range(n)]
    elif profile == "ramp":
        span = hi - lo
        if span <= 0:
            vals = [lo] * n
        else:
            step = max(1, span // max(1, n))
            vals = [lo + (i * step) % (span + 1) for i in range(n)]
    else:
        vals = [rng.randint(lo, hi) for _ in range(n)]
    if uniq:
        span = hi - lo + 1
        if span >= n:
            vals = [lo + i for i in range(n)] if profile != "max" else list(range(hi - n + 1, hi + 1))
    return vals


def _string_value(profile, n, charset, rng):
    if n <= 0:
        return ""
    cs = charset or DEFAULT_STR_CHARS
    if profile == "max":
        return cs[-1] * n
    if profile == "min":
        return cs[0] * n
    if profile in ("ramp", "alt"):
        return "".join(cs[i % len(cs)] for i in range(n))
    return "".join(rng.choice(cs) for _ in range(n))


def _matrix(name: str, rule: dict, rules: dict, profile: str, rng) -> tuple[list, int] | tuple[None, None]:
    """二维参数。按参数名分派：graph 对称、triangle 锯齿、matrix 方阵，其余按 row_len。"""
    lo = rule.get("min_v", 0)
    hi = rule.get("max_v", 1000)
    if not isinstance(lo, int):
        lo = 0
    if not isinstance(hi, int):
        hi = 1000

    side_cap = int(MAX_2D_ELEMS ** 0.5)                   # 方阵/图的边长上限（约 141）
    if name == "graph":                                  # 无向图：对称 0/1
        n = rules.get("n", {}).get("max_v") if isinstance(rules.get("n"), dict) else None
        n = min(n if isinstance(n, int) and n > 0 else 50, 300, side_cap)
        pick = (lambda: 1) if profile == "max" else (lambda: 0) if profile == "min" else (lambda: rng.randint(0, 1))
        g = [[1 if i == j else pick() for j in range(n)] for i in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                g[j][i] = g[i][j]
        return g, n

    if name == "triangle":                              # 锯齿：第 i 行 i+1 个
        hi_rows = rule.get("max_len") or 200
        rows = int(min(hi_rows, 200))
        return [[rng.randint(lo, hi) for _ in range(i + 1)] for i in range(rows)], rows

    if name == "matrix":                                # 方阵 m x n
        side = int(min(rule.get("max_len") or 300, 300, side_cap))
        cell = (lambda: hi) if profile == "max" else (lambda: lo) if profile == "min" else (lambda: rng.randint(lo, hi))
        return [[cell() for _ in range(side)] for _ in range(side)], side

    width = rule.get("row_len")
    width = int(width) if isinstance(width, int) and width > 0 else 3
    max_rows = rule.get("max_len") or DEFAULT_LIST_LEN
    rows = int(min(max_rows, MAX_2D_ELEMS // max(1, width)))
    uniq_elems = bool(rule.get("uniq_row_elems"))
    uniq_rows = bool(rule.get("uniq_rows") or rule.get("uniq_global"))
    out, seen = [], set()
    for _ in range(rows):
        if uniq_elems:
            pool = list(range(lo, min(hi, lo + width - 1) + 1))
            row = rng.sample(pool, min(width, len(pool))) if len(pool) >= width else pool
        elif profile == "max":
            row = [hi] * width
        elif profile == "min":
            row = [lo] * width
        elif profile == "ramp":
            row = [lo + (i * max(1, (hi - lo) // max(1, rows))) % (hi - lo + 1) for i in range(width)]
        else:
            row = [rng.randint(lo, hi) for _ in range(width)]
        if uniq_rows:
            key = tuple(row)
            if key in seen:
                continue
            seen.add(key)
        out.append(row)
    if rule.get("ordered_rows"):
        try:
            out.sort()
        except TypeError:
            pass
    return out, len(out)


def _make(typ, rule, rules, profile, lengths, rng, name="", args=None):
    """造一个参数值；返回 (value, length_or_None)。"""
    args = args or {}
    if isinstance(typ, Str):
        hi = rule.get("max_len")
        n = min(hi, MAX_ELEMS) if isinstance(hi, int) and hi > 0 else 1
        # len_from 指向**标量参数**时（q1963：len(s) == n，n 是 int），
        # 长度表里没有它，必须从已生成的 args 里取值。
        src = rule.get("len_from")
        if src:
            if isinstance(args.get(src), int) and args[src] > 0:
                n = min(args[src], MAX_ELEMS)
            else:
                # len_from 指向的参数不在签名里（q1963 的 n 只存在于题面），
                # 退而用该参数规则里的上界当作长度上界。
                ref_rule = rules.get(src)
                rv = ref_rule.get("max_v") if isinstance(ref_rule, dict) else None
                if isinstance(rv, int) and rv > 0:
                    n = min(rv, MAX_ELEMS)
        # q1963 的题面要求 "n is even."（n = len(s)）：生成器必须给偶数长度，
        # 否则所有候选都会被 len_even 规则拒掉（实测 5/5 全丢）。
        if rule.get("len_even") and n % 2:
            n = max(2, n - 1)
        return _string_value(profile, n, rules.get("_charset"), rng), n
    if isinstance(typ, Bool):
        return profile != "min", None
    if isinstance(typ, Float):
        lo, hi = _bounds(rule)
        return (float(lo) if profile == "min" else float(hi)), None
    if isinstance(typ, Int):
        ref = None
        for key in ("max_from_len", "max_v_from_len", "max_half_of", "min_half_of"):
            if isinstance(rule.get(key), str) and rule[key] in lengths:
                ref = lengths[rule[key]]
        lo, hi = _bounds(rule, ref)
        # q2269：k <= len(num)，而 num 是**整数**——它的"长度"是位数，
        # 不是列表长度。不处理就会造出 k=1000 去打 10 位数，Rust 直接越界 panic。
        src_len = rule.get("max_from_len")
        if src_len and isinstance(args.get(src_len), int):
            hi = min(hi, len(str(abs(args[src_len]))))
        # 题面限定数字位（q1323 "consists of only 6 and 9 digits"）：
        # 规则里登记了 digits，但生成器此前不认，造出含 1/0 的数 → 全被拒绝。
        allowed = rule.get("digits")
        if allowed:
            import random as _r
            cands = []
            for _ in range(200):
                size = _r.randint(1, min(9, len(str(max(1, hi)))))
                cands.append(int("".join(_r.choice(allowed) for _ in range(size))))
            cands = [c for c in cands if lo <= c <= hi]
            if cands:
                return (max(cands) if profile == "max" else min(cands) if profile == "min"
                        else rng.choice(cands)), None
        return (hi if profile == "max" else lo if profile == "min" else rng.randint(lo, hi)), None
    if isinstance(typ, ListT):
        n = _length(rule, lengths, rules)
        inner = typ.inner
        if isinstance(inner, ListT):
            return _matrix(name, rule, rules, profile, rng)
        if isinstance(inner, Int):
            # 自引用上界（q2610：nums[i] <= nums.length）用本参数的长度 n 当参考值
            self_ref = any(rule.get(k) == name for k in ("max_v_from_len", "max_from_len"))
            has_bounds = any(k in rule for k in ("min_v", "max_v", "max_v_from_len",
                                                 "max_from_len", "max_half_of"))
            if has_bounds:
                lo, hi = _bounds(rule, n if self_ref else None)
            else:
                # 题面没给显式值域，但往往有隐含的上界：
                #   q1920: nums[i] < len(nums)     -> 0..n-1
                #   q1733: languages[i][j] <= n    -> 1..n（n 是另一个参数）
                # 用它们当默认值域，比 0..1000 的盲目默认更不容易造出非法输入。
                if isinstance(args.get("n"), int) and args["n"] > 0:
                    lo, hi = 1, args["n"]
                else:
                    lo, hi = 0, max(0, n - 1)
            return _profile_values(profile, n, lo, hi, rng, bool(rule.get("uniq_elem"))), n
        if isinstance(inner, Float):
            lo, hi = _bounds(rule)
            return [float(lo) if profile == "min" else float(hi)] * n, n
        if isinstance(inner, Str):
            cs = rules.get("_charset") or DEFAULT_STR_CHARS
            return [_string_value(profile, 1, cs, rng) for _ in range(n)], n
    return None, None


def build_candidates(qid: int, profiles=("max", "min", "alt", "ramp", "rand")):
    """返回 (candidates, reason)。reason 非空表示无法模板化。"""
    try:
        sig = parse_python_snippet(load_snippet(qid, "python3"))
    except UnsupportedProblemError as exc:
        return [], f"不支持的签名：{exc}"
    except Exception as exc:                                   # noqa: BLE001
        return [], f"读取签名失败：{type(exc).__name__}"
    if not isinstance(sig, PlainSig):
        return [], "设计题（多方法）不在模板范围"

    rules = constraints.parse(qid)
    if rules.get("_charset") is None and any(isinstance(p.typ, Str) for p in sig.params):
        rules = dict(rules, _charset=DEFAULT_STR_CHARS)

    # 返回 List[List[...]] 的多为组合类题：输入规模一大，**期望输出会爆炸**
    # （q47 在 100 个候选下生成 5 条用例，单题校验耗时 350 秒）。
    # 这类题的"更大规模"意义有限，反而拖垮投票与存储，因此把输入长度压到 200。
    nested_ret = isinstance(sig.ret, ListT) and isinstance(sig.ret.inner, ListT)
    if nested_ret:
        rules = json.loads(json.dumps(rules))
        for key, val in rules.items():
            if isinstance(val, dict) and isinstance(val.get("max_len"), int):
                val["max_len"] = min(val["max_len"], 200)
        rules["_combinatorial"] = True
        # 全排列一类题（q47：n<=8 → 40320 条输出）规模已被约束封顶，
        # 再跑 5 个轮廓只会把投票时间乘以 5，收益为零。只保留 2 个轮廓。
        profiles = ("max", "rand")

    # 大规模题也降轮廓数：编译成本随元素数线性上升，5 个轮廓换不来 5 倍覆盖。
    big = any(isinstance(v, dict) and isinstance(v.get("max_len"), int) and v["max_len"] > 10_000
              for v in rules.values())
    if big and len(profiles) > 3:
        profiles = ("max", "alt", "rand")

    out = []
    for pi, profile in enumerate(profiles):
        rng = random.Random(1000 + qid * 100 + pi)
        args, lengths = {}, {}
        pending = list(sig.params)

        for _ in range(len(pending) + 1):           # 依赖可能多轮才解析完
            progressed = False
            for p in list(pending):
                rule = rules.get(p.name) or {}
                if any(k in rule for k in ("len_from", "len_eq")) and isinstance(
                        rule.get(rule.get("len_from") or rule.get("len_eq")), str) \
                        and (rule.get("len_from") or rule.get("len_eq")) not in lengths:
                    continue                        # 等参考参数先就位
                if isinstance(rule.get("member_of"), str) and rule["member_of"] not in args:
                    continue
                if "member_of" in rule:
                    pool = args.get(rule["member_of"]) or []
                    if not pool:
                        continue
                    args[p.name] = rng.choice(pool)
                    pending.remove(p)
                    progressed = True
                    continue
                val, n = _make(p.typ, rule, rules, profile, lengths, rng, p.name, args)
                if val is None:
                    continue
                args[p.name] = val
                if n is not None:
                    lengths[p.name] = n
                pending.remove(p)
                progressed = True
            if not pending or not progressed:
                break

        if pending:
            continue                                # 有参数没造出来，跳过这个 profile
        out.append({"args": args})

    if not out:
        return [], "参数类型超出模板能力（可能是树/链表/二维）"
    return out, ""


def clean(candidates: list[dict], qid: int) -> tuple[list[dict], int]:
    kept, dropped = [], 0
    for c in candidates:
        try:
            if constraints.check(qid, c):
                dropped += 1
                continue
        except Exception:                                     # noqa: BLE001
            dropped += 1
            continue
        kept.append(c)
    return kept, dropped
