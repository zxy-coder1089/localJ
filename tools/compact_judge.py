# -*- coding: utf-8 -*-
"""紧凑判题器 v2：每条用例独立编码 + 独立 reader，避免读取位置漂移。"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from local.harness import dataio
from local.harness.typespec import parse_python_snippet
from local.common import load_snippet

IMAGE = "local-judge:1"

HEAD = """#include <vector>
#include <string>
#include <sstream>
#include <iostream>
#include <algorithm>
using namespace std;

struct _Rd {
    std::vector<std::string> t; size_t p = 0;
    _Rd(const char* d) { std::istringstream _is(d); std::string _s;
                         while (_is >> _s) t.push_back(_s); }
    const std::string& nx() { return t[p++]; }
    long long i() { return std::stoll(nx()); }
    double f() { return std::stod(nx()); }
    bool b() { return nx() == "1"; }
    std::string s() {
        const std::string& tok = nx(); size_t k = tok.find(':');
        std::string h = tok.substr(k + 1), out;
        for (size_t j = 0; j + 1 < h.size(); j += 2)
            out += (char)std::stoi(h.substr(j, 2), nullptr, 16);
        return out;
    }
    std::vector<long long> il() { long long n = i(); std::vector<long long> a;
        for (long long j = 0; j < n; j++) a.push_back(i()); return a; }
    std::vector<std::string> sl() { long long n = i(); std::vector<std::string> a;
        for (long long j = 0; j < n; j++) a.push_back(s()); return a; }
    std::vector<std::vector<long long> > ml() { long long n = i();
        std::vector<std::vector<long long> > a;
        for (long long j = 0; j < n; j++) a.push_back(il()); return a; }
};
"""


def cpp_sig(snippet: str):
    line = None
    for raw in snippet.splitlines():
        s = raw.strip()
        if not s or s.startswith("class") or s.startswith("public") or s.startswith("};"):
            continue
        if "(" in s and ")" in s:
            line = s
            break
    if not line:
        raise ValueError("无法解析 C++ 签名")
    before = line.split("(", 1)[0].strip()
    m0 = re.match(r"(.+?)\s+(\w+)$", before)
    rtype, mname = m0.group(1).strip(), m0.group(2)
    inner = line[line.index("(") + 1: line.rindex(")")]
    params = []
    for part in inner.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"(.+?)\s*&?\s*(\w+)\s*$", part)
        if m:
            params.append((m.group(1).strip(), m.group(2)))
    return rtype, mname, params


def dec(t: str, i: int):
    t0 = t.replace("const ", "").strip()
    table = {
        "int": [f"    int _a{i} = (int) rd.i();"],
        "long long": [f"    long long _a{i} = rd.i();"],
        "bool": [f"    bool _a{i} = rd.b();"],
        "double": [f"    double _a{i} = rd.f();"],
        "string": [f"    string _a{i} = rd.s();"],
        "vector<int>": [f"    auto _v{i} = rd.il(); vector<int> _a{i}(_v{i}.begin(), _v{i}.end());"],
        "vector<string>": [f"    vector<string> _a{i} = rd.sl();"],
        "vector<vector<int>>": [f"    auto _m{i} = rd.ml(); vector<vector<int>> _a{i};",
                                f"    for (auto& _r : _m{i}) {{ vector<int> _t(_r.begin(), _r.end()); _a{i}.push_back(_t); }}"],
        "vector<vector<string>>": [f"    auto _m{i} = rd.sl(); vector<vector<string>> _a{i};"],
    }
    if t0 not in table:
        raise ValueError(f"不支持参数类型 {t0}")
    return table[t0]


def ser(rtype: str):
    r = rtype.replace("const ", "").strip()
    if r in ("int", "long long"):
        return ['    cout << _got << "\\n";']
    if r == "bool":
        return ['    cout << (_got ? "true" : "false") << "\\n";']
    if r == "string":
        return ['    cout << _got << "\\n";']
    if r in ("vector<int>", "vector<string>"):
        return ['    cout << "[";',
                '    for (size_t _k = 0; _k < _got.size(); _k++) { if (_k) cout << ","; cout << _got[_k]; }',
                '    cout << "]\\n";']
    if r == "vector<vector<int>>":
        return ['    cout << "[";',
                '    for (size_t _i = 0; _i < _got.size(); _i++) { if (_i) cout << ","; cout << "[";',
                '      for (size_t _k = 0; _k < _got[_i].size(); _k++) { if (_k) cout << ","; cout << _got[_i][_k]; }',
                '      cout << "]"; }',
                '    cout << "]\\n";']
    raise ValueError(f"不支持返回类型 {r}")


def canon(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return v
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, list):
        return "[" + ",".join(canon(x) for x in v) + "]"
    raise ValueError(f"无法序列化 {type(v)}")


def build(qid: int, code: str, cases: list, snippet: str) -> str:
    rtype, mname, params = cpp_sig(snippet)
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    encs = [dataio.encode(sig, [c]) for c in cases]
    lit = []
    for e in encs:
        chunks = [e[i:i + 30000] for i in range(0, len(e), 30000)] or [""]
        lit.append("    " + "\n    ".join(f'"{c}"' for c in chunks))
    parts = [HEAD, "static const char* __CASES[] = {\n", ",\n".join(lit), "\n};\n",
             "static const int __NCASE = %d;\n" % len(cases),
             code.rstrip() + "\n", "int main(){\n    Solution _sol;\n    for (int _ci = 0; _ci < __NCASE; _ci++) {\n        _Rd rd(__CASES[_ci]);\n"]
    for i, (t, _n) in enumerate(params):
        parts.extend("    " + x.strip() + "\n" for x in dec(t, i))
    args = ", ".join(f"_a{i}" for i in range(len(params)))
    parts.append(f"        auto _got = _sol.{mname}({args});\n")
    parts.extend("    " + x.strip() + "\n" for x in ser(rtype))
    parts.append("    }\n    return 0;\n}\n")
    return "".join(parts)


def judge(qid: int, code: str, timeout: int = 900) -> dict:
    cases = json.loads((ROOT / f"local/testcases/{qid}/cases.json").read_text(encoding="utf-8"))
    snippet = json.loads((ROOT / f"MCIBench-test/metadata/templates/snippets/{qid}/C++.json").read_text(encoding="utf-8"))
    src = build(qid, code, cases, snippet)
    with tempfile.TemporaryDirectory() as td:
        Path(td, "m.cpp").write_text(src, encoding="utf-8")
        r = subprocess.run(["docker", "run", "--rm", "--network", "none", "--pids-limit", "128", "--memory", "6g", "-v", f"{td}:/w", IMAGE,
                            "/bin/sh", "-c", "cd /w && g++ -O1 -std=c++17 -o m m.cpp 2>&1 | head -20 && ./m"],
                           capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if r.returncode in (125, 126, 137):
        raise RuntimeError(f"compact judge infrastructure failure: {r.returncode}")
    out = (r.stdout or "").strip().splitlines()
    if r.returncode != 0:
        return {"status": "CompileOrRunError", "detail": (r.stdout or r.stderr or "")[:300]}
    exp = [canon(c["expected"]) for c in cases]
    if len(out) != len(exp):
        return {"status": "OutputCountMismatch", "got": len(out), "exp": len(exp)}
    for i, (a, b) in enumerate(zip(out, exp)):
        if a != b:
            return {"status": "WrongAnswer", "case": i, "got": a[:100], "exp": b[:100]}
    return {"status": "Accepted", "n": len(exp)}


if __name__ == "__main__":
    import sqlite3
    qid = int(sys.argv[1])
    con = sqlite3.connect("file:" + str(ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db") + "?mode=ro", uri=True)
    row = con.execute('SELECT code FROM "references" WHERE qid=? AND language="C++" LIMIT 1', (qid,)).fetchone()
    print(judge(qid, row[0]))
