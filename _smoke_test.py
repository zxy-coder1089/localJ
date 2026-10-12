# -*- coding: utf-8 -*-
"""Dev smoke test: render + run drivers for a set of problems/languages with
reference solutions as the user code. Usage (from repo root):

    python local/_smoke_test.py [--qids 40,47,624] [--langs python3,cpp] [--cases 5] [--all]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root
from local.common import (SEED_DIR, load_json, load_reference, load_snippet,
                          load_ft_test_qids)
from local.harness.render import (extract_plain_entry, render_design_driver,
                                  render_plain_driver)
from local.harness.output_drivers import render_output_driver
from local.harness.output_protocol import OutputVerifier
from local.harness.runner import run_submission
from local.harness.typespec import DesignSig, PlainSig, parse_python_snippet

LANGS = ["python3", "c", "cpp", "csharp", "java", "javascript", "golang", "rust"]


def seed_cases(qid: int, n: int) -> list[dict]:
    from local.gen_testcases.design_cases import DESIGN_QIDS, design_seed_cases
    from local.harness.typespec import drop_unrepresentable, parse_python_snippet
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    if qid in DESIGN_QIDS:
        cases = design_seed_cases(qid)
    else:
        cases = []
        for prefix in (f"lcd_{qid}", f"examples_{qid}", f"llm_{qid}"):
            p = SEED_DIR / f"{prefix}.json"
            if not p.exists():
                continue
            got = load_json(p)
            if got:
                cases = got
                break
    # Apply the same int32 guard the production pipeline and judge use, so this
    # smoke test exercises what real judging does instead of raw seed values.
    cases, _dropped = drop_unrepresentable(sig, cases)
    return cases[:n]


def run_plain(qid: int, lang: str, n_cases: int, backend: str) -> str:
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    assert isinstance(sig, PlainSig), f"qid {qid} is not a plain problem"
    cases = seed_cases(qid, n_cases)
    if not cases:
        return "NO_CASES"
    entry = extract_plain_entry(lang, load_snippet(qid, lang))
    drv = render_output_driver(lang, sig, entry, cases, load_reference(qid, lang))
    res = run_submission(lang, drv, limit=len(cases), backend=backend,
                         output_verifier=OutputVerifier(qid, cases, signature=sig))
    return f"{res.status:18s} exit={res.exit_code} failed={res.failed_case} " \
           f"rt={res.runtime_ms:.0f}ms" + (
        f"\n        {res.log[:400]}" if res.status != "Accepted" else "")


def run_design(qid: int, lang: str, backend: str) -> str:
    from local.gen_testcases.design_cases import design_seed_cases
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    assert isinstance(sig, DesignSig), f"qid {qid} is not a design problem"
    cases = design_seed_cases(qid)
    drv = render_output_driver(lang, sig, {}, cases, load_reference(qid, lang))
    res = run_submission(lang, drv, limit=len(cases), backend=backend,
                         output_verifier=OutputVerifier(qid, cases, signature=sig))
    return f"{res.status:18s} exit={res.exit_code} failed={res.failed_case} " \
           f"rt={res.runtime_ms:.0f}ms" + (
        f"\n        {res.log[:400]}" if res.status != "Accepted" else "")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="40,47,624,1")
    ap.add_argument("--langs", default=",".join(LANGS))
    ap.add_argument("--cases", type=int, default=5)
    ap.add_argument("--design", action="store_true")
    ap.add_argument("--backend", default="host", choices=["host", "docker"])
    args = ap.parse_args()
    qids = [int(x) for x in args.qids.split(",") if x.strip()]
    langs = [x for x in args.langs.split(",") if x.strip()]
    for qid in qids:
        print(f"== qid {qid} ==")
        for lang in langs:
            try:
                if args.design:
                    out = run_design(qid, lang, args.backend)
                else:
                    out = run_plain(qid, lang, args.cases, args.backend)
            except Exception as e:  # noqa: BLE001
                out = f"RENDER/EXEC ERROR: {type(e).__name__}: {e}"
            print(f"  {lang:11s} {out}")


if __name__ == "__main__":
    main()
