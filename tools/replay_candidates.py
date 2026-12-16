"""Paired Docker replay from stored artifacts, without database writes or model calls."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile

from local.common import LOCAL_DIR, KEY_TO_LABEL, LABEL_TO_KEY
from local.harness.identity import code_sha, result_errors
from local.judge import judge_one, parse_code_filename
from local.tools.submission_format import adapt


def read_candidates(args):
    if args.trans:
        base = LOCAL_DIR / "results/trans" / args.trans / "codes"
        for model in args.models:
            for q in args.qids:
                for f in sorted((base / model).glob(f"{q}_*.txt")):
                    meta = parse_code_filename(f.name)
                    if not meta or meta["task"] != "trans" or meta["tgt"] not in args.targets:
                        continue
                    if args.sources and meta["src"] not in args.sources:
                        continue
                    yield model, f.name, f.read_text(encoding="utf-8")
    else:
        for f in args.generation:
            data = json.loads(f.read_text(encoding="utf-8"))
            model = data["model"]
            if args.models and model not in args.models:
                continue
            for row in data["results"]:
                q, label = row["problem_id"], row["target_lang"]
                if q in args.qids and LABEL_TO_KEY[label] in args.targets:
                    yield model, f"{q}_{label}_{args.attempt}.txt", row["code"]


def replay(item):
    model, filename, raw = item
    meta = parse_code_filename(filename)
    key = meta.get("tgt") or meta["lang"]
    fixed, kind = adapt(meta["qid"], key, raw)
    row = dict(model=model, file=filename, adapter=kind, raw_sha=code_sha(raw),
               submitted_sha=code_sha(fixed))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / filename
        for version, text in (("raw", raw), ("adapted", fixed)):
            if version == "adapted" and fixed == raw:
                row[version] = row["raw"]
                continue
            path.write_text(text, encoding="utf-8")
            try:
                result = judge_one(path, meta["task"], 30 if meta["task"] == "trans" else 100, "docker")
                errors = result_errors(result)
                if errors:
                    detail = result.get("_meta", {})
                    raise ValueError(f"{errors}: {detail.get('asan_error') or detail.get('error')}")
                row[version] = {k: result[k] for k in ("ac_status", "total_correct", "total_testcases")}
            except Exception as exc:
                row[version] = {"ac_status": "unavailable", "error": str(exc)[:300]}
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    inputs = p.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--trans")
    inputs.add_argument("--generation", type=Path, nargs="+")
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--models", nargs="+", default=[])
    p.add_argument("--qids", type=int, nargs="+", required=True)
    p.add_argument("--targets", choices=list(KEY_TO_LABEL), nargs="+", required=True)
    p.add_argument("--sources", choices=list(KEY_TO_LABEL), nargs="+")
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.trans and not args.models:
        p.error("translation requires --models")
    items = list(read_candidates(args))
    if not items or len({x[:2] for x in items}) != len(items):
        p.error("no matches or duplicate slots (supply one attempt per model)")
    counts = Counter()
    with args.out.open("x", encoding="utf-8") as out, ThreadPoolExecutor(args.workers) as pool:
        for row in pool.map(replay, items):
            print(json.dumps(row), file=out, flush=True)
            counts[row["raw"]["ac_status"], row["adapted"]["ac_status"]] += 1
    print(dict(counts))
    if any("unavailable" in pair for pair in counts):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
