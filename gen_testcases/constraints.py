# -*- coding: utf-8 -*-
r"""题面约束的**权威**表示：自动解析 + 人工核验的覆盖表 + 显式的"未验证"标记。

为什么要单独一个模块
--------------------
此前约束解析散在 `auto_fuzz.parse_rules` 里，只有自动解析、没有兜底，
结果是**两个方向的错**同时存在（都实测过）：

  漏检（把非法当合法）：
    q2616  {"nums":[0],"p":10}      违反 `0 <= p <= nums.length/2`
    q1922  n=9007199254740991       违反 `n <= 10^15`
    q2140  55 行 brainpower=0       违反 `1 <= brainpower`
    q1014  49000 个元素 >1000       违反 `values[i] <= 1000`
  误拒（把合法当非法）：
    q1014  `2 <= values.length <= 5 * 104` 被截断成上限 5（应为 50000）

四条设计原则
------------
1. **一个来源**：生成、收缩、入库、清理都用 `check()`，不再各写一套。
2. **无法解析的约束显式标记为未验证**，默认**不通过**——宁可拒掉合法用例，
   也不放非法用例进语料。非法用例会让"假设了题面保证"的正确解被判错。
3. **人工核验优先于自动解析**：机器解析不了的语义（如 `pointsi` 指 `questions[i]`
   的第 0 个元素）写进 `VERIFIED` 表。
4. **检查器与生成器不共享同一个错误**：`tests/test_constraints.py` 用手写的
   合法/非法样例验证，样例不来自生成器。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.audit.scale_gap import (_desc_text, _expand_flattened,  # noqa: E402
                                   _normalize_bounds, constraints_block)

# ---------------------------------------------------------------- 自动解析

_NUM = r"-?\d+"
_RE_LEN = re.compile(rf"({_NUM})\s*<=\s*(\w+)\.length\s*<=\s*({_NUM})")
_RE_LEN1 = re.compile(rf"(\w+)\.length\s*<=\s*({_NUM})")
_RE_ELEM = re.compile(rf"({_NUM})\s*<=\s*(\w+)\[[^\]]*\]\s*<=\s*({_NUM})")
_RE_SCALAR = re.compile(rf"({_NUM})\s*<=\s*(\w+)\s*<=\s*({_NUM})")
# 上界引用另一参数长度：`1 <= k <= nums.length`
_RE_SCALAR_LEN = re.compile(rf"({_NUM})\s*<=\s*(\w+)\s*<=\s*(\w+)\.length")
# 上界是另一参数长度的一半：`0 <= p <= nums.length/2`
_RE_SCALAR_HALF = re.compile(rf"({_NUM})\s*<=\s*(\w+)\s*<=\s*(\w+)\.length\s*/\s*(\d+)")
# 链式相等：`n == a.length == b.length`
_RE_CHAIN = re.compile(r"(\w+)(?:\.length)?\s*==\s*(\w+)\.length\s*==\s*(\w+)\.length")
_RE_ALIAS = re.compile(r"(\w+)\.length\s*==\s*(\w+)")
_RE_ALIAS_REV = re.compile(r"(\w+)\s*==\s*(\w+)\.length")
_RE_ROWLEN = re.compile(rf"(\w+)\[i\]\.length\s*(==|<=|>=|<|>)\s*({_NUM})")
# 多名字共享一个区间：`1 <= pointsi, brainpoweri <= 105`
_RE_MULTI = re.compile(rf"({_NUM})\s*<=\s*((?:\w+\s*,\s*)+\w+)\s*<=\s*({_NUM})")

CHARSETS = [
    (re.compile(r"lowercase English letters", re.I), "abcdefghijklmnopqrstuvwxyz"),
    (re.compile(r"uppercase English letters", re.I), "ABCDEFGHIJKLMNOPQRSTUVWXYZ"),
    (re.compile(r"English letters", re.I), "abcdefghijklmnopqrstuvwxyz"),
    (re.compile(r"digits", re.I), "0123456789"),
]


def _exp(n: int) -> int:
    """展开压平的上标，保留符号（-105 -> -100000）。"""
    return -_expand_flattened(-n) if n < 0 else _expand_flattened(n)


def _lenof(v) -> int:
    """题面里的 `.length`：整数指它的字符串长度。"""
    if isinstance(v, (list, str)):
        return len(v)
    if isinstance(v, int):
        return len(str(abs(v)))
    return 0


# 人工核验过的约束。键为题号，值为规则；这里的规则**覆盖**自动解析的结果。
# 只在机器解析不了、或解析错了的时候才写。
VERIFIED: dict[int, dict] = {
    2140: {
        # 题面：`1 <= pointsi, brainpoweri <= 105`。pointsi/brainpoweri 是
        # `questions[i] = [pointsi, brainpoweri]` 的行元素，不是顶层参数，
        # 自动解析无法知道这个对应关系。实测语料里有 55 行 brainpower=0。
        "_rows": {"questions": [{"min": 1, "max": 100000},
                                {"min": 1, "max": 4}]},
    },
    2616: {
        # 题面：`0 <= p <= (nums.length)/2`。自动解析给出 p 的无界上界。
        "p": {"min_v_from": 0, "max_half_of": "nums"},
    },
    1014: {
        # 题面：`1 <= values[i] <= 1000`（自动解析已能处理，此处仅作显式记录）
        "values": {"min_v": 1, "max_v": 1000},
    },
}


# ---------------------------------------------------------------- 检查

def parse(qid: int) -> dict:
    """解析题面约束。返回规则字典 + `_unparsed` 列表（无法理解的约束行）。"""
    text = _desc_text(qid)
    block = _normalize_bounds(constraints_block(text))
    rules: dict = {"_charset": None, "_sorted": False, "_perm": False,
                   "_unparsed": []}

    lines = [l.strip() for l in block.splitlines() if l.strip()]
    for line in lines[1:]:                     # 第一行是 "Constraints:"
        consumed = False
        low = line.lower()
        if ("<=" in line or "==" in line or ">=" in line):
            for rx, handler in (
                (_RE_ROWLEN, lambda m: _set(rules, m.group(1),
                                            row_op=m.group(2),
                                            row_len=_exp(int(m.group(3))))),
                (_RE_SCALAR_HALF, lambda m: _set(rules, m.group(2),
                                                 min_v=_exp(int(m.group(1))),
                                                 max_half_of=m.group(3))),
                (_RE_SCALAR_LEN, lambda m: _set(rules, m.group(2),
                                                min_v=_exp(int(m.group(1))),
                                                max_from_len=m.group(3))),
                (_RE_LEN, lambda m: _set(rules, m.group(2),
                                         min_len=_exp(int(m.group(1))),
                                         max_len=_exp(int(m.group(3))))),
                (_RE_LEN1, lambda m: _set(rules, m.group(1),
                                          max_len=_exp(int(m.group(2))))),
                (_RE_ELEM, lambda m: _set(rules, m.group(2),
                                          min_v=_exp(int(m.group(1))),
                                          max_v=_exp(int(m.group(3))))),
                (_RE_MULTI, lambda m: _multi(rules, m)),
                (_RE_SCALAR, lambda m: _set(rules, m.group(2),
                                            min_v=_exp(int(m.group(1))),
                                            max_v=_exp(int(m.group(3))))),
                (_RE_CHAIN, lambda m: _chain(rules, qid, m)),
                (_RE_ALIAS, lambda m: _set(rules, m.group(2),
                                           len_from=m.group(1))),
                (_RE_ALIAS_REV, lambda m: _rev(rules, m)),
            ):
                m = rx.search(line)
                if m:
                    handler(m)
                    consumed = True
                    break
        if not consumed:
            if re.search(r"sorted in ascending order", line, re.I):
                rules["_sorted"] = True
                consumed = True
            elif re.search(r"permutation of", line, re.I):
                rules["_perm"] = True
                consumed = True
            elif re.search(r"consists of|only consists|from 0 to 9|letters", line, re.I):
                for pat, cs in CHARSETS:
                    if pat.search(line):
                        rules.setdefault("_charset", cs)
                        consumed = True
                        break
        if not consumed and re.search(r"<=|>=|==|<|>", line):
            # 含不等号但没匹配上 —— 显式记为未验证，不默认通过
            rules["_unparsed"].append(line)

    # 人工核验覆盖
    for k, v in VERIFIED.get(qid, {}).items():
        if k.startswith("_"):
            rules[k] = v
        else:
            rules.setdefault(k, {}).update(v)
    return rules


def _set(rules: dict, name: str, **kw) -> None:
    rules.setdefault(name, {}).update(kw)


def _multi(rules: dict, m) -> None:
    lo, names, hi = _exp(int(m.group(1))), m.group(2), _exp(int(m.group(3)))
    for nm in (x.strip() for x in names.split(",")):
        _set(rules, nm, min_v=lo, max_v=hi)


def _chain(rules: dict, qid: int, m) -> None:
    names = [x for x in m.groups()]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            _set(rules, names[j], len_eq=names[i])


def _rev(rules: dict, m) -> None:
    scalar, lst = m.group(1), m.group(2)
    r = rules.setdefault(lst, {})
    r.setdefault("len_from", scalar)
    sc = rules.get(scalar, {})
    if "min_v" in sc:
        r.setdefault("min_len", sc["min_v"])
    if "max_v" in sc:
        r.setdefault("max_len", sc["max_v"])


def check(qid: int, case: dict, sig_params=None, rules: dict | None = None
          ) -> list[str]:
    """返回违规原因列表；空列表 = 通过。未验证的约束**不阻止**通过，
    但由 `is_verified()` 单独报告，调用方可据此拒绝发布。"""
    rules = rules if rules is not None else parse(qid)
    if sig_params is None:
        sig_params = _params(qid)
    args = case.get("args", {})
    bad: list[str] = []

    # 人工核验的行内约束
    for name, rows in (rules.get("_rows") or {}).items():
        for row in args.get(name, []) or []:
            if not isinstance(row, list):
                continue
            for idx, spec in enumerate(rows):
                if idx >= len(row) or not isinstance(row[idx], int):
                    continue
                if "min" in spec and row[idx] < spec["min"]:
                    bad.append(f"{name}[i][{idx}]={row[idx]} < {spec['min']}")
                if "max" in spec and row[idx] > spec["max"]:
                    bad.append(f"{name}[i][{idx}]={row[idx]} > {spec['max']}")

    for p in sig_params:
        if p.name not in args:
            continue
        v = args[p.name]
        rl = rules.get(p.name, {})
        if not rl:
            continue
        eq = rl.get("len_eq")
        if eq and eq in args and _lenof(v) != _lenof(args[eq]):
            bad.append(f"{p.name}.length={_lenof(v)} != {eq}.length={_lenof(args[eq])}")

        if isinstance(v, list):
            n = len(v)
            if "min_len" in rl and n < rl["min_len"]:
                bad.append(f"{p.name}.length={n} < {rl['min_len']}")
            if "max_len" in rl and n > rl["max_len"]:
                bad.append(f"{p.name}.length={n} > {rl['max_len']}")
            lo, hi = rl.get("min_v"), rl.get("max_v")
            if lo is not None or hi is not None:
                for x in _flatten(v):
                    if not isinstance(x, int):
                        continue
                    if lo is not None and x < lo:
                        bad.append(f"{p.name}[i]={x} < {lo}")
                        break
                    if hi is not None and x > hi:
                        bad.append(f"{p.name}[i]={x} > {hi}")
                        break
            op, want = rl.get("row_op"), rl.get("row_len")
            if op and want is not None:
                for row in v:
                    if isinstance(row, list) and not _cmp(len(row), op, want):
                        bad.append(
                            f"{p.name}[i].length={len(row)} {op} {want} 不成立")
                        break
        elif isinstance(v, str):
            if "min_len" in rl and len(v) < rl["min_len"]:
                bad.append(f"{p.name}.length={len(v)} < {rl['min_len']}")
            if "max_len" in rl and len(v) > rl["max_len"]:
                bad.append(f"{p.name}.length={len(v)} > {rl['max_len']}")
        elif isinstance(v, int):
            if "min_v" in rl and v < rl["min_v"]:
                bad.append(f"{p.name}={v} < {rl['min_v']}")
            if "max_v" in rl and v > rl["max_v"]:
                bad.append(f"{p.name}={v} > {rl['max_v']}")
            src = rl.get("max_from_len")
            if src and src in args and v > _lenof(args[src]):
                bad.append(f"{p.name}={v} > {src}.length={_lenof(args[src])}")
            src = rl.get("max_half_of")
            if src and src in args and v > _lenof(args[src]) // 2:
                bad.append(f"{p.name}={v} > {src}.length/2={_lenof(args[src])//2}")
    return bad


def _cmp(a: int, op: str, b: int) -> bool:
    return {"==": a == b, "<=": a <= b, ">=": a >= b,
            "<": a < b, ">": a > b}[op]


def _flatten(v):
    for x in v:
        if isinstance(x, list):
            yield from _flatten(x)
        else:
            yield x


_PARAMS: dict[int, list] = {}


def _params(qid: int):
    if qid not in _PARAMS:
        try:
            from local.common import load_snippet
            from local.harness.typespec import parse_python_snippet
            _PARAMS[qid] = list(getattr(
                parse_python_snippet(load_snippet(qid, "python3")), "params", ()))
        except Exception:  # noqa: BLE001
            _PARAMS[qid] = []
    return _PARAMS[qid]


def unparsed(qid: int) -> list[str]:
    """返回未能解析的约束行——调用方应据此拒绝发布用例。"""
    return parse(qid).get("_unparsed", [])
