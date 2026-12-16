# -*- coding: utf-8 -*-
"""发布一批题，并立刻重判 + 导入，避免 stale 跨批累积。

阶段 2 的执行器：每批 <= 15 题，批内失败重试，批后强制重判。

用法：
    python -m local.tools.publish_batch --qids 2580,2225,1298 --allow-unparsed
    python -m local.tools.publish_batch --qids-file local/results/scale_batch_report.csv --top 15
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTCASES = ROOT / "local/testcases"


def _last_status(qid: int):
    path = TESTCASES / str(qid) / "meta.json"
    if not path.exists():
        return None
    try:
        pub = (json.loads(path.read_text(encoding="utf-8")).get("publications") or [{}])[-1]
    except Exception:                                        # noqa: BLE001
        return None
    return pub.get("status")


def run(cmd: list[str]) -> int:
    print("$", " ".join(cmd[-8:]), flush=True)
    return subprocess.call(cmd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="")
    ap.add_argument("--qids-file", default="")
    ap.add_argument("--top", type=int, default=15, help="从报表里取 accepted >= 该值的题")
    ap.add_argument("--allow-unparsed", action="store_true")
    ap.add_argument("--retry", type=int, default=2)
    args = ap.parse_args()

    qids: list[int] = []
    if args.qids:
        qids = [int(x) for x in args.qids.split(",") if x.strip()]
    else:
        path = Path(args.qids_file or ROOT / "local/results/scale_batch_report.csv")
        if not path.exists():
            raise SystemExit(f"没有报表：{path}（先跑 scale_batch --all-ft --dry_run 与 scale_batch_report）")
        rows = [r for r in csv.DictReader(path.open(encoding="utf-8-sig"))
                if r.get("status") == "ok" and int(r.get("accepted") or 0) >= args.top]
        qids = [int(r["qid"]) for r in rows]
        limited = qids[:15]
        print(f"报表中 accepted>={args.top} 的题 {len(qids)} 个，本批取前 {len(limited)} 个")
        qids = limited

    if not qids:
        print("没有要发布的题")
        return

    print(f"本批 {len(qids)} 题：{qids}")
    cmd = [sys.executable, "-u", "-B", "-X", "utf8", "-m", "local.gen_testcases.scale_batch",
           "--qids", ",".join(map(str, qids)), "--apply", "--retry", str(args.retry)]
    if args.allow_unparsed:
        cmd.append("--allow-unparsed")
    rc = run(cmd)
    print(f"发布退出码 {rc}")

    # 只重判**真正发布成功**的题：未发布的题没有 verified 准入，
    # 重判会在前置检查处直接退出（exit 2），把整批的重判拖下水。
    ready = [q for q in qids if _last_status(q) == "verified"]
    skipped = [q for q in qids if q not in ready]
    if skipped:
        print(f"跳过未成功发布的题：{skipped}")
    if not ready:
        print("没有可重判的题")
        return
    print(f"重判 {len(ready)} 题：{ready}")
    rc = run([sys.executable, "-u", "-B", "-X", "utf8", "-m",
              "local.tools.rejudge_corpus_change", "--qids", ",".join(map(str, ready))])
    print(f"重判+导入退出码 {rc}")


if __name__ == "__main__":
    main()
