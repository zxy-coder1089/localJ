"""Freeze one locally accepted reference per (question, source language)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from pathlib import Path

from local.common import (DEFAULT_MAX_CASES, KEY_TO_LABEL, REFERENCE_ATTEMPT_OVERRIDE,
                          REFERENCE_DIR)
from local.harness import identity, runner
from local.harness.output_protocol import PROTOCOL
from local.harness.supervised_runner import SUPERVISOR_PROTOCOL
from local.judge import judge_one, parse_code_filename, result_path

MODE = "verified_reference"
TIMEOUT = 5


def candidate(db, qid, src):
    """Use the project's corrected answer number in both reference stores."""
    label = KEY_TO_LABEL[src]
    attempt = REFERENCE_ATTEMPT_OVERRIDE.get((qid, src), 1)
    path = REFERENCE_DIR / str(qid) / f"{qid}_{label}_ans{attempt}.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8"), f"solutions/reference/{qid}/{path.name}"
    if db is not None:
        row = db.execute(
            'SELECT id, code FROM "references" WHERE qid=? AND language=? AND attempt_num=? '
            'ORDER BY id LIMIT 1', (qid, label, attempt)).fetchone()
        if row:
            return row[1], f"mcibench.db/references/{row[0]} (ans{attempt})"
    return None, None


def verify(item, directory):
    qid, src, code, origin = item
    label = KEY_TO_LABEL[src]
    record = dict(qid=qid, src=label, origin=origin)
    if isinstance(code, Exception):
        return None, dict(record, reason="read_error", detail=type(code).__name__)
    if not isinstance(code, str) or not code.strip():
        return None, dict(record, reason="missing")
    data = code.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    path = directory / f"{qid}_{label}_1.txt"
    path.write_bytes(data)
    record.update(sha256=hashlib.sha256(data).hexdigest(), snapshot=path.name)
    if identity.corpus_admission(qid) != "verified":
        return None, dict(record, reason="unverified_corpus")
    record.update(corpus_sha256=identity.corpus_content_sha(qid),
                  template=identity.template_sha(qid, src))
    try:
        result = judge_one(path, "gen", DEFAULT_MAX_CASES, "docker", run_timeout_s=TIMEOUT)
    except runner.InfrastructureError as exc:
        detail = "compiler_memory" if "compiler memory exhaustion" in str(exc) else "infrastructure"
        return None, dict(record, reason="judge_error", detail=detail)
    except Exception as exc:
        return None, dict(record, reason="judge_error", detail=type(exc).__name__)
    record["result"] = result
    policy = {"slot": {"lang": src}, "config": {"asan_confirm": True,
              "output_protocol": PROTOCOL, "supervisor_protocol": SUPERVISOR_PROTOCOL}}
    errors = identity.result_errors(result, policy)
    if errors or result.get("ac_status") != "Accepted":
        return None, dict(record, reason="rejected", detail=", ".join(errors) or result.get("ac_status"))
    if (path.read_bytes() != data or not record["corpus_sha256"]
            or identity.corpus_content_sha(qid) != record["corpus_sha256"]
            or identity.corpus_admission(qid) != "verified"
            or identity.template_sha(qid, src) != record["template"]):
        return None, dict(record, reason="inputs_changed")
    return data.decode("utf-8"), record


def prepare(work: Path, database: Path, qids, src_keys, status):
    directory = work / "references"
    directory.mkdir()
    total = len(qids) * len(src_keys)
    status.set(stage="references", source_mode=MODE, reference_total=total,
               reference_done=0, message="正在用本地判题器验证共用参考源码")
    image = identity.image_digest()
    manifest = dict(source_mode=MODE, image=image, judge=dict(identity.judge_source_closure()),
                    max_cases=DEFAULT_MAX_CASES, run_timeout_s=TIMEOUT, entries=[])
    sources = {}
    summary = dict(total=total, verified=0, skipped=[])
    connection = (closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True))
                  if database.is_file() else nullcontext(None))
    with connection as db:
        items = []
        for q in qids:
            for src in src_keys:
                try:
                    items.append((q, src, *candidate(db, q, src)))
                except (OSError, UnicodeError, sqlite3.Error) as exc:
                    items.append((q, src, exc, None))
    previous = runner.DOCKER_IMAGE
    try:
        runner.DOCKER_IMAGE = image
        with ThreadPoolExecutor(max_workers=3) as pool:
            for i, (code, record) in enumerate(pool.map(lambda x: verify(x, directory), items), 1):
                q, src = items[i - 1][:2]
                manifest["entries"].append(record)
                if code is None:
                    summary["skipped"].append({k: record[k] for k in ("qid", "src", "reason", "detail")
                                               if k in record})
                else:
                    sources[q, src] = code
                    summary["verified"] += 1
                if i % 10 == 0 or i == total:
                    status.set(reference_done=i, reference_verified=summary["verified"])
    finally:
        runner.DOCKER_IMAGE = previous
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    status.set(references=summary, message=f"参考源码验证通过 {len(sources)}/{total}")
    return sources, summary, [{k: entry[k] for k in ("qid", "src", "origin", "sha256")}
                              for entry in manifest["entries"] if "reason" not in entry]


def judge_targets(code_root, result_root, sources, status, model):
    """Keep one infrastructure failure from invalidating all other translations."""
    def check(path):
        meta = parse_code_filename(path.name)
        if not meta or meta["task"] != "trans" or (meta["qid"], meta["src"]) not in sources:
            raise ValueError(f"Unexpected translation file: {path.name}")
        try:
            result = judge_one(path, "trans", DEFAULT_MAX_CASES, "docker", run_timeout_s=TIMEOUT)
        except runner.InfrastructureError as exc:
            result = dict(state="INCOMPLETE", ac_status=None, _meta={"error": str(exc)[:500]})
        result["reference_sha256"] = hashlib.sha256(
            sources[meta["qid"], meta["src"]].encode("utf-8")).hexdigest()
        dest = result_path(result_root, meta, "trans")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        return not identity.result_errors(result)

    done = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i, valid in enumerate(pool.map(check, sorted(code_root.glob("*.txt"))), 1):
            done += int(valid)
            if i % 10 == 0:
                status.model(model, judged=done)
    return done
