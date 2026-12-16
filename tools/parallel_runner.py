# -*- coding: utf-8 -*-
"""并行扩面总控：按块发布 + 自动重判，直到计划跑完。

与 publish_plan_runner 的区别：那个是串行；这个把每块题分给 2 个并行进程，
块内真正同时准入（费时部分在锁外），块后只重判**语料确实变了的题**。

用法：
    python -m local.tools.parallel_runner --chunk 10 --groups 2
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TC = ROOT / "local/testcases"
PLAN = ROOT / "local/results/scale_publish_plan.json"
DENY = ROOT / "local/results/publish_denylist.json"


def expanded(qid: int) -> bool:
    meta = TC / str(qid) / "meta.json"
    if not meta.exists():
        return False
    try:
        pubs = json.loads(meta.read_text(encoding="utf-8")).get("publications") or []
    except Exception:                                        # noqa: BLE001
        return False
    return any(p.get("operation") == "scale_expand" for p in pubs)


def run(cmd: list[str]) -> int:
    print("  $", " ".join(cmd[-5:]), flush=True)
    return subprocess.call(cmd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk", type=int, default=10)
    ap.add_argument("--groups", type=int, default=2)
    ap.add_argument("--retry", type=int, default=2)
    args = ap.parse_args()

    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    qids = [q for b in plan["batches"] for q in b]
    deny = {int(k) for k in json.loads(DENY.read_text(encoding="utf-8"))} if DENY.exists() else set()

    todo = [q for q in qids if q not in deny and not expanded(q)]
    print(f"计划 {len(qids)} 题，已扩面 {len(qids) - len(todo) - len([q for q in qids if q in deny])}，"
          f"剩余 {len(todo)} 题；每块 {args.chunk} 题、{args.groups} 路并行", flush=True)

    streak = 0
    while todo:
        chunk, todo = todo[:args.chunk], todo[args.chunk:]
        print(f"\n=== 块：{chunk} ===", flush=True)
        before = {q: (TC / str(q) / "cases.json").stat().st_mtime if (TC / str(q) / "cases.json").exists() else 0
                  for q in chunk}
        rc = run([sys.executable, "-u", "-B", "-X", "utf8", "-m", "local.tools.parallel_publish",
                  "--qids", ",".join(map(str, chunk)), "--groups", str(args.groups),
                  "--retry", str(args.retry)])
        print(f"  发布退出码 {rc}", flush=True)

        changed = [q for q in chunk
                   if (TC / str(q) / "cases.json").exists()
                   and (TC / str(q) / "cases.json").stat().st_mtime > before[q] + 1e-6]
        if not changed:
            streak += 1
            print("  本块无任何语料变动", flush=True)
            if streak >= 2:
                print("\n熔断：连续两块零产出，停止。", flush=True)
                return
            continue
        streak = 0
        run([sys.executable, "-u", "-B", "-X", "utf8", "-m",
             "local.tools.rejudge_corpus_change", "--qids", ",".join(map(str, changed))])

    print("\n全部完成", flush=True)


if __name__ == "__main__":
    main()
