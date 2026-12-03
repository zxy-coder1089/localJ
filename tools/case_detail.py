# -*- coding: utf-8 -*-
"""定位一份译文/生成代码的**第一个失败用例**，并给出期望输出与实际输出。

为什么单独写：judge_one 只回聚合结果（AC/WA + correct/total），不存逐用例明细；
改 judge.py 会改变判题闭包指纹、让全库历史结果失效。所以这里复用它的
cases_override 能力逐用例判，只对单个槽位按需执行。

用法:
    python -m local.tools.case_detail --qid 40 --lang cangjie \
        --file local/results/trans/<batch>/codes/<model>/40_Python3_Cangjie_1.txt
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.judge import judge_one, load_cases  # noqa: E402
from local.lab.behavior import observe  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", type=int, required=True)
    ap.add_argument("--lang", required=True, help="目标语言 key（cangjie/rust/...）")
    ap.add_argument("--file", required=True)
    ap.add_argument("--task", default="trans")
    ap.add_argument("--max-cases", type=int, default=30)
    ap.add_argument("--timeout", type=int, default=5)
    args = ap.parse_args()

    code_path = Path(args.file)
    if not code_path.is_file():
        raise SystemExit(f"文件不存在：{code_path}")
    code = code_path.read_text(encoding="utf-8", errors="replace")
    cases = (load_cases(args.qid) or [])[: args.max_cases]

    # 1) 整体判一次：拿到状态与计数；编译错误直接带出编译器信息
    full = judge_one(code_path, args.task, args.max_cases, "docker", args.timeout)
    meta = full.pop("_meta", {}) or {}
    result = {
        "qid": args.qid,
        "lang": args.lang,
        "status": full.get("ac_status"),
        "correct": full.get("total_correct", 0),
        "total": full.get("total_testcases", 0),
        "cases": len(cases),
        "first_fail": None,
    }
    if result["status"] == "Compile Error":
        result["compile_error"] = (meta.get("error") or "")[:4000]
        print(json.dumps(result, ensure_ascii=False))
        return

    # 2) 逐用例判，找第一个非 Accepted
    for index, case in enumerate(cases, 1):
        out = judge_one(code_path, args.task, 1, "docker", args.timeout,
                        cases_override=[case])
        if out.get("ac_status") == "Accepted":
            continue
        actual = None
        kind = None
        try:
            outcome = observe(args.qid, args.lang, code, case)
            actual = outcome.get("value")
            kind = outcome.get("kind")
        except Exception as exc:  # noqa: BLE001
            kind = "observe_error"
            actual = f"{type(exc).__name__}: {exc}"[:300]
        result["first_fail"] = {
            "index": index,
            "status": out.get("ac_status"),
            "kind": kind,
            "args": case.get("args"),
            "expected": case.get("expected"),
            "actual": actual,
        }
        break

    print(json.dumps(result, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
