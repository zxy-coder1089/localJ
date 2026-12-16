# -*- coding: utf-8 -*-
"""补齐生成阶段因限流/超时缺失的 (题号, 语言) 槽位。

用法: python -m local.tools.fill_missing --batch eval10_claude-opus-4-8 --model claude-opus-4-8 --workers 2
读取 <batch>.records.jsonl 与 <batch>.<model>.s1.json，找出缺失项，低并发重生成并合并。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.tools.gen_pilot import call  # noqa: E402

BATCH_DIR = ROOT / "local" / "results" / "batches"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--rounds", type=int, default=3)
    args = ap.parse_args()

    key = os.environ.get("MCIBENCH_API_KEY") or ""
    if not key:
        raise SystemExit("需要环境变量 MCIBENCH_API_KEY")
    rec_path = BATCH_DIR / f"{args.batch}.records.jsonl"
    out_path = BATCH_DIR / f"{args.batch}.{args.model}.s1.json"
    records = [json.loads(l) for l in rec_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    data = json.loads(out_path.read_text(encoding="utf-8"))
    results = data.get("results") or []
    have = {(r.get("problem_id"), r.get("target_lang")) for r in results}
    print(f"records={len(records)} have={len(results)} missing={len(records)-len(have)}", flush=True)

    for rnd in range(1, args.rounds + 1):
        missing = [r for r in records if (r.get("problem_id"), r.get("target_lang")) not in have]
        if not missing:
            break
        print(f"round {rnd}: 待补 {len(missing)}", flush=True)
        done = 0

        def work(rec):
            text = call(key, args.model, rec["prompt"], max_tokens=8192, temperature=0.0)
            return rec, text

        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {pool.submit(work, r): r for r in missing}
            for i, fut in enumerate(as_completed(futs), 1):
                try:
                    rec, text = fut.result()
                except Exception:  # noqa: BLE001
                    continue
                results.append({"problem_id": rec["problem_id"], "target_lang": rec["target_lang"],
                                "code": text})
                have.add((rec["problem_id"], rec["target_lang"]))
                done += 1
                if done % 100 == 0:
                    print(f"  {done}/{len(missing)}", flush=True)
        data["results"] = results
        out_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        print(f"round {rnd} 完成: 新增 {done}, 仍缺 {len(records)-len(have)}", flush=True)
        time.sleep(2)
    print(f"最终缺失 {len(records)-len(have)} / {len(records)}")


if __name__ == "__main__":
    main()
