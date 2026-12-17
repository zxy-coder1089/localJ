# -*- coding: utf-8 -*-
"""重试空生成：提高 max_tokens，空内容再试。"""
from __future__ import annotations

import argparse, json, os, sqlite3, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local/tools"))
from gen_pilot import call, clean_code

DB = ROOT / "MCIBench-test/dashboard/packages/server/data/mcibench.db"
MODEL = "deepseek-v4.1-flash-1017"

ap = argparse.ArgumentParser()
ap.add_argument("--apply", action="store_true")
ap.add_argument("--workers", type=int, default=4)
args = ap.parse_args()
KEY = os.environ.get("MCIBENCH_API_KEY", "").strip()
if not KEY:
    ap.error("请先设置 MCIBENCH_API_KEY 环境变量")

records = {}
for line in (ROOT / "SFT/data/eval_materials/generation_lcb265.jsonl").read_text(encoding="utf-8").splitlines():
    if line.strip():
        r = json.loads(line)
        records[(r["problem_id"], r["target_lang"])] = r["prompt"]

con = sqlite3.connect(str(DB))
rows = list(con.execute(
    "SELECT id, qid, language FROM gen_codes WHERE model_name=? AND length(trim(code))<10", (MODEL,)))
print("待重试", len(rows))
todo = [(rid, q, l, records.get((q, l))) for rid, q, l in rows if (q, l) in records]
print("有提示词的", len(todo))

def work(item):
    rid, q, l, prompt = item
    for attempt in range(2):
        try:
            text = call(KEY, MODEL, prompt, max_tokens=16384)
            code = clean_code(text)
            if len(code.strip()) >= 10:
                return rid, code
        except Exception:
            pass
        time.sleep(1)
    return rid, None

fixed = 0
with ThreadPoolExecutor(max_workers=args.workers) as pool:
    futs = [pool.submit(work, it) for it in todo]
    for i, f in enumerate(as_completed(futs), 1):
        rid, code = f.result()
        if code:
            fixed += 1
            if args.apply:
                con.execute("UPDATE gen_codes SET code=? WHERE id=?", (code, rid))
        if i % 25 == 0:
            print(f"  {i}/{len(todo)} 已修复 {fixed}", flush=True)

if args.apply:
    con.commit()
con.close()
print(f"修复 {fixed}/{len(todo)}")
