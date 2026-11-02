# -*- coding: utf-8 -*-
"""调 API 为 56 道题 × 8 语言生成代码（并发）。"""
from __future__ import annotations

import argparse, json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "SFT/scripts"))
from run_api_eval import clean_model_output  # 复用仓库里的输出清洗

API = "https://www.dmxapi.cn/v1/chat/completions"


def call(key: str, model: str, prompt: str, timeout: float = 120.0) -> str:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 4096,
    }).encode("utf-8")
    req = urllib.request.Request(API, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    records = [json.loads(l) for l in (ROOT / "SFT/data/eval_materials/generation_lcb56.jsonl")
               .read_text(encoding="utf-8").splitlines() if l.strip()]
    print(f"待生成 {len(records)} 条", flush=True)

    results, failed = [], []
    t0 = time.time()
    def work(rec):
        text = call(args.key, args.model, rec["prompt"])
        return rec, clean_model_output(text, rec["target_lang"])

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(work, r): r for r in records}
        for i, f in enumerate(as_completed(futs), 1):
            rec = futs[f]
            try:
                r, code = f.result()
                results.append({"problem_id": r["problem_id"], "target_lang": r["target_lang"], "code": code})
            except Exception as e:
                failed.append({"problem_id": rec["problem_id"], "target_lang": rec["target_lang"],
                               "error": f"{type(e).__name__}: {e}"})
            if i % 40 == 0:
                print(f"  {i}/{len(records)} 用时 {time.time()-t0:.0f}s 失败 {len(failed)}", flush=True)

    Path(args.out).write_text(json.dumps({"model": args.model, "results": results, "failed": failed},
                                         ensure_ascii=False), encoding="utf-8")
    print(f"完成：成功 {len(results)}，失败 {len(failed)}，总用时 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
