# -*- coding: utf-8 -*-
"""为 1,260 道题 × 10 语言构建评测 prompt（沿用 SFT 评测数据同一格式）。

原有 generation_eval500.jsonl 只覆盖 500 题，本脚本对不在其中的 (qid, lang)
用数据库题面 + 题库接口模板补齐，输出统一 records 文件。
"""
from __future__ import annotations

import io
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
SNIP = ROOT / "MCIBench-test" / "metadata" / "templates" / "snippets"
MATERIALS = ROOT / "SFT" / "data" / "eval_materials"
LANGS = ["C", "C++", "C#", "Golang", "Java", "JavaScript", "Python3", "Rust", "Cangjie", "ArkTS"]

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def main() -> None:
    existing = {}
    src = MATERIALS / "generation_eval500.jsonl"
    if src.exists():
        for line in src.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            existing[(r["problem_id"], r["target_lang"])] = r

    # 从已有记录抽出固定尾段（保留原始措辞）
    tail = ""
    for r in existing.values():
        p = r["prompt"]
        i = p.find("- Strictly follow the interface")
        if i >= 0:
            j = p.find("Function/Class Interface:")
            if j >= 0:
                tail = p[i:j]
                break
    if not tail:
        raise SystemExit("无法从已有记录抽取固定尾段")

    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    rows = con.execute(
        "select qid, description from problems where is_generation_benchmark=1").fetchall()
    con.close()
    desc = {q: (d or "").strip() for q, d in rows}

    qids = [int(x) for x in Path("/tmp/eval_all.txt").read_text().split() if x.strip()]
    out = []
    reused = built = 0
    for q in qids:
        for lang in LANGS:
            key = (q, lang)
            if key in existing:
                out.append(existing[key])
                reused += 1
                continue
            snip_path = SNIP / str(q) / f"{lang}.json"
            if not snip_path.exists() or q not in desc:
                continue
            snippet = json.loads(snip_path.read_text(encoding="utf-8"))
            prompt = (
                "Task Description:\n"
                "- You must only implement the function body/class methods according to the given interface.\n"
                f"- Programming Language: {lang}.\n"
                f"- Functionality: {desc[q]}\n"
                + tail +
                "Function/Class Interface:\n" + snippet + "\n"
            )
            out.append({"problem_id": q, "task_type": "generation",
                        "target_lang": lang, "model": None,
                        "prompt": prompt, "completion": ""})
            built += 1

    dest = MATERIALS / "generation_eval1260.jsonl"
    dest.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n", encoding="utf-8")
    print(f"records={len(out)} reused={reused} built={built} -> {dest}")


if __name__ == "__main__":
    main()
