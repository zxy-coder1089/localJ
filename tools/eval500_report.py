# -*- coding: utf-8 -*-
"""500 题评测成绩表：模型 × 语言通过率。

用法: python -m local.tools.eval500_report [--json out.json]
"""
from __future__ import annotations

import argparse, json, sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
RESULTS = ROOT / "local/results/all_models"
DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"
LANGS = ["C", "C++", "C#", "Golang", "Java", "JavaScript", "Python3", "Rust"]
FILE_KEY = {"C": "c", "C++": "cpp", "C#": "csharp", "Golang": "golang",
            "Java": "java", "JavaScript": "javascript", "Python3": "python3", "Rust": "rust"}
NEW_MODELS = ["kimi-k2.5", "qwen3-coder-flash", "qwen-plus",
              "gpt-5-mini", "claude-haiku-4-5-20251001", "deepseek-v4.1-flash-1017"]


def bank() -> set[int]:
    return {int(d.name) for d in (ROOT / "local/testcases").iterdir() if (d / "meta.json").exists()}


def scan(model: str, qids: set[int]) -> dict:
    per_lang = defaultdict(lambda: [0, 0])   # [accepted, judged]
    for lang, key in FILE_KEY.items():
        for q in qids:
            f = RESULTS / model / "results" / str(q) / f"{q}_{key}_1.json"
            if not f.exists():
                continue
            try:
                st = json.loads(f.read_text(encoding="utf-8")).get("ac_status")
            except Exception:
                continue
            per_lang[lang][1] += 1
            if st == "Accepted":
                per_lang[lang][0] += 1
    return per_lang


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--models", default=",".join(NEW_MODELS))
    args = ap.parse_args()
    qids = bank()
    models = [m for m in args.models.split(",") if m]

    rows = {}
    for m in models:
        if not (RESULTS / m / "results").exists():
            continue
        pl = scan(m, qids)
        tot_a = sum(v[0] for v in pl.values())
        tot_n = sum(v[1] for v in pl.values())
        rows[m] = {"per_lang": {l: pl[l] for l in LANGS if pl[l][1]},
                   "accepted": tot_a, "judged": tot_n,
                   "rate": round(100.0 * tot_a / tot_n, 2) if tot_n else 0.0}

    if not rows:
        print("暂无结果")
        return
    ordered = sorted(rows.items(), key=lambda kv: -kv[1]["rate"])
    print("| 模型 | 通过/已判 | 通过率 | " + " | ".join(LANGS) + " |")
    print("|---|---:|---:|" + "---:|" * len(LANGS))
    for m, r in ordered:
        cells = []
        for l in LANGS:
            a, n = r["per_lang"].get(l, [0, 0])
            cells.append(f"{a/n*100:.0f}%" if n else "—")
        print(f"| {m} | {r['accepted']}/{r['judged']} | {r['rate']:.1f}% | " + " | ".join(cells) + " |")

    if args.json:
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n已写入 {args.json}")


if __name__ == "__main__":
    main()
