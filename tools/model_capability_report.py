# -*- coding: utf-8 -*-
"""模型能力报告：从仪表盘 API 汇总"每个模型 × 每种语言"的本地通过率。

这是平台的主产出：给定一批模型，回答"谁在什么语言上能做出多少题"。
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8090"
LANGS = ["python3", "cpp", "java", "javascript", "golang", "rust", "c", "csharp"]


def get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read().decode())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "local/results/model_capability.md"))
    args = ap.parse_args()

    models = get("/api/v1/config/models")["models"]
    rows = []
    for m in models:
        try:
            d = get(f"/api/v1/stats/model/{m}")
        except Exception:
            continue
        per = {x["language"]: x for x in d.get("languages", [])}
        total = sum(x.get("total", 0) for x in per.values())
        solved = sum(x.get("local_ac", 0) for x in per.values())
        rows.append({"model": m, "per": per, "total": total, "solved": solved,
                     "rate": solved / total if total else 0})
    rows.sort(key=lambda r: -r["rate"])

    lines = ["# 模型能力报告（本地判题）", "",
             f"> 数据源：本地判题结果（{len(models)} 个模型，FT100 × 8 语言）", "",
             "## 总览", "",
             "| 模型 | 通过题数 | 总槽位 | 通过率 |", "|---|---:|---:|---:|"]
    for r in rows:
        lines.append(f"| {r['model']} | {r['solved']} | {r['total']} | {r['rate']*100:.1f}% |")

    lines += ["", "## 按语言通过率", "",
              "| 模型 | " + " | ".join(LANGS) + " |",
              "|---|" + "---:|" * len(LANGS)]
    for r in rows:
        cells = []
        for lg in LANGS:
            x = r["per"].get(lg)
            cells.append(f"{x['local_ac']}/{x['total']}" if x else "—")
        lines.append(f"| {r['model']} | " + " | ".join(cells) + " |")

    text = "\n".join(lines) + "\n"
    Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    print(f"写入 {args.out}")


if __name__ == "__main__":
    main()
