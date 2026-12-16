"""Freeze the submissions used by the batch. Never fill a failure from gen_codes."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from local.common import LABEL_TO_KEY, LOCAL_DIR
from local.harness.identity import code_sha, normalize_code, result_errors
from local.tools.submission_format import adapt

RUNS = LOCAL_DIR / "results/runs"


def stage(root: Path, file: Path, model: str, attempt: int, records: list[dict]) -> int:
    data = json.loads(file.read_text(encoding="utf-8"))
    if data["model"] != model:
        raise ValueError(f"Wrong model in {file.name}")
    allowed = {(r["problem_id"], r["target_lang"]) for r in records}
    failed = {(r["problem_id"], r["target_lang"]) for r in data.get("failed", [])}
    if not failed <= allowed:
        raise ValueError("Failure outside batch")
    rows = []
    seen = set()
    for item in data["results"]:
        key = q, label = item["problem_id"], item["target_lang"]
        if key in seen or key in failed or key not in allowed or label not in LABEL_TO_KEY:
            raise ValueError(f"Unexpected or duplicate candidate {key}")
        seen.add(key)
        code = item["code"]
        if code and code.strip():
            text, kind = adapt(q, label, code)
            rows.append((q, model, label, attempt, normalize_code(text), code_sha(code), kind))
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "candidates.db")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS gen_codes(
            id INTEGER PRIMARY KEY, qid INTEGER, model_name TEXT, language TEXT,
            attempt_num INTEGER, code TEXT, raw_sha TEXT, adapter TEXT,
            UNIQUE(model_name,qid,language,attempt_num))""")
        db.executemany("""INSERT INTO gen_codes
            (qid, model_name, language, attempt_num, code, raw_sha, adapter)
            VALUES (?,?,?,?,?,?,?)""", rows)
    return len(rows)


def verdict(path: Path, code: str | None = None) -> str | None:
    """Only complete results count. For a source comparison verify the code too."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if result_errors(d):
            return None
        if code is not None and d["_identity"]["submission"]["sha"] != code_sha(code):
            return None
        return d["ac_status"]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def source_index(model, qids, languages, samples, legacy_db):
    """Resolve each source and verdict together, newest finished generation first.

    A failed planned slot cannot fall through to an older source.
    """
    pending = {(q, label, k) for q in qids for label in languages for k in range(1, samples + 1)}
    resolved = {}
    choices = []
    for status in (LOCAL_DIR / "results/batches").glob("*.status.json"):
        root = RUNS / status.name.removesuffix(".status.json")
        if not (root / "candidates.db").exists():
            continue
        info = json.loads(status.read_text(encoding="utf-8"))
        if (info.get("task") != "trans" and info.get("state") == "done"
                and model in info["models"]):
            choices.append((info["updated_at"], root, info))
    for _, root, info in sorted(choices, reverse=True) + [("", None, None)]:
        if not pending:
            break
        if root is None:
            selected = pending.copy()
            dbfile = legacy_db
            results = LOCAL_DIR / "results/all_models"
        else:
            qs = set(info["qids"])
            selected = {(q, l, k) for q, l, k in pending if q in qs and
                        l in info["languages"] and k <= info["models"][model]["samples"]}
            dbfile = root / "candidates.db"
            results = root / "models"
        if not selected:
            continue
        pending -= selected
        with closing(sqlite3.connect(dbfile.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            for q, label, k, code in db.execute(
                    "SELECT qid,language,attempt_num,code FROM gen_codes WHERE model_name=? "
                    "AND attempt_num<=? ORDER BY id DESC", (model, samples)):
                slot = q, label, k
                if slot not in selected or not code:
                    continue
                selected.remove(slot)
                lang = LABEL_TO_KEY[label]
                path = results / model / "results" / str(q) / f"{q}_{lang}_{k}.json"
                resolved[slot] = (code, verdict(path, code))
    return resolved
