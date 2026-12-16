# -*- coding: utf-8 -*-
"""紧凑判题器（C）v2：修正 int 数组类型、out 参数顺序、返回类型。"""
from __future__ import annotations

import json, re, subprocess, sys, tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from local.harness import dataio
from local.harness.typespec import parse_python_snippet, ListT, Int, Str, Bool, Float
from local.common import load_snippet

IMAGE = "local-judge:1"

HEADER = """#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <math.h>

static const char *__TOK[1 << 23]; static int __NTOK = 0, __POS = 0;
static void __initRd(const char *d) {
    char *buf = (char *) malloc(strlen(d) + 1);
    strcpy(buf, d);
    char *p = strtok(buf, " \\n\\r\\t");
    while (p && __NTOK < (1 << 23)) { __TOK[__NTOK++] = p; p = strtok(NULL, " \\n\\r\\t"); }
}
static const char *__nx(void) { return __TOK[__POS++]; }
static long long rdi(void) { return strtoll(__nx(), NULL, 10); }
static double rdf(void) { return strtod(__nx(), NULL); }
static int rdb(void) { return __nx()[0] == '1'; }
static char *rds(void) {
    const char *tok = __nx(); const char *c = strchr(tok, ':');
    const char *h = c + 1; size_t n = strlen(h) / 2;
    char *out = (char *) malloc(n + 1);
    for (size_t j = 0; j < n; j++) { char b[3] = { h[j*2], h[j*2+1], 0 }; out[j] = (char) strtol(b, NULL, 16); }
    out[n] = 0; return out;
}
"""


def c_sig(snippet: str):
    line = None
    for raw in snippet.splitlines():
        s = raw.strip()
        if "(" in s and ")" in s and not s.startswith("*") and not s.startswith("/"):
            line = s
            break
    if not line:
        raise ValueError("无法解析 C 签名")
    before = line.split("(", 1)[0].strip()
    m = re.match(r"(.+?)\s+(\w+)$", before)
    rtype, name = m.group(1).strip(), m.group(2)
    inner = line[line.index("(") + 1: line.rindex(")")]
    params = []
    for part in inner.split(","):
        part = part.strip()
        if not part:
            continue
        mm = re.match(r"(.+?)\s*\*?\s*(\w+)\s*$", part)
        if mm:
            params.append((part[:part.rfind(mm.group(2))].strip(), mm.group(2)))
    return rtype, name, params


def py_type(t) -> str:
    if isinstance(t, Int): return "int"
    if isinstance(t, Str): return "str"
    if isinstance(t, Bool): return "bool"
    if isinstance(t, Float): return "float"
    if isinstance(t, ListT):
        if isinstance(t.inner, Int): return "list_int"
        if isinstance(t.inner, Str): return "list_str"
        if isinstance(t.inner, ListT) and isinstance(t.inner.inner, Int): return "list_list_int"
        if isinstance(t.inner, ListT) and isinstance(t.inner.inner, Str): return "list_list_str"
    return "?"


def canon(v: Any) -> str:
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, int): return str(v)
    if isinstance(v, str): return v
    if isinstance(v, float): return repr(v)
    if isinstance(v, list): return "[" + ",".join(canon(x) for x in v) + "]"
    raise ValueError(f"无法序列化 {type(v)}")


