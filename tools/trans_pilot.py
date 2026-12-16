# -*- coding: utf-8 -*-
"""批量翻译生成：把源语言代码翻成目标语言（调 API，并发）。

与 gen_pilot 的分工：
  * gen_pilot  题库 -> 生成代码（records 自带 prompt）
  * trans_pilot records 自带 prompt + (qid, src, tgt, attempt)，只负责调模型和落盘

输出文件名遵循 local/judge.py 的翻译约定：
    Submit_Trans/<batch>/codes/<qid>_<src>_<tgt>_<attempt>.txt
（judge.py -submit_trans 用扁平目录 glob *.txt，所以不要按题号建子目录。）

用法:
    python -m local.tools.trans_pilot --key sk-xxx --model kimi-k2.5 \
        --records local/results/batches/<batch>.trans.jsonl \
        --out-dir Submit_Trans/<batch>/codes --workers 4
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

from local.tools.submission_format import adapt
from local.common import KEY_TO_LABEL  # noqa: E402
from local.tools.gen_pilot import clean_code, call  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--records", required=True, help="jsonl：qid/src/tgt/attempt/prompt")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--force", action="store_true", help="已有译文也重新翻译")
    args = ap.parse_args()

    records = [json.loads(line) for line in
               Path(args.records).read_text(encoding="utf-8").splitlines() if line.strip()]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 断点续跑：已有的译文文件直接跳过（判题侧本来就按文件存在跳过）
    def fname(rec: dict) -> str:
        src_label = KEY_TO_LABEL.get(rec["src"], rec["src"])
        tgt_label = KEY_TO_LABEL.get(rec["tgt"], rec["tgt"])
        return f"{rec['qid']}_{src_label}_{tgt_label}_{rec['attempt']}.txt"

    if not args.force:
        before = len(records)
        records = [r for r in records if not (out_dir / fname(r)).exists()]
        print(f"待翻译 {len(records)} 条（已存在 {before - len(records)} 条跳过）-> {out_dir}", flush=True)
    else:
        print(f"待翻译 {len(records)} 条 -> {out_dir}", flush=True)
    if not records:
        print("全部已存在，无需调用模型")
        return

    results, failed = [], []
    t0 = time.time()

    def work(rec: dict) -> tuple[dict, str]:
        # 空输出不能当成功：翻倍重试一次，仍为空就进 failed（与 gen_pilot 一致）
        budget = args.max_tokens
        for _ in range(2):
            text = call(args.key, args.model, rec["prompt"], max_tokens=budget,
                        temperature=args.temperature)
            code = clean_code(text)
            if code.strip():
                return rec, code
            budget *= 2
        raise ValueError("empty translation after retry")

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(work, r): r for r in records}
        for i, fut in enumerate(as_completed(futs), 1):
            rec = futs[fut]
            name = fname(rec)
            try:
                _, code = fut.result()
                raw_dir = out_dir.parent.parent / "raw" / out_dir.name
                if out_dir.parent.name != "codes":
                    raw_dir = out_dir / "raw"
                raw_dir.mkdir(parents=True, exist_ok=True)
                (raw_dir / name).write_text(code, encoding="utf-8")
                submitted, kind = adapt(rec["qid"], rec["tgt"], code)
                (out_dir / name).write_text(submitted, encoding="utf-8")
                results.append({"qid": rec["qid"], "src": rec["src"], "tgt": rec["tgt"],
                                "attempt": rec["attempt"], "file": name, "adapter": kind})
            except Exception as exc:  # noqa: BLE001
                failed.append({"qid": rec["qid"], "src": rec["src"], "tgt": rec["tgt"],
                               "attempt": rec["attempt"], "error": f"{type(exc).__name__}: {exc}"})
            if i % 20 == 0:
                print(f"  {i}/{len(records)} 用时 {time.time() - t0:.0f}s 失败 {len(failed)}", flush=True)

    summary = {"model": args.model, "total": len(records), "ok": len(results), "failed": failed}
    (out_dir / (Path(args.records).stem + ".report.json")).write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    print(f"完成：成功 {len(results)}，失败 {len(failed)}，用时 {time.time() - t0:.0f}s")
    if not results and not os.environ.get("MCI_BATCH_ROOT"):
        raise SystemExit("全部翻译失败")


if __name__ == "__main__":
    main()
