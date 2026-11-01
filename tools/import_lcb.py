# -*- coding: utf-8 -*-
"""把通过自验的 LCB 题导入本地题库。

与扩面发布的区别：
  * 证据类型是 official_test_suite（官方测试），不是 72 槽位准入；
  * 不做约束闸门（我们的解析器会把题面散文误读成规则，官方用例本身合法），
    但把"未解析句子/被忽略的违规"完整记录进发布记录，便于事后审计。
"""
from __future__ import annotations

import argparse
import ast, base64, csv, hashlib, json, pickle, sqlite3, sys, zlib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.gen_testcases import constraints
from local.gen_testcases.corpus_io import publish_cases

SNIP = ROOT / "MCIBench-test/metadata/templates/snippets"
LDB = ROOT / "local/dashboard/packages/server/data/local.db"
TC = ROOT / "local/testcases"


def decode(raw):
    if not isinstance(raw, str):
        return raw or []
    try:
        return json.loads(raw)
    except Exception:
        return json.loads(pickle.loads(zlib.decompress(base64.b64decode(raw.encode("utf-8")))))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{LDB}?mode=ro", uri=True)
    slug2qid = {s: q for q, s in con.execute("SELECT qid, slug FROM problems WHERE slug IS NOT NULL")}

    rows = []
    for f in sorted((ROOT / "tmp/lcb").glob("test*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    lc = {slug2qid[p["question_title"].strip().lower()]: p for p in rows if p.get("platform") == "leetcode"}

    ok = [r for r in csv.DictReader((ROOT / "local/results/lcb_reference_validation.csv").open(encoding="utf-8-sig"))
          if r["status"] == "Accepted"]

    planned = []
    for r in ok:
        qid = int(r["qid"])
        p = lc[qid]
        src = json.loads((SNIP / str(qid) / "Python3.json").read_text(encoding="utf-8"))
        fn = [n for n in ast.walk(ast.parse(src + "pass")) if isinstance(n, ast.FunctionDef)][0]
        params = [a.arg for a in fn.args.args if a.arg != "self"]
        cases = []
        for t in [c for c in decode(p.get("private_test_cases")) if c.get("testtype") == "functional"]:
            parts = [x for x in str(t["input"]).split("\n") if x.strip()]
            try:
                vals = [json.loads(x) for x in parts]
                exp = json.loads(t["output"]) if isinstance(t["output"], str) else t["output"]
            except Exception:
                continue
            if len(vals) == len(params):
                cases.append({"args": dict(zip(params, vals)), "expected": exp})
        if cases:
            planned.append((qid, p, cases, params))

    print(f"计划导入 {len(planned)} 题")
    if not args.apply:
        print("（预演；加 --apply 才写入）")
        return

    wrote = 0
    for qid, p, cases, params in planned:
        path = TC / str(qid) / "cases.json"
        old = path.read_bytes() if path.exists() else None
        meta = {
            "source": "LiveCodeBench v6 (official tests)",
            "n_cases": len(cases),
            "expected_validation": {"protocol": 1, "kind": "official_test_suite",
                                    "reference": "accepted", "func": params},
            "publications": [{
                "recorded_at": datetime.now().isoformat(timespec="seconds"),
                "status": "verified",
                "reasons": [],
                "operation": "import_official",
                "n_cases_before": 0,
                "n_cases_after": len(cases),
                "n_cases_added": len(cases),
                "old_sha256": None,
                "new_sha256": hashlib.sha256(json.dumps(cases, ensure_ascii=False, indent=1).encode()).hexdigest(),
                "verification": {
                    "kind": "official_test_suite",
                    "source": "livecodebench/code_generation_lite v6",
                    "question_title": p.get("question_title"),
                    "contest_date": p.get("contest_date"),
                    "tests": len(cases),
                    "reference": {"status": "Accepted",
                                  "correct": int((next(x for x in ok if int(x["qid"]) == qid)["correct"])),
                                  "total": int((next(x for x in ok if int(x["qid"]) == qid)["total"]))},
                    "constraints": {"unparsed": constraints.unparsed(qid),
                                    "violations_ignored": sum(1 for c in cases if constraints.check(qid, c))},
                },
            }],
        }
        publish_cases(path, cases, meta, old)
        wrote += 1
    print(f"已导入 {wrote} 题")


if __name__ == "__main__":
    main()
