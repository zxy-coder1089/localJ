# -*- coding: utf-8 -*-
"""扩面进度总览：哪些题已发布、加了多少用例、还剩多少。

用法：
    python -m local.tools.expansion_status
    python -m local.tools.expansion_status --out local/results/expansion_status.md
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TC = ROOT / "local/testcases"


def corpus_info(qid: int) -> tuple[int, str | None, str | None]:
    cases_path = TC / str(qid) / "cases.json"
    if not cases_path.exists():
        return 0, None, None
    n = len(json.loads(cases_path.read_text(encoding="utf-8")))
    meta_path = TC / str(qid) / "meta.json"
    if not meta_path.exists():
        return n, None, None
    pubs = json.loads(meta_path.read_text(encoding="utf-8")).get("publications") or []
    if not pubs:
        return n, None, None
    last = pubs[-1]
    return n, last.get("status"), last.get("recorded_at")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=str(ROOT / "local/results/scale_batch_report.csv"))
    ap.add_argument("--out", default=str(ROOT / "local/results/expansion_status.md"))
    args = ap.parse_args()

    rows = [r for r in csv.DictReader(Path(args.report).open(encoding="utf-8-sig")) if r.get("qid")]
    published, pending, failed = [], [], []
    for r in rows:
        qid = int(r["qid"])
        accepted = int(r.get("accepted") or 0)
        # 只有 accepted >= 3 的题才在发布计划里，低于此数的不计入"待发布"
        if r.get("status") != "ok" or accepted < 3:
            continue
        n, status, at = corpus_info(qid)
        entry = {"qid": qid, "accepted": accepted, "cases": n, "status": status, "at": at}
        (published if status == "verified" else pending).append(entry)

    lines = [
        "# 扩面进度",
        "",
        f"- 已按 verified 发布：**{len(published)} 题**",
        f"- 待发布：**{len(pending)} 题**",
        f"- 已发布题累计用例：**{sum(e['cases'] for e in published)} 条**",
        "",
    ]
    if published:
        lines += ["## 已发布", "", "| 题号 | 用例数 | accepted | 发布时间 |", "|---:|---:|---:|---|"]
        for e in sorted(published, key=lambda x: x["qid"]):
            lines.append(f"| {e['qid']} | {e['cases']} | {e['accepted']} | {e['at'] or ''} |")
    if pending:
        lines += ["", "## 待发布", "", ", ".join(str(e["qid"]) for e in sorted(pending, key=lambda x: x["qid"]))]

    text = chr(10).join(lines)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text[:1500])
    print(f"\n写入 {args.out}")


if __name__ == "__main__":
    main()
