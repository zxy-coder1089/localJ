# -*- coding: utf-8 -*-
"""TypeSpec: the small type system shared by harness renderers.

Source of truth is the Python3 snippet signature (always has type hints in
FT_test). Other languages use their own entry-point names but the same types.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


class Type:
    pass


class UnsupportedProblemError(ValueError):
    """The problem's shape is outside what this harness can judge.

    Subclasses ValueError so existing `except ValueError` callers keep working.
    Raised instead of letting an unsupported signature degrade into a generic
    render failure, which used to surface as a plain "Compile Error" -- i.e.
    blamed on the submission rather than on the harness.
    """


class Int(Type):
    pass


# Every target language renders Python `int` as a 32-bit C-style int (C, C++,
# Java, C#, Rust, Go's int on the judge image). A case value outside this range
# cannot be represented: the driver either fails to compile or silently
# truncates, which judges the *corpus* rather than the submission. Cases whose
# values fall outside the range are therefore invalid and must be dropped.
INT32_MIN = -(2 ** 31)
INT32_MAX = 2 ** 31 - 1


class Float(Type):
    pass


class Str(Type):
    pass


class Bool(Type):
    pass


@dataclass(frozen=True)
class ListT(Type):
    inner: Type


@dataclass(frozen=True)
class Param:
    name: str
    typ: Type


@dataclass(frozen=True)
class PlainSig:
    """Single-method problem signature (96/100 of FT_test)."""
    class_name: str
    method_name: str
    params: tuple[Param, ...]
    ret: Type


@dataclass(frozen=True)
class DesignSig:
    """Stateful class problem: constructor + methods (4/100 of FT_test)."""
    class_name: str
    methods: tuple[tuple[str, tuple[Param, ...], Type], ...]  # (name, params, ret)


_PY_TYPE_RE = re.compile(r"^(?:Optional\[)?(\w+|\w+\[[^]]*\])(?:\])?$")


def parse_py_type(text: str) -> Type | None:
    t = text.strip()
    if t == "None":
        return None  # void-returning methods
    m = re.fullmatch(r"Optional\[(.+)\]", t)
    if m:
        return parse_py_type(m.group(1))  # nullability has no harness impact here
    if t == "int":
        return Int()
    if t == "float":
        return Float()
    if t == "str":
        return Str()
    if t == "bool":
        return Bool()
    m = re.fullmatch(r"List\[(.+)\]", t)
    if m:
        return ListT(parse_py_type(m.group(1)))
    raise UnsupportedProblemError(
        f"unsupported Python type {text!r}: the harness handles "
        f"int/float/str/bool/List[...]/Optional[...] only. Tree, linked-list, "
        f"dict, set and tuple problems need a serializer that does not exist yet.")


def _split_top_level(s: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in s:
        if ch in "[({":
            depth += 1
            cur.append(ch)
        elif ch in "])}":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur).strip())
    return parts


def parse_python_snippet(code: str) -> PlainSig | DesignSig:
    """Parse the Python3 snippet into a signature."""
    ctor = re.search(r"def __init__\(self(?:,\s*(.*?))?\)", code, re.S)
    if ctor:
        # Design problem: __init__ + methods.
        methods: list[tuple[str, tuple[Param, ...], Type]] = []
        m = re.search(r"class (\w+)", code)
        class_name = m.group(1) if m else "Solution"
        for mm in re.finditer(
            r"def\s+(\w+)\s*\(self(?:\s*,\s*(.*?))?\)(?:\s*->\s*([^:]+))?:", code, re.S
        ):
            name, args, ret = mm.group(1), (mm.group(2) or "").strip(), mm.group(3)
            params: list[Param] = []
            for part in _split_top_level(args):
                if not part:
                    continue
                am = re.match(r"^(\w+)\s*:\s*(.+)$", part)
                if not am:
                    raise ValueError(f"cannot parse param {part!r} in {code[:80]}")
                params.append(Param(am.group(1), parse_py_type(am.group(2))))
            methods.append((name, tuple(params), parse_py_type(ret) if ret else None))
        return DesignSig(class_name, tuple(methods))

    m = re.search(
        r"class (\w+).*?def\s+(\w+)\s*\(self(?:\s*,\s*(.*?))?\)\s*->\s*([^:]+):", code, re.S
    )
    if not m:
        raise ValueError(f"cannot parse Python snippet: {code[:120]}")
    class_name, method_name, args, ret = m.groups()
    params: list[Param] = []
    for part in _split_top_level((args or "").strip()):
        if not part:
            continue
        am = re.match(r"^(\w+)\s*:\s*(.+)$", part)
        if not am:
            raise ValueError(f"cannot parse param {part!r} in {code[:80]}")
        params.append(Param(am.group(1), parse_py_type(am.group(2))))
    return PlainSig(class_name, method_name, tuple(params), parse_py_type(ret.strip()))


def _unrepresentable(typ: Type, value) -> bool:
    """True if `value` cannot be represented for a position of type `typ`.

    Only int32 overflow is detected. Type mismatches are deliberately NOT
    flagged: the corpus stores values parsed generically from the dataset, and
    re-validating their declared types would drop legitimate cases.
    """
    if isinstance(typ, Int):
        return (isinstance(value, int) and not isinstance(value, bool)
                and not (INT32_MIN <= value <= INT32_MAX))
    if isinstance(typ, ListT):
        if isinstance(value, list):
            return any(_unrepresentable(typ.inner, v) for v in value)
        return False
    return False


def unrepresentable_in_case(sig: "PlainSig | DesignSig", case: dict) -> list[str]:
    """Names of case values no target language can represent (int32 overflow).

    Empty list means the case is safe to render in all 8 languages.
    """
    bad: list[str] = []
    if isinstance(sig, DesignSig):
        method_map = {name: (params, ret) for name, params, ret in sig.methods}
        ops = case.get("ops") or []
        args = case.get("args") or []
        expected = case.get("expected") or []
        for i, op in enumerate(ops):
            params, ret = method_map.get(op, ((), None))
            vals = args[i] if i < len(args) else []
            for p, v in zip(params, vals):
                if _unrepresentable(p.typ, v):
                    bad.append(f"{op}({p.name})")
            if ret is not None and i < len(expected) and _unrepresentable(ret, expected[i]):
                bad.append(f"{op}->return")
        return bad

    args = case.get("args") or {}
    for p in sig.params:
        if p.name in args and _unrepresentable(p.typ, args[p.name]):
            bad.append(f"arg {p.name}")
    if "expected" in case and _unrepresentable(sig.ret, case["expected"]):
        bad.append("expected")
    return bad


def drop_unrepresentable(sig: "PlainSig | DesignSig",
                         cases: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split `cases` into (kept, dropped) by int32 representability.

    Dropped entries are ``{"index": i, "fields": [...]}`` with `index` referring
    to the input list. Used both when building the corpus (so invalid cases never
    enter it) and when judging (so a stale corpus cannot blame the submission for
    a driver that cannot compile).
    """
    kept: list[dict] = []
    dropped: list[dict] = []
    for i, case in enumerate(cases):
        bad = unrepresentable_in_case(sig, case)
        if bad:
            dropped.append({"index": i, "fields": bad})
        else:
            kept.append(case)
    return kept, dropped
