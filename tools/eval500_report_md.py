# -*- coding: utf-8 -*-
"""生成 500 题 × 7 模型的评测报告（Markdown）。

用法: python -m local.tools.eval500_report_md --out docs/新模型评测-20261105.md
"""
from __future__ import annotations

import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
RESULTS = ROOT / "local/results/all_models"
FILE_KEY = {"C": "c", "C++": "cpp", "C#": "csharp", "Golang": "golang",
            "Java": "java", "JavaScript": "javascript", "Python3": "python3", "Rust": "rust"}
LANGS = list(FILE_KEY)
MODELS = ["kimi-k2.5", "qwen3-coder-flash", "qwen-plus",
          "gpt-5-mini", "claude-haiku-4-5-20251001", "deepseek-v4.1-flash-1017"]


def collect(model: str, qids: set[int]) -> dict:
    per = defaultdict(Counter)
    for lang, key in FILE_KEY.items():
        for q in qids:
            f = RESULTS / model / "results" / str(q) / f"{q}_{key}_1.json"
            if not f.exists():
                continue
            try:
                st = json.loads(f.read_text(encoding="utf-8")).get("ac_status")
            except Exception:
                continue
            per[lang][st] += 1
    return per


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/新模型评测-20261105.md")
    ap.add_argument("--models", default=",".join(MODELS))
    args = ap.parse_args()
    models = [m for m in args.models.split(",") if m]
    qids = {int(d.name) for d in (ROOT / "local/testcases").iterdir() if (d / "meta.json").exists()}

    data = {}
    for m in models:
        if not (RESULTS / m / "results").exists():
            continue
        per = collect(m, qids)
        tot = sum(sum(c.values()) for c in per.values())
        acc = sum(c["Accepted"] for c in per.values())
        ce = sum(c["Compile Error"] for c in per.values())
        data[m] = {"per": {l: dict(per[l]) for l in LANGS}, "tot": tot, "acc": acc, "ce": ce}

    lines = ["# 新模型评测（500 题 × 8 语言）", "",
             "> 题目：本地题库中 8 语言参考解齐全的 500 道（自有 100 + LiveCodeBench 400）。",
             "> 判题：本地 Docker 判题器（镜像 local-judge:1），每槽位跑全部用例，Accepted 记为通过。", ""]

    lines += ["## 一、原始通过率（含编译失败）", "",
              "| 模型 | 通过/已判 | 通过率 | " + " | ".join(LANGS) + " |",
              "|---|---:|---:|" + "---:|" * len(LANGS)]
    for m, d in sorted(data.items(), key=lambda kv: -(kv[1]["acc"] / kv[1]["tot"] if kv[1]["tot"] else 0)):
        cells = []
        for l in LANGS:
            c = d["per"].get(l, {})
            n = sum(c.values())
            cells.append(f"{c.get('Accepted', 0)/n*100:.0f}%" if n else "—")
        rate = d["acc"] / d["tot"] * 100 if d["tot"] else 0
        lines.append(f"| {m} | {d['acc']}/{d['tot']} | {rate:.1f}% | " + " | ".join(cells) + " |")

    lines += ["", "## 二、剔除编译失败后的通过率（纯算法能力）", "",
              "| 模型 | 通过/可编译 | 通过率 | 编译失败数 |", "|---|---:|---:|---:|"]
    for m, d in sorted(data.items(), key=lambda kv: -(kv[1]["acc"] / max(1, kv[1]["tot"] - kv[1]["ce"]))):
        denom = d["tot"] - d["ce"]
        lines.append(f"| {m} | {d['acc']}/{denom} | {(d['acc']/denom*100 if denom else 0):.1f}% | {d['ce']} |")

    lines += ["", "## 三、失败归因（全语言合计）", "",
              "| 模型 | 编译错 | 超时 | 逻辑错 | 运行错 | 通过 |", "|---|---:|---:|---:|---:|---:|"]
    for m, d in data.items():
        c = Counter()
        for l in LANGS:
            c.update(d["per"].get(l, {}))
        lines.append(f"| {m} | {c['Compile Error']} | {c['Time Limit Exceeded']} | "
                     f"{c['Wrong Answer']} | {c['Runtime Error']} | {c['Accepted']} |")

    out = ROOT / "local" / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("写入", out, f"({len(data)} 个模型)")


if __name__ == "__main__":
    main()
