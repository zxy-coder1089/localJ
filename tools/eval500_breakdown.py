# -*- coding: utf-8 -*-
"""评测归因：把失败拆成 编译错 / 超时 / 逻辑错 / 运行错。

用法: python -m local.tools.eval500_breakdown <model> [...]
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
RESULTS = ROOT / "local/results/all_models"
FILE_KEY = {"C": "c", "C++": "cpp", "C#": "csharp", "Golang": "golang",
            "Java": "java", "JavaScript": "javascript", "Python3": "python3", "Rust": "rust"}
LANGS = list(FILE_KEY)


def main() -> None:
    models = sys.argv[1:] or ["kimi-k2.5"]
    qids = {int(d.name) for d in (ROOT / "local/testcases").iterdir() if (d / "meta.json").exists()}
    for model in models:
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
        print(f"\n== {model} ==")
        print("| 语言 | 已判 | Accepted | Compile Error | TLE | Wrong Answer | Runtime Error |")
        print("|---|---:|---:|---:|---:|---:|---:|")
        for lang in LANGS:
            c = per.get(lang)
            if not c:
                continue
            tot = sum(c.values())
            print(f"| {lang} | {tot} | {c['Accepted']} | {c['Compile Error']} | "
                  f"{c['Time Limit Exceeded']} | {c['Wrong Answer']} | {c['Runtime Error']} |")


if __name__ == "__main__":
    main()
