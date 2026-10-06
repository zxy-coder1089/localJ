# -*- coding: utf-8 -*-
"""Assemble the final test corpus and run the golden-standard self-check.

  1. Reads local/results/differential.json (the per-problem accepted cases).
  2. Writes testcases/<qid>/cases.json (+ meta) for every problem.
  3. Golden check: every available reference solution must pass its own
     language's final driver. Two verdicts are reported per (problem, language):
     against the cases the language voted for, and against the FULL corpus.
     The full-corpus verdict is what catches invalid cases -- a language that
     never voted would otherwise never be executed at all.

Usage (from repo root):
    python -m local.gen_testcases.validate --max_workers 4
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from local.common import (LANGS, TESTCASES_DIR, load_json, load_reference,
                          load_snippet, save_json)
from local.gen_testcases.design_cases import DESIGN_QIDS
from local.harness.render import (extract_plain_entry, render_design_driver,
                                  render_plain_driver)
from local.harness.runner import run_submission
from local.harness.typespec import DesignSig, PlainSig, parse_python_snippet


def assemble(differential_file: Path) -> dict[int, list[dict]]:
    results = load_json(differential_file)
    corpus: dict[int, list[dict]] = {}
    for r in results:
        if not r.get("ok") or not r.get("cases"):
            print(f"qid {r['qid']}: skipped ({r.get('reason', 'no cases')})")
            continue
        corpus[int(r["qid"])] = r["cases"]
    for qid, cases in sorted(corpus.items()):
        d = TESTCASES_DIR / str(qid)
        save_json(d / "cases.json", cases, indent=1)
        save_json(d / "meta.json", {
            "source": "LeetCodeDataset" if qid not in DESIGN_QIDS and
                       (Path(f"local/testcases/_seed/lcd_{qid}.json").exists())
                       else "official-examples",
            "n_cases": len(cases),
        }, indent=1)
        print(f"qid {qid}: {len(cases)} final cases -> {d}")
    return corpus


def _run_reference(qid: int, lang: str, cases: list[dict], backend: str):
    """Render the language's reference against `cases` and run it."""
    if qid in DESIGN_QIDS:
        drv = render_design_driver(lang, qid, load_reference(qid, lang), cases)
    else:
        sig = parse_python_snippet(load_snippet(qid, "python3"))
        assert isinstance(sig, PlainSig)
        entry = extract_plain_entry(lang, load_snippet(qid, lang))
        drv = render_plain_driver(lang, sig, entry, cases,
                                  load_reference(qid, lang), qid)
    return run_submission(lang, drv, limit=len(cases), backend=backend,
                          run_timeout_s=30)


def golden_one(qid: int, lang: str, cases: list[dict], backend: str) -> dict:
    """Golden self-check for one (problem, language).

    Two independent verdicts are recorded:

    * ``status``      -- the reference against the cases this language *voted
      for* (the original semantics; a reference is not required to pass cases it
      disagreed with during differential validation).
    * ``status_full`` -- the same reference against the **entire** final corpus.
      The old check only did the former, which made it structurally blind: a
      language that never voted was never executed at all, so a corpus case only
      Python/JavaScript could represent surfaced as a benign NO_VOTE instead of
      as a failure. ``status_full`` closes that blind spot.
    """
    n_cases = len(cases)
    voted_cases = [c for c in cases if lang in c.get("votes", ["python3"])]
    out = {"qid": qid, "lang": lang, "status": "NO_VOTE", "error": "",
           "n_cases": n_cases, "n_voted": len(voted_cases),
           "status_full": "", "error_full": "", "failed_case_full": None}

    # --- full-corpus check (always attempted, even when the language has no vote)
    if n_cases:
        try:
            res = _run_reference(qid, lang, cases, backend)
            out["status_full"] = res.status
            out["failed_case_full"] = res.failed_case
            if res.status != "Accepted":
                out["error_full"] = res.log[:400]
        except Exception as e:  # noqa: BLE001
            out["status_full"] = "RENDER_ERROR"
            out["error_full"] = f"{type(e).__name__}: {e}"

    # --- voted-cases check (original semantics)
    if not voted_cases:
        out["error"] = out["error_full"] or "no case carries this language's vote"
        return out
    try:
        res = _run_reference(qid, lang, voted_cases, backend)
        out["status"] = res.status
        out["error"] = res.log[:400] if res.status != "Accepted" else ""
    except Exception as e:  # noqa: BLE001
        out["status"] = "RENDER_ERROR"
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--differential", default="local/results/differential.json")
    ap.add_argument("--max_workers", type=int, default=4)
    ap.add_argument("--backend", default="docker")
    ap.add_argument("--out", default="local/results/golden_check.json")
    args = ap.parse_args()

    corpus = assemble(Path(args.differential))
    tasks = [(q, lang) for q in sorted(corpus) for lang in LANGS]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # incremental append: a killed run loses nothing
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                r = json.loads(line)
                done.add((r["qid"], r["lang"]))
    remaining = [t for t in tasks if t not in done]
    print(f"{len(done)} already done, {len(remaining)} to run")
    with ThreadPoolExecutor(max_workers=args.max_workers) as ex:
        for r in ex.map(lambda t: golden_one(t[0], t[1], corpus[t[0]], args.backend),
                        remaining):
            print(f"{r['qid']:>5} {r['lang']:11s} {r['status']}", flush=True)
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    results = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]

    bad = [r for r in results if r["status"] != "Accepted"]
    bad_full = [r for r in results if r.get("status_full") not in ("", "Accepted")]
    print(f"\ngolden check (voted cases only): "
          f"{len(results) - len(bad)}/{len(results)} accepted")
    for r in bad:
        print(f"  VOTED-{r['status']:<12} {r['qid']} {r['lang']:11s} {r['error'][:110]}")
    print(f"\ngolden check (FULL corpus): "
          f"{len(results) - len(bad_full)}/{len(results)} accepted")
    for r in bad_full:
        print(f"  FULL-{r.get('status_full',''):<13} {r['qid']} {r['lang']:11s} "
              f"case={r.get('failed_case_full')} {r.get('error_full', '')[:110]}")
    if bad_full:
        print("\nFULL-corpus failures mean the corpus, not the model, is suspect: "
              "a valid case must be passable by every reference that can express it.")


if __name__ == "__main__":
    main()
