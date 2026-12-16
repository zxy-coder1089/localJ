# -*- coding: utf-8 -*-
"""把 dry-run 台账汇总成可读的结论（Markdown + 控制台）。

用法：
    python -m local.tools.analyze_scale_report
    python -m local.tools.analyze_scale_report --out local/results/scale_summary.md
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=str(ROOT / "local/results/scale_batch_report.csv"))
    ap.add_argument("--out", default=str(ROOT / "local/results/scale_summary.md"))
    args = ap.parse_args()

    rows = [r for r in csv.DictReader(Path(args.report).open(encoding="utf-8-sig")) if r.get("qid")]
    ok = [r for r in rows if r.get("status") == "ok"]
    acc = []
    for r in ok:
        try:
            acc.append((int(r["qid"]), int(r.get("accepted") or 0), int(r.get("candidates") or 0),
                        int(r.get("constraint_pass") or 0), r.get("note", "")))
        except ValueError:
            continue

    dist = Counter()
    for _, a, _, _, _ in acc:
        dist["0" if a == 0 else "1-2" if a <= 2 else "3-4" if a <= 4 else "5+"] += 1
    total_cases = sum(a for _, a, _, _, _ in acc)
    publishable = [x for x in acc if x[1] >= 3]

    lines = [
        "# 规模扩面 dry-run 台账",
        "",
        f"- 参与题数：{len(rows)}；成功跑完：{len(ok)}",
        f"- 产出用例合计：**{total_cases}** 条",
        f"- accepted 分布：" + "，".join(f"{k} 条 → {v} 题" for k, v in sorted(dist.items())),
        f"- 可发布（accepted ≥ 3）：**{len(publishable)} 题**",
        "",
        "## accepted ≥ 3 的题",
        "",
        "| 题号 | accepted | 候选 | 过约束 | 备注 |",
        "|---:|---:|---:|---:|---|",
    ]
    for qid, a, c, k, note in sorted(publishable, key=lambda x: -x[1]):
        lines.append(f"| {qid} | {a} | {c} | {k} | {note or ''} |")

    zero = [x for x in acc if x[1] == 0]
    if zero:
        lines += ["", f"## 没有产出用例的题（{len(zero)}）", "",
                  ", ".join(str(x[0]) for x in zero)]

    text = chr(10).join(lines)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text[:1200])
    print(f"\n写入 {args.out}")


if __name__ == "__main__":
    main()