def build(qid: int, code: str, cases: list, snippet: str) -> str:
    rtype, fname, cparams = c_sig(snippet)
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    py = {p.name: py_type(p.typ) for p in sig.params}
    encs = [dataio.encode(sig, [c]) for c in cases]
    lits = []
    for e in encs:
        ch = [e[i:i + 30000] for i in range(0, len(e), 30000)] or [""]
        lits.append("    " + "\n    ".join(f'"{x}"' for x in ch))
    parts = [HEADER, "static const char* __CASES[] = {\n", ",\n".join(lits), "\n};\n",
             "static const int __NCASE = %d;\n" % len(cases), code.rstrip() + "\n", "int main(){\n"]
    for ci in range(len(cases)):
        parts.append("    {\n        __NTOK = 0; __POS = 0; __initRd(__CASES[%d]);\n" % ci)
        args, seen = [], {}
        for typ, name in cparams:
            t = (typ or "").strip()
            if name in ("returnSize", "returnColumnSizes") and "*" in t:
                if name == "returnSize":
                    parts.append("        int _rs = 0;\n"); args.append("&_rs"); seen["rs"] = 1
                else:
                    parts.append("        int* _rcs = NULL;\n"); args.append("&_rcs"); seen["rcs"] = 1
                continue
            if name in py:
                k = py[name]
                if k == "int":
                    parts.append(f"        int _a_{name} = (int) rdi();\n"); args.append(f"_a_{name}")
                elif k == "bool":
                    parts.append(f"        int _a_{name} = rdb();\n"); args.append(f"_a_{name}")
                elif k == "str":
                    parts.append(f"        char* _a_{name} = rds();\n"); args.append(f"_a_{name}")
                elif k == "list_int":
                    parts.append(f"        int _n_{name} = (int) rdi();\n")
                    parts.append(f"        int* _v_{name} = (int*) malloc(sizeof(int) * (_n_{name} ? _n_{name} : 1));\n")
                    parts.append(f"        for (int _i = 0; _i < _n_{name}; _i++) _v_{name}[_i] = (int) rdi();\n")
                    args.append(f"_v_{name}"); seen[name] = "list"
                elif k == "list_str":
                    parts.append(f"        int _n_{name} = (int) rdi();\n")
                    parts.append(f"        char** _v_{name} = (char**) malloc(sizeof(char*) * (_n_{name} ? _n_{name} : 1));\n")
                    parts.append(f"        for (int _i = 0; _i < _n_{name}; _i++) _v_{name}[_i] = rds();\n")
                    args.append(f"_v_{name}"); seen[name] = "list"
                elif k == "list_list_str":
                    parts.append(f"        int _rn_{name} = (int) rdi();\n")
                    parts.append(f"        char*** _m_{name} = (char***) malloc(sizeof(char**) * (_rn_{name} ? _rn_{name} : 1));\n")
                    parts.append(f"        int* _cn_{name} = (int*) malloc(sizeof(int) * (_rn_{name} ? _rn_{name} : 1));\n")
                    parts.append(f"        for (int _i = 0; _i < _rn_{name}; _i++) {{ int _m = (int) rdi(); _cn_{name}[_i] = _m;\n")
                    parts.append(f"            _m_{name}[_i] = (char**) malloc(sizeof(char*) * (_m ? _m : 1));\n")
                    parts.append(f"            for (int _j = 0; _j < _m; _j++) _m_{name}[_i][_j] = rds(); }}\n")
                    args.append(f"_m_{name}"); seen[name] = "matrix"
                elif k == "list_list_int":
                    parts.append(f"        int _rn_{name} = (int) rdi();\n")
                    parts.append(f"        int** _m_{name} = (int**) malloc(sizeof(int*) * (_rn_{name} ? _rn_{name} : 1));\n")
                    parts.append(f"        int* _cn_{name} = (int*) malloc(sizeof(int) * (_rn_{name} ? _rn_{name} : 1));\n")
                    parts.append(f"        for (int _i = 0; _i < _rn_{name}; _i++) {{ int _m = (int) rdi(); _cn_{name}[_i] = _m;\n")
                    parts.append(f"            _m_{name}[_i] = (int*) malloc(sizeof(int) * (_m ? _m : 1));\n")
                    parts.append(f"            for (int _j = 0; _j < _m; _j++) _m_{name}[_i][_j] = (int) rdi(); }}\n")
                    args.append(f"_m_{name}"); seen[name] = "matrix"
                else:
                    raise ValueError(f"不支持 Python 类型 {k}")
                continue
            if name.endswith("ColSize"):
                base = name[:-7]
                parts.append(f"        int* _c_{base} = _cn_{base};\n"); args.append(f"_c_{base}")
                continue
            if name.endswith("Size"):
                base = name[:-4]
                if seen.get(base) == "matrix":
                    parts.append(f"        int _s_{base} = _rn_{base};\n"); args.append(f"_s_{base}")
                else:
                    parts.append(f"        int _s2_{base} = _n_{base};\n"); args.append(f"_s2_{base}")
                continue
            raise ValueError(f"无法映射 C 参数 {name}")
        rt = rtype.replace("const ", "").strip()
        if rt in ("int", "long long"):
            parts.append(f"        {rt} _got = {fname}({', '.join(args)});\n")
            parts.append(f'        printf("%lld\\n", (long long) _got);\n')
        elif rt == "bool":
            parts.append(f"        bool _got = {fname}({', '.join(args)});\n")
            parts.append('        printf("%s\\n", _got ? "true" : "false");\n')
        elif rt == "int*":
            parts.append(f"        int* _got = {fname}({', '.join(args)});\n")
            parts.append('        printf("[");\n        for (int _i = 0; _i < _rs; _i++) { if (_i) printf(","); printf("%d", _got[_i]); }\n        printf("]\\n");\n')
        elif rt == "char":
            parts.append(f"        char _got = {fname}({', '.join(args)});\n")
            parts.append('        printf("%c\\n", _got);\n')
        elif rt == "char*":
            parts.append(f"        char* _got = {fname}({', '.join(args)});\n")
            parts.append('        printf("%s\\n", _got ? _got : "");\n')
        elif rt == "int**":
            parts.append(f"        int** _got = {fname}({', '.join(args)});\n")
            parts.append('        printf("[");\n')
            parts.append('        for (int _i = 0; _i < _rs; _i++) { if (_i) printf(","); printf("[");\n')
            parts.append('          for (int _j = 0; _j < _rcs[_i]; _j++) { if (_j) printf(","); printf("%d", _got[_i][_j]); } printf("]"); }\n')
            parts.append('        printf("]\\n");\n')
        else:
            raise ValueError(f"不支持 C 返回类型 {rt}")
        parts.append("    }\n")
    parts.append("    return 0;\n}\n")
    return "".join(parts)


