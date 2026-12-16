"""Index frozen eval10/stab10/trans10 archives, with no model calls or previous verdicts."""
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import sqlite3

from local.common import LOCAL_DIR, KEY_TO_LABEL, LABEL_TO_KEY
from local.harness.identity import corpus_admission, code_sha, image_digest, judge_source_closure
from local.judge import parse_code_filename
from local.tools.submission_format import adapt

BASE = LOCAL_DIR.parent
RESULTS = LOCAL_DIR / "results"
BATCHES = RESULTS / "batches"
PLAN = BASE / "plan.json"
NAMES = ["eval10_all_v2", "stab10_all_v2", "trans10_all_v2"]
EXPECTED = [125903, 49961, 89991]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, item):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(i):
    name = NAMES[i]
    src = name.removesuffix("_v2")
    status = read(BATCHES / f"{src}.status.json")
    root = RESULTS / "runs" / name
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / "plan.tmp.db"
    db = sqlite3.connect(tmp)
    db.execute("""create table gen_codes(id integer primary key, qid integer, model_name text,
        language text, attempt_num integer, code text, raw_sha text, adapter text,
        source text, submitted_sha text, unique(model_name,qid,language,attempt_num,source))""")
    samples = [1, 5, 1][i]
    report = dict(models={}, samples=samples, task=status["task"])
    expected = None
    for m in status["models"]:
        counts = Counter()
        seen = set()

        def add(q, label, k, raw, source=""):
            if not raw.strip() or label not in LABEL_TO_KEY or k not in range(1, samples + 1):
                raise ValueError((q, label, k))
            if source == "snapshot":
                code, kind = raw, "snapshot"
            else:
                code, kind = adapt(q, label, raw)
                counts[kind] += 1
                counts["changed"] += code != raw
                counts["generated"] += 1
                seen.add((q, label, k, source))
            db.execute("""insert into gen_codes(qid,model_name,language,attempt_num,code,
                raw_sha,adapter,source,submitted_sha) values (?,?,?,?,?,?,?,?,?)""",
                       (q, m, label, k, code, code_sha(raw), kind, source, code_sha(code)))

        if i < 2:
            for k in range(1, samples+1):
                stem = src.split("_")[0] + "_" + m.replace(".", "_")
                if i == 1:
                    stem += f"_s{k}"
                raw = read(BATCHES / f"{stem}.{m}.s1.json")
                if raw["model"] != m:
                    raise ValueError(stem)
                for row in raw["results"]:
                    add(row["problem_id"], row["target_lang"], k, row["code"])
                for row in raw["failed"]:
                    slot = row["problem_id"], row["target_lang"], k, ""
                    if slot in seen:
                        raise ValueError(("conflict", slot))
                    seen.add(slot)
                    counts["missing"] += 1
            if expected is None:
                expected = seen
            if expected != seen:
                raise ValueError(("inconsistent plan", name, m, len(expected ^ seen)))
        else:
            base = RESULTS / "trans" / src
            sources = set()
            for f in (base / "sources" / m).glob("*.txt"):
                meta = parse_code_filename(f.name)
                q, key = meta["qid"], meta["lang"]
                if meta["cand"] != 1 or q not in status["qids"]:
                    raise ValueError(f)
                add(q, KEY_TO_LABEL[key], 1, f.read_text(encoding="utf-8"), "snapshot")
                sources.add((q, key))
            for f in (base / "codes" / m).glob("*.txt"):
                meta = parse_code_filename(f.name)
                q, key, tgt = meta["qid"], meta["src"], meta["tgt"]
                if meta["cand"] != 1 or (q, key) not in sources or key == tgt:
                    raise ValueError(f)
                add(q, KEY_TO_LABEL[tgt], 1, f.read_text(encoding="utf-8"), key)
            counts["sources"] = len(sources)
            if len(seen) != 9*len(sources):
                raise ValueError(("missing pairs", m))
            counts["missing"] = 9000-len(seen)
        db.commit()
        report["models"][m] = dict(counts)
        print(name, m, dict(counts), flush=True)
    report["qids"] = sorted({x[0] for x in expected}) if expected else sorted(status["qids"])
    report["expected"] = len(expected) if expected else 9000
    if report["expected"] != [12596,5000,9000][i]:
        raise ValueError(report["expected"])
    if sum(m["generated"] for m in report["models"].values()) != EXPECTED[i]:
        raise ValueError(name)
    db.close()
    final = root / "candidates.db"
    tmp.replace(final)
    report["db_sha"] = digest(final)
    return report


if __name__ == "__main__":
    if PLAN.exists() or not (BASE / "freeze.log").is_file():
        raise SystemExit("Use a fresh, frozen replay workspace")
    plan = {"image": image_digest(), "judge": dict(judge_source_closure()), "batches": {}}
    for i, name in enumerate(NAMES):
        plan["batches"][name] = prepare(i)
    qs = set(plan["batches"][NAMES[0]]["qids"])
    plan["admission"] = {q: corpus_admission(q) for q in sorted(qs)}
    print("admission", Counter(plan["admission"].values()))
    if "publishing" in plan["admission"].values():
        raise SystemExit("Corpus publication in progress")
    save(PLAN, plan)
