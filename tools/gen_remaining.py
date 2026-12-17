# -*- coding: utf-8 -*-
"""用指定模型为剩余 5 题生成参考解候选。"""
from __future__ import annotations

import argparse, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local/tools"))
from gen_pilot import call, clean_code

ap = argparse.ArgumentParser()
ap.add_argument("--model", default="qwen3-coder-flash")
ap.add_argument("--qids", default="2906,3235,3357,3449,3453")
ap.add_argument("--workers", type=int, default=4)
args = ap.parse_args()
KEY = os.environ.get("MCIBENCH_API_KEY", "").strip()
if not KEY:
    ap.error("请先设置 MCIBENCH_API_KEY 环境变量")

QIDS = {int(x) for x in args.qids.split(",") if x.strip()}
records = [json.loads(l) for l in (ROOT / "SFT/data/eval_materials/generation_lcb265.jsonl")
           .read_text(encoding="utf-8").splitlines() if l.strip()]
todo = [r for r in records if r["problem_id"] in QIDS]
print("待生成", len(todo), "条 | 模型", args.model, flush=True)

def work(rec):
    for _ in range(3):
        try:
            text = call(KEY, args.model, rec["prompt"], max_tokens=8192)
            code = clean_code(text)
            if len(code.strip()) >= 10:
                return rec, code
        except Exception:
            pass
        time.sleep(1)
    return rec, None

results, failed = [], []
with ThreadPoolExecutor(max_workers=args.workers) as pool:
    futs = [pool.submit(work, r) for r in todo]
    for f in as_completed(futs):
        rec, code = f.result()
        if code:
            results.append({"problem_id": rec["problem_id"], "target_lang": rec["target_lang"], "code": code})
        else:
            failed.append((rec["problem_id"], rec["target_lang"]))

print(f"成功 {len(results)}，失败 {len(failed)}", flush=True)
out = ROOT / f"local/results/refs_{args.model}.json"
out.write_text(json.dumps({"model": args.model, "results": results, "failed": failed}, ensure_ascii=False), encoding="utf-8")
print("写入", out.name)
