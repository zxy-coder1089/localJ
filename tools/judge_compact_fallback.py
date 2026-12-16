# -*- coding: utf-8 -*-
"""C/C++ 兜底判题：主判题器编译器内存耗尽时，改用紧凑判题器。

背景：单条用例 >1MB 的题（题库里 72 道）驱动源码达数 MB，3GB 容器里
gcc 被 OOM kill，主判题器抛 InfrastructureError。这里用 token 流解码的
紧凑驱动代替字面量驱动，单独输出 .compact.diagnostic 供排查。
它不具备主判题器的完整校验信息，不写入正式分数。

用法:
  python -m local.tools.judge_compact_fallback --models kimi-k2.5 --qids-file tmp/eval500_qids.txt
  python -m local.tools.judge_compact_fallback --models X --qids 2672 --langs c,cpp
"""
from __future__ import annotations

import argparse, json, sys
from argparse import Namespace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.dashboard.scripts.judge_all_models import (
    OUT_ROOT, parse_code_filename, result_path, _slot_identity, _judge_fingerprint,
)
from local.harness.identity import identity_sha
import local.tools.compact_judge as CJ
import local.tools.compact_judge_c as CJC

LANG_KEY = {"C": "c", "C++": "cpp"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--qids", default="")
    ap.add_argument("--qids-file", default="")
    ap.add_argument("--langs", default="c,cpp")
    ap.add_argument("--max-cases", type=int, default=100)
    ap.add_argument("--run-timeout", type=int, default=5)
    ap.add_argument("--attempt", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    if args.qids_file:
        qids = [int(x) for x in Path(args.qids_file).read_text(encoding="utf-8").split(",") if x.strip()]
    else:
        qids = [int(x) for x in args.qids.split(",") if x.strip()]
    want = {x.strip() for x in args.langs.split(",") if x.strip()}
    ns = Namespace(max_cases=args.max_cases, run_timeout_s=args.run_timeout,
                   attempt=args.attempt, qids=",".join(map(str, qids)))

    done = skipped = failed = 0
    for model in [m for m in args.models.split(",") if m]:
        out_dir = OUT_ROOT / model / "results"
        codes_dir = OUT_ROOT / model / "codes"
        todo = []
        for lang, key in LANG_KEY.items():
            if key not in want:
                continue
            for q in qids:
                f = codes_dir / f"{q}_{lang}_{args.attempt}.txt"
                if not f.exists():
                    continue
                meta = parse_code_filename(f.name)
                if not meta:
                    continue
                rp = result_path(out_dir, meta, meta["task"])
                if rp.exists():
                    skipped += 1
                    continue
                todo.append((f, rp, meta, lang))
        if args.limit:
            todo = todo[: args.limit]
        print(f"[{model}] 兜底待判 {len(todo)}（已有 {skipped}）", flush=True)

        for f, rp, meta, lang in todo:
            try:
                before = _slot_identity(rp, meta["qid"], ns, f)
                code = f.read_text(encoding="utf-8")
                judge = CJC.judge if lang == "C" else CJ.judge
                r = judge(meta["qid"], code)
                status = r.get("status") or "Unknown"
                # 紧凑判题器的状态名映射到判题器标准口径
                status = {"CompileOrRunError": "Compile Error",
                          "WrongAnswer": "Wrong Answer", "OutputCountMismatch": "Wrong Answer"}.get(status, status)
                total = r.get("n") or 0
                correct = total if status == "Accepted" else int(r.get("case", 0))
                out = {
                    "state": "INCOMPLETE",
                    "ac_status": status,
                    "total_correct": correct,
                    "total_testcases": total,
                    "_meta": {"judged_by": "compact_fallback", "detail": str(r.get("detail", ""))[:200]},
                }
                # Compact diagnostics lack the supervisor and sanitizer evidence.
                # They must never be counted as canonical batch results.
                rp = rp.with_suffix(".compact.diagnostic")
                out["_identity"] = before
                out["_identity_sha"] = identity_sha(before)
                out["_judge_version"] = _judge_fingerprint()
                out["_config"] = {"max_cases": args.max_cases, "run_timeout_s": args.run_timeout,
                                  "attempt": meta["cand"], "corpus_cases": total}
                out["_recorded_at"] = datetime.now().isoformat(timespec="seconds")
                rp.parent.mkdir(parents=True, exist_ok=True)
                tmp = rp.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
                tmp.replace(rp)
                done += 1
                print(f"  q{meta['qid']} {lang}: {status}", flush=True)
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f"  q{meta['qid']} {lang}: 失败 {type(e).__name__}: {str(e)[:120]}", flush=True)
    print(json.dumps({"done": done, "failed": failed, "skipped": skipped}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