def judge(qid: int, code: str, timeout: int = 900) -> dict:
    cases = json.loads((ROOT / f"local/testcases/{qid}/cases.json").read_text(encoding="utf-8"))
    snippet = json.loads((ROOT / f"MCIBench-test/metadata/templates/snippets/{qid}/C.json").read_text(encoding="utf-8"))
    src = build(qid, code, cases, snippet)
    with tempfile.TemporaryDirectory() as td:
        Path(td, "m.c").write_text(src, encoding="utf-8")
        r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--pids-limit", "128", "--memory", "6g", "-v", f"{td}:/w", IMAGE,
                            "/bin/sh", "-c", "cd /w && gcc -O1 -std=gnu11 -o m m.c -lm 2>&1 | head -20 && ./m"],
                           capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if r.returncode in (125, 126, 137):
        raise RuntimeError(f"compact judge infrastructure failure: {r.returncode}")
    out = (r.stdout or "").strip().splitlines()
    if r.returncode != 0:
        return {"status": "CompileOrRunError", "detail": (r.stdout or r.stderr or "")[:250]}
    exp = [canon(c["expected"]) for c in cases]
    if len(out) != len(exp):
        return {"status": "OutputCountMismatch", "got": len(out), "exp": len(exp)}
    for i, (a, b) in enumerate(zip(out, exp)):
        if a != b:
            return {"status": "WrongAnswer", "case": i, "got": a[:100], "exp": b[:100]}
    return {"status": "Accepted", "n": len(exp)}
