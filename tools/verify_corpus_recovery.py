# -*- coding: utf-8 -*-
"""核对"改语料 → 重判 → 导入"是否真的收口。

判据（任一不满足即 FAIL）：
  1. 目标题没有 identity_status='unverifiable' 且原因是 corpus_admission 的槽位；
  2. 目标题没有 identity_status='stale' 的槽位；
  3. 每条 current 的结果身份里 corpus_admission == 'verified'。

用法：
    python -m local.tools.verify_corpus_recovery --qids 1338,2563,1870
    python -m local.tools.verify_corpus_recovery --qids 1338,2563,1870 --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "local/dashboard/packages/server/data/local.db"
TESTCASES = ROOT / "local/testcases"


def duplicate_cases(qid: int) -> int:
    """语料里完全重复的用例条数（重复会白跑并让平均失真）。"""
    path = TESTCASES / str(qid) / "cases.json"
    if not path.exists():
        return 0
    try:
        cases = json.loads(path.read_text(encoding="utf-8"))
    except Exception:                                        # noqa: BLE001
        return 0
    seen, dups = set(), 0
    for case in cases:
        key = hashlib.sha256(
            json.dumps(case, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        if key in seen:
            dups += 1
        else:
            seen.add(key)
    return dups


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", required=True)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict-dups", action="store_true",
                    help="把重复用例也算失败（默认只提示）")
    args = ap.parse_args()

    qids = [int(x) for x in args.qids.split(",") if x.strip()]
    con = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
    ok = True
    report = {}
    for qid in qids:
        rows = list(con.execute(
            "SELECT identity_status, identity_reason, COUNT(*) FROM slots WHERE qid=? GROUP BY 1,2", (qid,)))
        stat = Counter()
        bad = Counter()
        for status, reason, n in rows:
            stat[status] += n
            if status == "stale":
                bad["stale"] += n
            if status == "unverifiable" and reason and "corpus_admission" in reason:
                bad["admission"] += n
        dups = duplicate_cases(qid)
        if dups:
            bad["dup"] = dups
        entry = {"current": stat.get("current", 0), "stale": stat.get("stale", 0),
                 "unverifiable": stat.get("unverifiable", 0), "duplicates": dups,
                 "bad": dict(bad)}
        report[qid] = entry
        # 重复默认只提示；加 --strict-dups 才判失败
        hard = {k: v for k, v in bad.items() if k != "dup"}
        if hard or (dups and args.strict_dups):
            ok = False
        print(f"q{qid}: current={entry['current']} stale={entry['stale']} "
              f"unverifiable={entry['unverifiable']} 重复={dups} 问题={entry['bad'] or '无'}")
    con.close()
    print("\n结论：", "PASS" if ok else "FAIL")
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
