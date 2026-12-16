# -*- coding: utf-8 -*-
"""批次验收：一批发布结束后跑一次，输出可复核的结论。

做四件事：
  1. 逐题核对 stale / corpus_admission 不可比 / 重复用例；
  2. 汇总已发布题数与用例增量；
  3. 抓一次仪表盘 KPI；
  4. 给出 PASS / FAIL。

用法：
    python -m local.tools.batch_acceptance --qids 1014,1103,1227
    python -m local.tools.batch_acceptance --plan-batch 1
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "local/dashboard/packages/server/data/local.db"
TESTCASES = ROOT / "local/testcases"
API = "http://127.0.0.1:8090/api/v1/stats/overview"


def duplicates(qid: int) -> int:
    path = TESTCASES / str(qid) / "cases.json"
    if not path.exists():
        return 0
    cases = json.loads(path.read_text(encoding="utf-8"))
    seen, dups = set(), 0
    for case in cases:
        key = hashlib.sha256(json.dumps(case, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if key in seen:
            dups += 1
        else:
            seen.add(key)
    return dups


def case_count(qid: int) -> int:
    path = TESTCASES / str(qid) / "cases.json"
    return len(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else 0


def previous_count(qid: int) -> int | None:
    """扩面前的条数。

    优先读发布记录里的 n_cases_before（2026-10-28 起写入）；
    更早的发布没有这个字段，回退到日志里的"（原 N 条）"。
    """
    meta_path = TESTCASES / str(qid) / "meta.json"
    if meta_path.exists():
        try:
            pubs = json.loads(meta_path.read_text(encoding="utf-8")).get("publications") or []
        except Exception:                                    # noqa: BLE001
            pubs = []
        for pub in reversed(pubs):
            if "n_cases_before" in pub:
                return pub["n_cases_before"]
    log = ROOT / f"local/results/scale_batch_logs/q{qid}.log"
    if not log.exists():
        return None
    m = re.search(r"原\s*(\d+)\s*条", log.read_text(encoding="utf-8", errors="replace"))
    return int(m.group(1)) if m else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="")
    ap.add_argument("--plan-batch", type=int, default=0, help="按计划里的第 N 批（1 起）")
    args = ap.parse_args()

    if args.plan_batch:
        plan = json.loads((ROOT / "local/results/scale_publish_plan.json").read_text(encoding="utf-8"))
        qids = plan["batches"][args.plan_batch - 1]
    else:
        qids = [int(x) for x in args.qids.split(",") if x.strip()]
    if not qids:
        raise SystemExit("需要 --qids 或 --plan-batch")

    con = sqlite3.connect(f"file:{DB}?mode=ro&immutable=1", uri=True)
    ok = True
    print(f"{'qid':>6} {'原':>4} {'现':>4} {'新增':>5} {'current':>8} {'stale':>6} "
          f"{'不可比(准入)':>12} {'重复':>5}")
    for qid in qids:
        rows = list(con.execute(
            "SELECT identity_status, identity_reason, COUNT(*) FROM slots WHERE qid=? GROUP BY 1,2", (qid,)))
        current = stale = admission = 0
        for status, reason, n in rows:
            if status == "current":
                current += n
            elif status == "stale":
                stale += n
            elif status == "unverifiable" and reason and "corpus_admission" in reason:
                admission += n
        dups = duplicates(qid)
        if stale or admission:
            ok = False
        now = case_count(qid)
        old = previous_count(qid)
        delta = f"{now - old:+d}" if old is not None else "?"
        print(f"{qid:>6} {old if old is not None else '?':>4} {now:>4} {delta:>5} "
              f"{current:>8} {stale:>6} {admission:>12} {dups:>5}")
    con.close()

    try:
        with urllib.request.urlopen(API, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        print(f"\n仪表盘：可比槽位 {data.get('comparable_slots')}，"
              f"一致率 {data.get('agree_rate', 0) * 100:.2f}%，"
              f"漏检 {data.get('metrics', {}).get('false_ac')}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"\n仪表盘不可用：{exc}")

    print("\n结论：", "PASS" if ok else "FAIL（有 stale 或准入不可比）")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
