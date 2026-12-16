# -*- coding: utf-8 -*-
"""LCB 批量判题：逐槽位容错，单题失败不影响其余。

judge_all_models 遇到首个失败会整体熔断；新导入的题目类型差异大
（字符串网格、超大用例），需要"跳过失败、记录原因、继续跑"。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.dashboard.scripts.judge_all_models import (
    OUT_ROOT, extract, judge_slot, parse_code_filename, result_path,
)
from local.harness.identity import IdentityUnavailable


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--qids-file", required=True)
    ap.add_argument("--langs", default="")
    ap.add_argument("--max-cases", type=int, default=100)
    ap.add_argument("--timeout", type=int, default=5)
    ap.add_argument("--force", action="store_true",
                    help="忽略已有结果重新判（判题闭包/资源上限变化后必须加）")
    ap.add_argument("--workers", type=int, default=1,
                    help="并发判题数。默认 1（串行）；LCB 大题分块多，串行约 37s/槽位")
    ap.add_argument("--attempt", type=int, default=1,
                    help="候选序号（pass@k 的第 k 个候选）")
    args = ap.parse_args()

    qids = [int(x) for x in Path(args.qids_file).read_text(encoding="utf-8").split(",") if x.strip()]
    models = [m for m in args.models.split(",") if m]
    want_langs = {x.strip() for x in args.langs.split(",") if x.strip()}

    ns = argparse.Namespace(max_cases=args.max_cases, run_timeout_s=args.timeout,
                            attempt=args.attempt, qids=",".join(map(str, qids)))

    import os
    if os.environ.get("MCI_BATCH_ROOT"):
        fail_csv = OUT_ROOT / models[0] / f"judge_s{args.attempt}.csv"
        fail_csv.parent.mkdir(parents=True, exist_ok=True)
    else:
        fail_csv = ROOT / "local/results/lcb_judge_failures.csv"
    done = skipped = failed = 0
    with fail_csv.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["model", "qid", "lang", "error"])
        for model in models:
            t0 = time.time()
            files = extract(model, args.attempt, qids)
            out_dir = OUT_ROOT / model / "results"
            todo = []
            for f in files:
                meta = parse_code_filename(f.name)
                if not meta:
                    continue
                if want_langs and meta["lang"] not in want_langs:
                    continue
                rp = result_path(out_dir, meta, meta["task"])
                if rp.exists() and not args.force:
                    skipped += 1
                    continue
                todo.append((f, rp))
            print(f"[{model}] 待判 {len(todo)}（已存在 {skipped}）", flush=True)
            from concurrent.futures import ThreadPoolExecutor, as_completed
            lock_done = [0]

            def run_one(pair):
                f, rp = pair
                meta = parse_code_filename(f.name)
                try:
                    judge_slot(f, rp, ns)
                    return ("ok", meta)
                except Exception as e:  # noqa: BLE001
                    return ("fail", meta, f"{type(e).__name__}: {str(e)[:160]}")

            with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
                futs = [pool.submit(run_one, p) for p in todo]
                for i, fut in enumerate(as_completed(futs), 1):
                    res = fut.result()
                    if res[0] == "ok":
                        done += 1
                    else:
                        failed += 1
                        _, meta, err = res
                        w.writerow([model, meta["qid"], meta["lang"], err])
                        fh.flush()
                    if i % 25 == 0:
                        rate = (time.time() - t0) / i
                        print(f"  {i}/{len(todo)} 已用 {rate*i/60:.0f} min，预计还需 {rate*(len(todo)-i)/60:.0f} min", flush=True)
            print(f"[{model}] 完成：成功 {done}，失败 {failed}, 用时 {(time.time()-t0)/60:.1f} min", flush=True)
    print(json.dumps({"done": done, "failed": failed, "skipped": skipped}, ensure_ascii=False))


if __name__ == "__main__":
    main()
