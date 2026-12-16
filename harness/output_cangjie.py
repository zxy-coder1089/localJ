"""Cangjie (仓颉) input-only driver with a generated, type-directed JSON encoder.

Same contract as the other output adapters: the sandbox never sees expected
values or verdict logic -- it prints one `MCIBENCH_OUTPUT_V1` envelope per case
and the host (output_protocol.OutputVerifier) decides Accepted.

Two Cangjie-specific constraints shape this file:

* There is no reflection-based JSON encoder in the stdlib, so the encoder is
  generated from the *declared* return type of the snippet (e.g.
  `ArrayList<ArrayList<Int64>>`) and emitted as a chain of monomorphic
  functions. `Float64.toString()` renders 6 decimal places; that is inside the
  host's 1e-6 float tolerance for the corpus' float problems (q1227, q3194).
* A bare `{ ... }` block inside a function body parses as a lambda, so cases are
  emitted as flat statements with per-case unique names instead of scopes.
"""
from __future__ import annotations

import json
import re

from local.harness.typespec import DesignSig, ListT, PlainSig, UnsupportedProblemError

_LEAF = {"Int64", "Float64", "String", "Bool", "Rune", "Int32", "Int8", "Int16"}


def _cj_type(t) -> str:
    """TypeSpec -> Cangjie type, used only when the snippet has no declared type."""
    if isinstance(t, ListT):
        return f"ArrayList<{_cj_type(t.inner)}>"
    return {
        "Int": "Int64", "Str": "String", "Bool": "Bool", "Float": "Float64",
    }[type(t).__name__]


