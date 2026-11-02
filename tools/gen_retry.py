# -*- coding: utf-8 -*-
"""补齐 qwen3.5 生成失败的条目（低并发重试）。"""
from __future__ import annotations

import argparse, json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "SFT/scripts"))
from run_api_eval import clean_model_output

API = "https://www.dmxapi.cn/v1/chat/completions"

def call(key, model, prompt, timeout=180.0):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0.0, "max_tokens": 4096}).encode("utf-8")
    req = urllib.request.Request(API, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--file", required=True)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    have = {(r["problem_id"], r["target_lang"]) for r in data["results"]}
    recs = [json.loads(l) for l in (ROOT / "SFT/data/eval_materials/generation_lcb56.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    todo = [r for r in recs if (r["problem_id"], r["target_lang"]) not in have]
    print(f"已有 {len(have)}，待补 {len(todo)}", flush=True)

    added, failed = [], []
    t0 = time.time()
    def work(rec):
        return rec, clean_model_output(call(args.key, args.model, rec["prompt"]), rec["target_lang"])

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(work, r) for r in todo]
        for i, f in enumerate(as_completed(futs), 1):
            rec = None
            try:
                rec, code = f.result()
                added.append({"problem_id": rec["problem_id"], "target_lang": rec["target_lang"], "code": code})
            except Exception as e:
                failed.append(str(e)[:80])
            if i % 20 == 0:
                print(f"  {i}/{len(todo)} 用时 {time.time()-t0:.0f}s 新增 {len(added)} 失败 {len(failed)}", flush=True)

    data["results"].extend(added)
    data["failed"] = [{"error": e} for e in failed]
    Path(args.file).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"补齐 {len(added)}，仍失败 {len(failed)}，总成功 {len(data['results'])}")

if __name__ == "__main__":
    main()
