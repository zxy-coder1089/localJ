# -*- coding: utf-8 -*-
"""并行发布：把一批题拆成 N 组同时推进。

为什么可以并行：费时的准入复判（72 槽位）发生在**取锁之前**，
根锁只保护最后那次毫秒级写入（corpus_io.publish_batch）。所以只要
不同进程发布的是不同题，就能真正并行。

容量约束（不是账号，是内存）：
  每次发布准入会起 2 个 Docker 容器；宿主可用内存约 1.6 GB，
  因此并行度建议 <= 2，否则会把判题打成假 TLE/RE。

用法：
    python -m local.tools.parallel_publish --qids 120,134,781,... --groups 2
    python -m local.tools.parallel_publish --plan-batch 2 --groups 2
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "local/results/scale_batch_logs"


def split_even(items: list[int], groups: int) -> list[list[int]]:
    return [items[i::groups] for i in range(groups) if items[i::groups]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="")
    ap.add_argument("--plan-batch", type=int, default=0)
    ap.add_argument("--groups", type=int, default=2)
    ap.add_argument("--retry", type=int, default=2)
    args = ap.parse_args()

    if args.plan_batch:
        plan = json.loads((ROOT / "local/results/scale_publish_plan.json").read_text(encoding="utf-8"))
        qids = plan["batches"][args.plan_batch - 1]
    else:
        qids = [int(x) for x in args.qids.split(",") if x.strip()]
    if not qids:
        raise SystemExit("需要 --qids 或 --plan-batch")

    groups = split_even(qids, max(1, args.groups))
    print(f"共 {len(qids)} 题，分 {len(groups)} 组并行：")
    for i, g in enumerate(groups, 1):
        print(f"  组 {i}: {g}")

    procs = []
    started = time.time()
    for i, g in enumerate(groups, 1):
        log = LOGS / f"parallel_{i}.log"
        LOFS = log.open("w", encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-u", "-B", "-X", "utf8", "-m", "local.gen_testcases.scale_batch",
             "--qids", ",".join(map(str, g)), "--apply", "--retry", str(args.retry)],
            cwd=str(ROOT), stdout=LOFS, stderr=subprocess.STDOUT)
        procs.append((i, g, proc, LOFS, log))
        print(f"  组 {i} 已启动 pid={proc.pid} 日志 {log.relative_to(ROOT)}")

    for i, g, proc, fh, log in procs:
        rc = proc.wait()
        fh.close()
        print(f"  组 {i} 结束 rc={rc} 用时 {time.time() - started:.0f}s")

    # 汇总：哪些题真正发布了（语料 mtime 变化且 verified）
    import os
    published = []
    for qid in qids:
        meta = ROOT / f"local/testcases/{qid}/meta.json"
        if not meta.exists():
            continue
        try:
            pubs = json.loads(meta.read_text(encoding="utf-8")).get("publications") or []
        except Exception:                                    # noqa: BLE001
            continue
        if pubs and pubs[-1].get("status") == "verified":
            if os.path.getmtime(meta) > started - 60:
                published.append(qid)
    print(f"\n本轮发布成功 {len(published)} 题：{published}")
    print("接着重判这些题：")
    print(f"  python -m local.tools.rejudge_corpus_change --qids {','.join(map(str, published))}")


if __name__ == "__main__":
    main()
