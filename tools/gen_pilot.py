# -*- coding: utf-8 -*-
"""调 API 为 56 道题 × 8 语言生成代码（并发）。"""
from __future__ import annotations

import argparse, json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path("D:/MCIBench-main")
sys.path.insert(0, str(ROOT))

import re

_FENCE = chr(96) * 3


def clean_code(text: str) -> str:
    """保守的代码清洗：有围栏就取围栏内，否则原样保留。

    不用仓库里的 clean_model_output —— 实测它会把合法的 17 行类体截成 5 行
    （把空行后的缩进代码当成散文截掉了），用来生成参考解会系统性丢代码。
    """
    m = re.search(_FENCE + r"[a-zA-Z0-9+#]*[ ]*\n(.*?)" + _FENCE, text or "", re.S)
    body = m.group(1) if m else (text or "")
    return body.strip() + "\n"

API = "https://www.dmxapi.cn/v1/chat/completions"


def _post(key: str, model: str, prompt: str, timeout: float, max_tokens: int,
          temperature: float = 0.0) -> dict:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode("utf-8")
    req = urllib.request.Request(API, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def call(key: str, model: str, prompt: str, timeout: float = 180.0, max_tokens: int = 4096,
         temperature: float = 0.0) -> str:
    """取模型输出。推理型模型（gpt-5-mini / deepseek-v4.1-flash 等）在思维链
    吃满预算时，content 会是空串，而代码常常完整落在 reasoning_content 里。
    只读 content 会把这类响应存成 1 字节空代码（实测 gpt-5-mini 95 条、
    deepseek 72 条），所以这里先取 content，为空再回退 reasoning_content。"""
    data = _post(key, model, prompt, timeout, max_tokens, temperature)
    msg = data["choices"][0]["message"]
    text = (msg.get("content") or "").strip()
    if text:
        return text
    return (msg.get("reasoning_content") or "").strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--out", required=True)
    ap.add_argument("--records", default=str(ROOT / "SFT/data/eval_materials/generation_lcb56.jsonl"))
    ap.add_argument("--max-tokens", type=int, default=4096)
    # pass@k 需要多次采样；temperature=0 时多次调用结果几乎相同，必须升温
    ap.add_argument("--temperature", type=float, default=0.0)
    args = ap.parse_args()

    records = [json.loads(l) for l in Path(args.records)
               .read_text(encoding="utf-8").splitlines() if l.strip()]
    print(f"待生成 {len(records)} 条", flush=True)

    results, failed = [], []
    t0 = time.time()
    def work(rec):
        # 空输出不能当成功：先翻倍 max_tokens 重试一次，仍为空就抛错，
        # 让该槽位进 failed 列表（之前空串被存成 1 字节文件，判题器无法判定）。
        for _ in range(2):
            text = call(args.key, args.model, rec["prompt"], max_tokens=args.max_tokens,
                        temperature=args.temperature)
            code = clean_code(text)
            if code.strip():
                return rec, code
            args.max_tokens = args.max_tokens * 2
        raise ValueError("empty generation after retry")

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
