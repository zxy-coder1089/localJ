# -*- coding: utf-8 -*-
"""用确定性 fuzz + 约束校验给"缺语料"的题建语料（不调模型）。

流程：auto_fuzz 造输入 → constraints 校验合法性 → Python 参考解算期望值
     → 再让另一种语言对齐 → 合格就写 cases.json。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import KEY_TO_LABEL  # noqa: E402
from local.gen_testcases.auto_fuzz import (gen_args, parse_rules,  # noqa: E402
                                           violates_constraints, _sig_params)
from local.judge import judge_one  # noqa: E402

REF = ROOT / "MCIBench-test" / "solutions" / "reference"
CASES = ROOT / "local" / "testcases"
LANGS = ("python3", "cpp", "java")


def ref_file(qid: int, lang: str) -> Path | None:
    label = KEY_TO_LABEL[lang]
    for p in (REF / str(qid)).glob(f"{qid}_{label}_ans*.txt"):
        return p
    return None


def make_inputs(qid: int, n: int, seed: int) -> list[dict]:
    rules = parse_rules(qid)
    if not rules:
        return []
    sig = _sig_params(qid)
    rng = random.Random(seed)
    out, seen = [], set()
    for mode in ("small", "medium", "large"):
        for _ in range(n):
            try:
                args = gen_args(qid, sig, rules, rng, mode)
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(args, dict):
                continue
            if violates_constraints(qid, {"args": args}, rules):
                continue
            key = json.dumps(args, sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            out.append(args)
    return out


def expected_value(qid: int, args: dict) -> object | None:
    from local.lab.behavior import observe
    py = ref_file(qid, "python3")
    if not py:
        return None
    try:
        r = observe(qid, "python3", py.read_text(encoding="utf-8"),
                    {"args": args, "expected": None})
    except Exception:  # noqa: BLE001
        return None
    return r.get("value") if r.get("kind") == "value" else None


def agree(qid: int, args: dict, expected, langs) -> int:
    case = {"args": args, "expected": expected}
    n = 0
    with tempfile.TemporaryDirectory(prefix="fz_") as td:
        for lang in langs:
            p = ref_file(qid, lang)
            if not p:
                continue
            label = KEY_TO_LABEL[lang]
            tmp = Path(td) / f"{qid}_{label}_1.txt"
            tmp.write_text(p.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
            try:
                r = judge_one(tmp, "gen", 1, "docker", 6, cases_override=[case])
            except Exception:  # noqa: BLE001
                continue
            n += r.get("ac_status") == "Accepted"
    return n


def build(qid: int, min_cases: int, target: int, seed: int) -> dict:
    inputs = make_inputs(qid, 24, seed)
    kept = []
    for args in inputs:
        exp = expected_value(qid, args)
        if exp is None:
            continue
        if agree(qid, args, exp, ("cpp", "java")) >= 1:
            kept.append({"args": args, "expected": exp})
        if len(kept) >= target:
            break
    res = {"qid": qid, "generated": len(inputs), "kept": len(kept), "status": "ok" if len(kept) >= min_cases else "insufficient"}
    if res["status"] == "ok":
        d = CASES / str(qid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "cases.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
        res["landed"] = str(d / "cases.json")
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--min-cases", type=int, default=5)
    ap.add_argument("--target", type=int, default=8)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    import sqlite3
    db = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"
    con = sqlite3.connect("file:" + str(db) + "?mode=ro", uri=True)
    bench = [r[0] for r in con.execute("select qid from problems where is_generation_benchmark=1 order by qid")]
    con.close()
    have = {int(p.parent.name) for p in CASES.glob("*/cases.json")}
    todo = [q for q in bench if q not in have][: args.limit]
    print(f"试点 {len(todo)} 题", flush=True)
    for q in todo:
        try:
            r = build(q, args.min_cases, args.target, args.seed)
        except Exception as exc:  # noqa: BLE001
            r = {"qid": q, "status": f"error:{type(exc).__name__}"}
        print(json.dumps(r, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
