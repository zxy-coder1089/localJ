# -*- coding: utf-8 -*-
"""把用例数不足的语料加厚到目标条数（只增不删，三语言共识校验）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.tools.pilot_build_corpus import (CASES, DB, LANGS, case_accepted,  # noqa: E402
                                            llm_inputs, ref_file, snippet_params)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=8)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", default="kimi-k2.5")
    ap.add_argument("--min-agree", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    import sqlite3
    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    rows = con.execute("select qid, title, description from problems where is_generation_benchmark=1").fetchall()
    con.close()
    bench = {q: (t, d) for q, t, d in rows}

    todo = []
    for p in CASES.glob("*/cases.json"):
        try:
            qid = int(p.parent.name)
            cases = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if qid not in bench:
            continue
        if len(cases) < args.target:
            todo.append((qid, len(cases)))
    todo.sort()
    if args.limit:
        todo = todo[: args.limit]
    print(f"需要加厚的题: {len(todo)}（目标 {args.target} 条）", flush=True)

    done = 0
    for qid, n in todo:
        title, desc = bench[qid]
        params = snippet_params(qid)
        if not params:
            print(f"q{qid} no_snippet skip", flush=True)
            continue
        refs = {l: ref_file(qid, l) for l in LANGS}
        refs = {k: v for k, v in refs.items() if v}
        if len(refs) < 2:
            print(f"q{qid} refs_lt2 skip", flush=True)
            continue
        p = CASES / str(qid) / "cases.json"
        cases = json.loads(p.read_text(encoding="utf-8"))
        seen = {json.dumps(c["args"], sort_keys=True) for c in cases if "args" in c}
        need = args.target - len(cases)
        seeds = [c["args"] for c in cases if "args" in c][:3]
        extra = llm_inputs(qid, title or "", desc or "", params, need * 3, args.key, args.model, seeds)
        added = 0
        for a in extra:
            key = json.dumps(a, sort_keys=True)
            if key in seen:
                continue
            agree, total, exp = case_accepted(qid, a, refs)
            if agree >= min(args.min_agree, len(refs)) and exp is not None:
                cases.append({"args": a, "expected": exp})
                seen.add(key)
                added += 1
            if added >= need:
                break
        if added:
            p.write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
            done += 1
        print(f"q{qid}: {n} -> {len(cases)} (+{added})", flush=True)
    print(f"完成加厚 {done} 题")


if __name__ == "__main__":
    main()
