# -*- coding: utf-8 -*-
"""生成数据完整性报告：逐题矩阵 + 缺口分类。"""
from __future__ import annotations

import csv
import io
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
REF = ROOT / "MCIBench-test" / "solutions" / "reference"
SNIP = ROOT / "MCIBench-test" / "metadata" / "templates" / "snippets"
CASES = ROOT / "local" / "testcases"
OUT = ROOT / "local" / "results" / "reports"

LANGS = ["C", "C++", "C#", "Golang", "Java", "JavaScript", "Python3", "Rust", "Cangjie", "ArkTS"]

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def main() -> None:
    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    bench = [r[0] for r in con.execute(
        "select qid from problems where is_generation_benchmark=1 order by qid")]
    con.close()

    corpora = {int(p.parent.name) for p in CASES.glob("*/cases.json")}
    have = {}
    for p in REF.glob("*/*_ans*.txt"):
        try:
            q = int(p.parent.name)
        except ValueError:
            continue
        have.setdefault(q, set()).add(p.stem.split("_")[1])

    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for q in bench:
        d = SNIP / str(q)
        templ = {l: (d / f"{l}.json").exists() for l in LANGS}
        refs = {l: (l in have.get(q, set())) for l in LANGS}
        rows.append({
            "qid": q,
            "corpus": q in corpora,
            **{f"ref_{l}": int(refs[l]) for l in LANGS},
            **{f"tpl_{l}": int(templ[l]) for l in LANGS},
        })

    with open(OUT / "coverage_matrix.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    per_lang = {l: sum(r[f"ref_{l}"] for r in rows) for l in LANGS}
    n = len(rows)
    with_corpus = sum(1 for r in rows if r["corpus"])
    full = sum(1 for r in rows if all(r[f"ref_{l}"] for l in LANGS))
    eight = sum(1 for r in rows if all(r[f"ref_{l}"] for l in LANGS[:8]))

    dist = Counter(sum(r[f"ref_{l}"] for l in LANGS) for r in rows)
    lines = []
    lines.append("# 数据完整性报告\n")
    lines.append(f"- 基准题目：{n}")
    lines.append(f"- 有语料：{with_corpus}（{with_corpus/n:.1%}）")
    lines.append(f"- 8 语言参考解齐全：{eight}（{eight/n:.1%}）")
    lines.append(f"- 10 语言参考解齐全：{full}（{full/n:.1%}）")
    lines.append("")
    lines.append("## 各语言参考解覆盖\n")
    lines.append("| 语言 | 覆盖 | 占比 |")
    lines.append("|---|---:|---:|")
    for l in LANGS:
        lines.append(f"| {l} | {per_lang[l]} | {per_lang[l]/n:.1%} |")
    lines.append("")
    lines.append("## 每题参考解语言数分布\n")
    lines.append("| 语言数 | 题数 |")
    lines.append("|---:|---:|")
    for k in sorted(dist):
        lines.append(f"| {k} | {dist[k]} |")
    (OUT / "coverage_summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nwritten: {OUT/'coverage_matrix.csv'}, {OUT/'coverage_summary.md'}")


if __name__ == "__main__":
    main()
