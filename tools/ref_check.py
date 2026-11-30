# -*- coding: utf-8 -*-
"""Check one candidate reference solution against the full corpus.

This is the loop-closer for "让 Agent 自己写参考解" workflow (仓颉 / ArkTS 等
新语言的参考解不存在，需要生成后再验证)。它只做一件事：

    把一个候选文件按生产判题口径跑一遍，返回 Accepted / 否则给出**第一处**
    不一致的用例输入、期望值、实际值，供 Agent 修复。

与 judge_one 的差别：不写结果文件、不算身份、不截断语料、默认跑全部用例。

用法：
    python -m local.tools.ref_check --qid 40 --lang cangjie --file path/to/sol.cj
    python -m local.tools.ref_check --qid 40 --lang arkts  --file path/sol.ts --json

退出码：0 = Accepted，1 = 其他（WA/CE/RE/TLE），2 = 参数或环境错误。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import KEY_TO_LABEL, load_snippet  # noqa: E402
from local.harness.output_drivers import render_output_driver  # noqa: E402
from local.harness.output_protocol import OutputVerifier  # noqa: E402
from local.harness.render import build_entries, extract_plain_entry  # noqa: E402
from local.harness.runner import run_submission  # noqa: E402
from local.harness.typespec import (  # noqa: E402
    DesignSig,
    PlainSig,
    drop_unrepresentable,
    parse_python_snippet,
)
from local.judge import load_cases  # noqa: E402

LIMIT = 400  # characters kept per value in the report


def _short(value) -> str:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return text if len(text) <= LIMIT else text[:LIMIT] + f"... ({len(text)} chars)"


def check(qid: int, lang: str, path: Path, *, max_cases: int | None,
          run_timeout_s: int = 10) -> dict:
    label = KEY_TO_LABEL[lang]
    code = path.read_text(encoding="utf-8", errors="replace")
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    cases = load_cases(qid)
    if cases is None:
        return {"qid": qid, "lang": lang, "status": "NO_CORPUS", "error": f"no corpus for qid {qid}"}

    cases, dropped = drop_unrepresentable(sig, cases, build_entries(qid))
    if max_cases:
        cases = cases[:max_cases]
    if not cases:
        return {"qid": qid, "lang": lang, "status": "NO_CASES",
                "error": f"all cases unrepresentable ({len(dropped)} dropped)"}

    entry = {} if isinstance(sig, DesignSig) else extract_plain_entry(lang, load_snippet(qid, lang))
    try:
        driver = render_output_driver(lang, sig, entry, cases, code, qid=qid)
    except Exception as error:  # noqa: BLE001
        return {"qid": qid, "lang": lang, "status": "RENDER_ERROR",
                "error": f"{type(error).__name__}: {error}"}

    verifier = OutputVerifier(qid, cases, signature=sig)
    base_equal = verifier.equal
    mismatch: dict = {}

    def equal(got, expected):
        ok = base_equal(got, expected)
        if not ok and not mismatch:
            # equal() 在 compare() 里针对"当前"事件调用，position 尚未自增；
            # 之前用 position-1，报出来的 case/args 会与 expected/actual 错位。
            index = None
            if 0 <= verifier.position < len(verifier.events):
                index = verifier.events[verifier.position][0]
            if index is None:
                index = next((i for i, c in enumerate(cases) if c.get("expected") != got), 0)
            case = cases[index] if 0 <= index < len(cases) else {}
            mismatch.update(case=index, expected=expected, actual=got,
                            args=case.get("args", case.get("ops")))
        return ok

    verifier.equal = equal
    result = run_submission(lang, driver, limit=len(cases), backend="docker",
                            run_timeout_s=run_timeout_s, output_verifier=verifier)
    out = {"qid": qid, "lang": lang, "label": label,
           "status": result.status,
           "correct": result.total_correct, "total": len(cases),
           "dropped_unrepresentable": len(dropped),
           "driver_bytes": len(driver.encode("utf-8"))}
    if result.status != "Accepted":
        out["error"] = (result.log or result.stderr or "")[:1500]
        if mismatch:
            out["first_mismatch"] = {
                "case": mismatch.get("case"),
                "args": _short(mismatch.get("args")),
                "expected": _short(mismatch.get("expected")),
                "actual": _short(mismatch.get("actual")),
            }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="judge one reference candidate")
    ap.add_argument("--qid", type=int, required=True)
    ap.add_argument("--lang", required=True, choices=sorted(KEY_TO_LABEL))
    ap.add_argument("--file", required=True)
    ap.add_argument("--max-cases", type=int, default=0)
    ap.add_argument("--timeout", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    path = Path(args.file)
    if not path.is_file():
        print(json.dumps({"status": "NO_FILE", "error": str(path)}, ensure_ascii=False))
        return 2
    report = check(args.qid, args.lang, path, max_cases=args.max_cases or None,
                   run_timeout_s=args.timeout)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(f"q{report['qid']} {report['label']}: {report['status']} "
              f"{report.get('correct', 0)}/{report.get('total', 0)}")
        if report.get("first_mismatch"):
            m = report["first_mismatch"]
            print(f"  first failing case #{m['case']}")
            print(f"  args    : {m['args']}")
            print(f"  expected: {m['expected']}")
            print(f"  actual  : {m['actual']}")
        if report.get("error"):
            print("  log:", report["error"][:800])
    return 0 if report["status"] == "Accepted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
