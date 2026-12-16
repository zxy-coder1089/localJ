# -*- coding: utf-8 -*-
"""试点：从题目描述里抽取官方示例，评估"自动建语料"的产出率。

只做最便宜的一步（不调模型、不跑容器）：
  1. 从主库取 1,489 道生成基准题里"本地还没有语料"的题；
  2. 用与 extract_examples 相同的正则解析 description 里的 Example 块；
  3. 校验解析出的参数名与 Python 接口模板是否匹配；
  4. 输出按题的统计，给出可继续走差分校验的比例。

用法:
    python -m local.tools.pilot_example_parse --limit 50 [--seed 0]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import load_snippet  # noqa: E402
from local.gen_testcases.extract_examples import extract_from_prompt  # noqa: E402

DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
CASES = ROOT / "local" / "testcases"


def py_param_names(qid: int) -> list[str] | None:
    try:
        snippet = load_snippet(qid, "python3")
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"def\s+\w+\s*\(([^)]*)\)", snippet)
    if not m:
        return None
    names = []
    for part in m.group(1).split(","):
        name = part.split(":")[0].strip()
        if name and name not in ("self",):
            names.append(name)
    return names


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    rows = con.execute(
        "select qid, title, description from problems where is_generation_benchmark=1").fetchall()
    con.close()

    have = {p.name for p in CASES.glob("*/cases.json")}
    todo = [(q, t, d) for q, t, d in rows if str(q) not in have and d]
    todo.sort()
    random.Random(args.seed).shuffle(todo)
    todo = todo[: args.limit]

    stats = []
    for qid, title, desc in todo:
        cases = extract_from_prompt(desc or "")
        params = py_param_names(qid)
        ok_args = 0
        for c in cases:
            if params and set(c["args"].keys()) == set(params):
                ok_args += 1
        stats.append({
            "qid": qid, "title": title,
            "examples": len(cases),
            "arg_match": ok_args,
            "params": params,
        })

    usable = [s for s in stats if s["examples"] >= 1 and s["arg_match"] == s["examples"]]
    none = [s for s in stats if s["examples"] == 0]
    mismatch = [s for s in stats if s["examples"] and s["arg_match"] < s["examples"]]

    print(f"候选（无本地语料）: {len(todo)}")
    print(f"能解析出示例: {len(stats) - len(none)} ({100*(len(stats)-len(none))/max(1,len(stats)):.0f}%)")
    print(f"参数名完全匹配: {len(usable)} ({100*len(usable)/max(1,len(stats)):.0f}%)")
    print(f"解析不出示例: {len(none)}；参数不匹配: {len(mismatch)}")
    if stats:
        counts = [s["examples"] for s in stats if s["examples"]]
        if counts:
            print(f"每题示例数: min={min(counts)} max={max(counts)} avg={sum(counts)/len(counts):.1f}")
    print("前 10 个样例：")
    for s in stats[:10]:
        print(f"  q{s['qid']:<5} examples={s['examples']} arg_match={s['arg_match']} params={s['params']}")

    if args.out:
        Path(args.out).write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
        print("written", args.out)


if __name__ == "__main__":
    main()