def _cangjie_id(ty: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", ty).strip("_")


def _cj_esc_src(s: str) -> str:
    """Escape a Python string into a Cangjie double-quoted literal."""
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20:
            out.append("\\u%04x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


_INT_HELPERS = '''
func _mciInts(s: String): Array<Int64> {
    if (s.size == 0) {
        return Array<Int64>(0, repeat: 0)
    }
    let parts = s.split(",")
    let out = Array<Int64>(parts.size, repeat: 0)
    var i: Int64 = 0
    while (i < parts.size) {
        out[i] = Int64.parse(parts[i])
        i += 1
    }
    return out
}

func _mciInts2(s: String): Array<Array<Int64>> {
    let rows = s.split(";")
    let out = Array<Array<Int64>>(rows.size, repeat: Array<Int64>(0, repeat: 0))
    var i: Int64 = 0
    while (i < rows.size) {
        out[i] = _mciInts(rows[i])
        i += 1
    }
    return out
}

func _mciIntsList(s: String): ArrayList<Int64> {
    return ArrayList<Int64>(_mciInts(s))
}

func _mciInts2List(s: String): ArrayList<ArrayList<Int64>> {
    let out = ArrayList<ArrayList<Int64>>()
    for (row in _mciInts2(s)) {
        out.add(ArrayList<Int64>(row))
    }
    return out
}

func _mciStrs(s: String): Array<String> {
    if (s.size == 0) {
        return Array<String>(0, repeat: "")
    }
    return s.split("|")
}

func _mciStrsList(s: String): ArrayList<String> {
    return ArrayList<String>(_mciStrs(s))
}
'''

# 一维数组字面量 cjc 还能扛；嵌套数组（每个内层都是独立字面量）在 8 KB
# 左右就会把编译时间推到 120 s 预算之外（q3386：8.8–14.1 KB 的 4 个用例
# 让 driver 编译超过 240 s）。两个阈值分开。
_INT_EMBED_LIMIT = 32768
# 嵌套字面量的代价是"每个内层数组一次类型推导"，与总量而非单值大小相关：
# q3243 有 35 个用例、每个都 <8 KB，全部内联后 cjc 仍然跑不完 120 s。
# 实测把阈值降到 1 KB 后同样的题 2–5 s 编完。
_INT_EMBED_LIMIT_NESTED = 1024
_STR_EMBED_LIMIT = 8192
_STR_SEP = "|"

_INT_CONTAINERS = {
    "Array<Int64>": ("_mciInts", 1),
    "ArrayList<Int64>": ("_mciIntsList", 1),
    "Array<Array<Int64>>": ("_mciInts2", 2),
    "ArrayList<ArrayList<Int64>>": ("_mciInts2List", 2),
}

# 字符串数组同理：q2781 有 95,060 个 forbidden 词，字面量驱动 1.92 MB，
# cjc 直接超时；压成 "a|b|c" 一个字符串后 1.4 MB、2.5 s 编完。
_STR_CONTAINERS = {
    "Array<String>": ("_mciStrs", 1),
    "ArrayList<String>": ("_mciStrsList", 1),
}


def _encode_ints(v, dim: int) -> str:
    if dim == 1:
        return ",".join(str(int(x)) for x in v)
    return ";".join(",".join(str(int(x)) for x in row) for row in v)


def _strs_encodable(v) -> bool:
    # 分隔符/空串会造成歧义，遇到就退回字面量，宁慢勿错。
    return all(isinstance(s, str) and s and _STR_SEP not in s and "\n" not in s for s in v)


def _cj_val(v, ty: str) -> str:
    """Render a value; oversized int containers go through a compact string.

    cjc needs minutes and gigabytes to compile a multi-megabyte array literal
    (q3169: 72221 pairs, 1.6 MB source, >10 min). The same data as
    "a,b,c;d,e" plus a 30-line parser compiles in seconds.
    """
    ty = ty.strip()
    if isinstance(v, list):
        spec = _INT_CONTAINERS.get(ty)
        if spec is not None:
            literal = _cj_literal(v, ty)
            name, dim = spec
            limit = _INT_EMBED_LIMIT_NESTED if dim == 2 else _INT_EMBED_LIMIT
            if len(literal) > limit:
                return f"{name}({json.dumps(_encode_ints(v, dim))})"
            return literal
        sspec = _STR_CONTAINERS.get(ty)
        if sspec is not None and _strs_encodable(v):
            literal = _cj_literal(v, ty)
            if len(literal) > _STR_EMBED_LIMIT:
                name, _dim = sspec
                return f"{name}({json.dumps(_STR_SEP.join(v))})"
            return literal
    return _cj_literal(v, ty)

def _cj_literal(v, ty: str) -> str:
    """Render a Python value as a literal of the given Cangjie type."""
    ty = ty.strip()
    if ty.startswith("ArrayList<"):
        inner = ty[len("ArrayList<"):-1]
        return f"ArrayList<{inner}>([" + ", ".join(_cj_val(x, inner) for x in v) + "])"
    if ty.startswith("Array<"):
        inner = ty[len("Array<"):-1]
        return "[" + ", ".join(_cj_val(x, inner) for x in v) + "]"
    if ty in ("String",):
        return f'"{_cj_esc_src(v)}"'
    if ty in ("Bool",):
        return "true" if v else "false"
    if ty in ("Rune",):
        # Cangjie has no Rune literal: 'B' is a String and r'B' does not exist.
        # Rune(<codepoint>) is the only constructor (verified: Rune(66) == 'B').
        if not isinstance(v, str) or len(v) != 1:
            raise UnsupportedProblemError(f"rune value {v!r} is not a single character")
        return f"Rune({ord(v)})"
    if ty in ("Float64", "Float32"):
        return repr(float(v))
    if ty in ("Int64", "Int32", "Int16", "Int8", "UInt64", "UInt32"):
        return str(int(v))
    raise UnsupportedProblemError(f"cannot render Cangjie literal of type {ty!r}")


_ESC_HELPER = '''
func _mci_esc(s: String): String {
    return s.replace("\\\\", "\\\\\\\\")
        .replace("\\"", "\\\\\\"")
        .replace("\\n", "\\\\n")
        .replace("\\r", "\\\\r")
        .replace("\\t", "\\\\t")
}
'''


def _cj_serializer(ty: str, out: list[str], seen: set[str]) -> str:
    """Register (once) and return the encoder function name for a Cangjie type."""
    ty = ty.strip()
    fid = _cangjie_id(ty)
    fn = f"_mci_ser_{fid}"
    if fid in seen:
        return fn
    if ty.startswith("ArrayList<") or ty.startswith("Array<"):
        inner = ty[ty.index("<") + 1:-1]
        inner_fn = _cj_serializer(inner, out, seen)
        out.append(
            f"func {fn}(v: {ty}): String {{\n"
            "    var sb = StringBuilder()\n"
            '    sb.append("[")\n'
            "    var i: Int64 = 0\n"
            "    while (i < v.size) {\n"
            '        if (i > 0) { sb.append(",") }\n'
            f"        sb.append({inner_fn}(v[i]))\n"
            "        i += 1\n"
            "    }\n"
            '    sb.append("]")\n'
            "    return sb.toString()\n"
            "}\n")
    elif ty == "String":
        out.append(f'func {fn}(v: String): String {{\n    return "\\"" + _mci_esc(v) + "\\""\n}}\n')
    elif ty == "Rune":
        out.append(f'func {fn}(v: Rune): String {{\n    return "\\"" + _mci_esc(v.toString()) + "\\""\n}}\n')
    elif ty in ("Int64", "Int32", "Int16", "Int8", "UInt64", "UInt32", "Float64", "Float32", "Bool"):
        out.append(f"func {fn}(v: {ty}): String {{\n    return v.toString()\n}}\n")
    else:
        raise UnsupportedProblemError(f"no Cangjie JSON encoder for type {ty!r}")
    seen.add(fid)
    return fn


def _cj_param_types(text: str) -> list[str]:
    """Split a Cangjie parameter list into its declared types."""
    out, depth, cur = [], 0, ""
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return [p.rsplit(":", 1)[1].strip() for p in out if ":" in p]


def _design_decl_types(qid: int):
    """(constructor param types, {method: (param types, return type)}) from the snippet."""
    from local.common import load_snippet
    code = load_snippet(qid, "cangjie")
    m = re.search(r"init\s*\(([^)]*)\)", code)
    ctor = _cj_param_types(m.group(1)) if m else []
    funcs = {}
    for mm in re.finditer(r"func\s+(\w+)\s*\(([^)]*)\)\s*:\s*([^\{\n]+)\{", code):
        funcs[mm.group(1)] = (_cj_param_types(mm.group(2)), mm.group(3).strip())
    return ctor, funcs


def _emit_value(i: int, op: int, expr: str) -> str:
    prefix = json.dumps(f'MCIBENCH_OUTPUT_V1 {{"case":{i},"op":{op},"value":')
    return f"    println({prefix} + {expr} + {json.dumps('}')})\n"


def _emit_null(i: int, op: int) -> str:
    prefix = json.dumps(f'MCIBENCH_OUTPUT_V1 {{"case":{i},"op":{op},"value":null')
    return f"    println({prefix} + {json.dumps('}')})\n"


def _arg_decls(values, types, tag: str, i: int):
    decls, names = [], []
    for k, v in enumerate(values):
        ty = types[k] if k < len(types) else None
        if ty is None:
            raise UnsupportedProblemError(f"missing declared Cangjie type for arg {k}")
        nm = f"{tag}{k}_{i}"
        decls.append(f"    let {nm}: {ty} = {_cj_val(v, ty)}\n")
        names.append(nm)
    return "".join(decls), names


def _render_design(sig, inputs, qid, encoders, parts) -> None:
    ctor_types, funcs = _design_decl_types(qid)
    methods = {name: (params, ret) for name, params, ret in sig.methods}
    seen: set[str] = set()
    for i, case in enumerate(inputs):
        parts.append(f"    // case {i}\n")
        var = f"_obj_{i}"
        for j, (opname, values) in enumerate(zip(case["ops"], case["args"])):
            if opname == sig.class_name:
                decls, names = _arg_decls(values, ctor_types, f"_c{j}_", i)
                parts.append(decls)
                parts.append(f"    var {var} = {sig.class_name}({', '.join(names)})\n")
                parts.append(_emit_null(i, j))
                continue
            params, ret = methods[opname]
            ptypes, rtype = funcs.get(opname, ([], ""))
            if len(ptypes) != len(values):
                ptypes = [_cj_type(p.typ) for p in params]
            decls, names = _arg_decls(values, ptypes, f"_a{j}_", i)
            parts.append(decls)
            call = f"{var}.{opname}({', '.join(names)})"
            if ret is None:
                parts.append(f"    {call}\n")
                parts.append(_emit_null(i, j))
            else:
                fn = _cj_serializer(rtype or _cj_type(ret), encoders, seen)
                parts.append(f"    let _r_{i}_{j} = {call}\n")
                parts.append(_emit_value(i, j, f"{fn}(_r_{i}_{j})"))


def _hoist_imports(code: str):
    """Cangjie requires every import before any declaration; a submission that
    carries its own import must be moved to the top, otherwise the compiler says
    'expected declaration, found keyword import'."""
    imports, body = [], []
    for line in code.splitlines():
        if line.strip().startswith('import '):
            imports.append(line.strip())
        else:
            body.append(line)
    return list(dict.fromkeys(imports)), '\n'.join(body)


def render_cangjie_output(sig, entry, inputs, user_code, qid=None) -> str:
    encoders: list[str] = []
    extra_imports, user_code = _hoist_imports(user_code)
    imports = ["import std.collection.*", "import std.convert.*"] + [i for i in extra_imports
                                            if i not in ("import std.collection.*", "import std.convert.*")]
    head = ["\n".join(imports) + "\n\n"]
    if isinstance(sig, DesignSig):
        if qid is None:
            raise UnsupportedProblemError("Cangjie design drivers need the problem id")
        parts: list[str] = []
        _render_design(sig, inputs, qid, encoders, parts)
        body = ["\n".join([_ESC_HELPER, _INT_HELPERS, *encoders, ""]), user_code.rstrip() + "\n",
                "main(args: Array<String>): Int64 {\n", *parts, "    return 0\n}\n"]
        return "".join(head + body)
    if not isinstance(sig, PlainSig):
        raise UnsupportedProblemError("Cangjie output driver needs a plain signature")
    if sig.ret is None:
        raise UnsupportedProblemError("void plain output requires a mutation contract")
    ret_ty = (entry.get("ret_type") or "").strip() or _cj_type(sig.ret)
    ptypes = entry.get("param_types") or []
    ser_fn = _cj_serializer(ret_ty, encoders, set())
    parts = ["\n".join([_ESC_HELPER, _INT_HELPERS, *encoders, ""]), user_code.rstrip() + "\n",
             "main(args: Array<String>): Int64 {\n"]
    for i, case in enumerate(inputs):
        decls, args = [], []
        for j, p in enumerate(sig.params):
            ty = (ptypes[j] if j < len(ptypes) else "").strip() or _cj_type(p.typ)
            name = f"_a{j}_{i}"
            decls.append(f"    let {name}: {ty} = {_cj_val(case['args'][p.name], ty)}")
            args.append(name)
        parts.append(f"    // case {i}\n")
        parts.append("\n".join(decls) + "\n")
        parts.append(f"    let _sol_{i} = Solution()\n")
        parts.append(f"    let _got_{i} = _sol_{i}.{entry['method_name']}({', '.join(args)})\n")
        parts.append(_emit_value(i, 0, f"{ser_fn}(_got_{i})"))
    parts.append("    return 0\n}\n")
    return "".join(head + parts)
