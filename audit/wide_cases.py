# -*- coding: utf-8 -*-
"""Build the WIDE case set per problem: every available seed case, not just 30.

The production corpus truncates to `max_cases=30` (common.DEFAULT_MAX_CASES),
which discards 68% of the available seed cases. The audit needs the discarded
ones to answer "would more cases have caught this submission?".

Expected outputs are derived the same way the production pipeline derives them
-- from the Python reference solution -- and then corroborated by a few more
languages. A case survives only if every language that manages to run agrees.
Languages whose reference cannot compile at all (e.g. q47 C++ is a code
fragment) are detected and ignored rather than poisoning every case.

Results are cached per problem under local/results/wide_cases/<qid>.json,
because the wide set depends only on the problem, not on the submission.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from local.common import SEED_DIR, load_json, load_reference, load_snippet, save_json
from local.gen_testcases.design_cases import DESIGN_QIDS, design_seed_cases
from local.gen_testcases.differential import python_outputs
from local.harness.render import (extract_plain_entry, render_design_driver,
                                  render_plain_driver)
from local.harness.runner import run_submission
from local.harness.typespec import (DesignSig, PlainSig, drop_unrepresentable,
                                    parse_python_snippet)

WIDE_CACHE = Path(__file__).resolve().parents[1] / "results" / "wide_cases"
DEFAULT_CAP = 200          # effectively "all"; guards against pathological seeds
BROKEN_REF_RATIO = 0.5     # a language failing this share of cases is "broken"


def all_candidates(qid: int, cap: int = DEFAULT_CAP) -> tuple[list[dict], int]:
    """Every candidate case for a problem (no 30-case truncation), plus n_lcd."""
    if qid in DESIGN_QIDS:
        cases = list(design_seed_cases(qid))
        llm = SEED_DIR / f"llm_{qid}.json"
        if llm.exists():
            cases += load_json(llm)
        return cases[:cap], 0
    cases: list[dict] = []
    n_lcd = 0
    lcd = SEED_DIR / f"lcd_{qid}.json"
    if lcd.exists():
        cases += load_json(lcd)
        n_lcd = len(cases)
    else:
        ex = SEED_DIR / f"examples_{qid}.json"
        if ex.exists():
            cases += load_json(ex)
    llm = SEED_DIR / f"llm_{qid}.json"
    if llm.exists():
        cases += load_json(llm)
    return cases[:cap], min(n_lcd, cap)


def _run_lang(qid: int, lang: str, cases: list[dict], expected: list,
              backend: str) -> list[bool]:
    """Which cases this language's reference passes (expected = Python output)."""
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    user = load_reference(qid, lang)
    sub = [dict(c, expected=expected[i]) for i, c in enumerate(cases)]
    try:
        if qid in DESIGN_QIDS:
            drv = render_design_driver(lang, qid, user, sub)
        else:
            assert isinstance(sig, PlainSig)
            entry = extract_plain_entry(lang, load_snippet(qid, lang))
            drv = render_plain_driver(lang, sig, entry, sub, user, qid)
    except Exception:  # noqa: BLE001
        return [False] * len(cases)
    res = run_submission(lang, drv, limit=len(sub), backend=backend,
                         run_timeout_s=30)
    if res.status == "Accepted":
        return [True] * len(cases)
    if res.status == "Compile Error":
        return [False] * len(cases)
    # attribute per case: a plain verdict only tells us where it stopped
    out: list[bool] = []
    for i in range(len(cases)):
        one = [dict(cases[i], expected=expected[i])]
        try:
            if qid in DESIGN_QIDS:
                drv1 = render_design_driver(lang, qid, user, one)
            else:
                sig2 = parse_python_snippet(load_snippet(qid, "python3"))
                entry2 = extract_plain_entry(lang, load_snippet(qid, lang))
                drv1 = render_plain_driver(lang, sig2, entry2, one, user, qid)
            r1 = run_submission(lang, drv1, limit=1, backend=backend,
                                run_timeout_s=30)
            out.append(r1.status == "Accepted")
        except Exception:  # noqa: BLE001
            out.append(False)
    return out


def build_wide_cases(qid: int, backend: str = "docker",
                     verify_langs: tuple[str, ...] = ("cpp", "java"),
                     cap: int = DEFAULT_CAP, verbose: bool = False) -> dict:
    """Return {"qid", "cases", "n_candidates", "dropped": {...}, "voters": [...]}."""
    cand, n_lcd = all_candidates(qid, cap)
    sig = parse_python_snippet(load_snippet(qid, "python3"))
    cand, dropped_oom = drop_unrepresentable(sig, cand)
    if not cand:
        return {"qid": qid, "cases": [], "n_candidates": 0,
                "dropped": {"unrepresentable": len(dropped_oom)}, "voters": []}

    py = python_outputs(qid, cand, backend)
    keep = [i for i, o in enumerate(py) if o is not None]
    dropped_py = len(cand) - len(keep)
    cases = [dict(cand[i], expected=py[i]) for i in keep]
    expected = [c["expected"] for c in cases]

    voters = ["python3"]
    for lang in verify_langs:
        if not cases:
            break
        ok = _run_lang(qid, lang, cases, expected, backend)
        if not any(ok):
            if verbose:
                print(f"    q{qid} {lang}: reference never passes -> ignored")
            continue
        if sum(ok) / len(ok) < (1 - BROKEN_REF_RATIO):
            if verbose:
                print(f"    q{qid} {lang}: passes only {sum(ok)}/{len(ok)} "
                      f"-> treated as broken, ignored")
            continue
        voters.append(lang)
        cases = [c for c, k in zip(cases, ok) if k]
        expected = [c["expected"] for c in cases]
        if verbose:
            print(f"    q{qid} {lang}: kept {len(cases)} cases")

    return {
        "qid": qid,
        "cases": cases,
        "n_candidates": len(cand) + len(dropped_oom),
        "dropped": {"unrepresentable": len(dropped_oom), "python_failed": dropped_py},
        "voters": voters,
    }


def get_wide_cases(qid: int, backend: str = "docker", rebuild: bool = False,
                   verbose: bool = False) -> list[dict]:
    """Cached wide case set for a problem."""
    WIDE_CACHE.mkdir(parents=True, exist_ok=True)
    p = WIDE_CACHE / f"{qid}.json"
    if p.exists() and not rebuild:
        return load_json(p)["cases"]
    rec = build_wide_cases(qid, backend=backend, verbose=verbose)
    save_json(p, rec, indent=1)
    if verbose:
        print(f"  q{qid}: wide={len(rec['cases'])} candidates={rec['n_candidates']} "
              f"voters={rec['voters']} dropped={rec['dropped']}")
    return rec["cases"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="")
    ap.add_argument("--backend", default="docker")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    from local.common import load_ft_test_qids
    qids = ([int(x) for x in args.qids.split(",") if x.strip()]
            if args.qids else load_ft_test_qids())
    tot_c = tot_w = 0
    for q in qids:
        cs = get_wide_cases(q, args.backend, args.rebuild, args.verbose)
        from local.common import TESTCASES_DIR
        narrow_p = TESTCASES_DIR / str(q) / "cases.json"
        n = len(load_json(narrow_p)) if narrow_p.exists() else 0
        tot_c += n
        tot_w += len(cs)
        print(f"q{q:<5} narrow={n:3d}  wide={len(cs):4d}")
    print(f"\n合计 narrow={tot_c}  wide={tot_w}")


if __name__ == "__main__":
    main()
