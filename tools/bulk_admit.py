# -*- coding: utf-8 -*-
"""把自建语料走一遍官方"发布/准入"流程，使其可用于正式评测。

只对缺 publications 记录的语料执行；每道题都会真实跑参考解做校验
（validate_expected + verify_candidate），失败则记录原因、跳过。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import TESTCASES_DIR  # noqa: E402
from local.gen_testcases.corpus_io import publish_checked_cases  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="local/results/admission.jsonl")
    args = ap.parse_args()

    qids = []
    for p in sorted(TESTCASES_DIR.glob("*/cases.json")):
        try:
            qid = int(p.parent.name)
        except ValueError:
            continue
        if args.only and qid not in {int(x) for x in args.only.split(",")}:
            continue
        meta_path = p.parent / "meta.json"
        admitted = False
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                latest = (meta.get("publications") or [{}])[-1]
                admitted = latest.get("status") in ("verified", "legacy")
            except Exception:  # noqa: BLE001
                admitted = False
        if not admitted:
            qids.append(qid)
    if args.limit:
        qids = qids[: args.limit]
    print(f"待准入 {len(qids)} 题", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = fail = 0
    with out.open("a", encoding="utf-8") as fh:
        for i, qid in enumerate(qids, 1):
            p = TESTCASES_DIR / str(qid) / "cases.json"
            t0 = time.time()
            try:
                cases = json.loads(p.read_text(encoding="utf-8"))
                old = p.read_bytes()
                publish_checked_cases(p, cases, old, "bulk_admit", allow_unparsed=True)
                rec = {"qid": qid, "status": "ok", "seconds": round(time.time() - t0, 1)}
                ok += 1
            except Exception as exc:  # noqa: BLE001
                rec = {"qid": qid, "status": "fail", "error": f"{type(exc).__name__}: {exc}"[:300],
                       "seconds": round(time.time() - t0, 1)}
                fail += 1
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            if i % 20 == 0 or i == len(qids):
                print(f"[{i}/{len(qids)}] ok={ok} fail={fail} last={qid} {rec['seconds']}s", flush=True)
    print(f"完成: ok={ok} fail={fail}")


if __name__ == "__main__":
    main()
