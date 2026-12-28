"""Assemble one of the nine historical 229-problem judges in a temporary workspace."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parents[1]
MANIFEST = json.loads((HERE / "manifest.json").read_bytes())
STAGES = MANIFEST["stages"]
BY_ID = {q: name for name, stage in STAGES.items() for q in stage["qids"]}


def verify(folder, expected):
    for name, digest in expected.items():
        raw = (folder / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Unexpected judge source: {name}")
        compile(raw, name, "exec")


def assemble(folder, stage):
    """Apply the versioned changes only to a new directory, never to the checkout."""
    folder.mkdir()
    files = MANIFEST["source"].copy()
    for name in files:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((LOCAL / name).read_bytes().replace(b"\r\n", b"\n"))
    verify(folder, files)
    layers = []
    while stage:
        layers.append(stage)
        stage = STAGES[stage]["parent"]
    for name in reversed(layers):
        config = STAGES[name]
        for path in config["new"]:
            raw = (HERE / "adapters" / Path(path).name).read_bytes()
            (folder / path).write_bytes(raw.replace(b"\r\n", b"\n"))
        patch = (HERE / (name + ".patch")).read_bytes().replace(b"\r\n", b"\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CEILING_DIRECTORIES"] = str(folder.parent)
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero", "--whitespace=nowarn", "-"],
                       cwd=folder, env=env, input=patch, check=True)
        files.update(config["changed"])
        verify(folder, files)


def prepare_data(temp, bank, qid, language):
    """Validate the supplied corpus and templates before using them."""
    record = json.loads((bank / "reference-index.json").read_bytes())[str(qid)]
    if record["stage"] != ("." if BY_ID[qid] == "base" else BY_ID[qid]):
        raise ValueError("Problem stage mismatch")
    plan = json.loads((bank / "plan.json").read_bytes())
    labels = plan["labels"]
    if language not in labels or len(labels) != 10:
        raise ValueError("Expected a language key listed in plan.json")
    paths = {f"local/testcases/{qid}/cases.json": record["corpus_sha256"]}
    for key, label in labels.items():
        if not label.isascii() or not label.replace("+", "").replace("#", "").isalnum():
            raise ValueError("Invalid language label")
        paths[f"MCIBench-test/metadata/templates/snippets/{qid}/{label}.json"] = record["languages"][key]["template"]
    for path, expected in paths.items():
        raw = (bank / "bank" / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Benchmark data mismatch: {path}")
        dest = temp / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)


def evaluate(qid, language, file):
    # Run in a fresh interpreter so a special adapter never affects another problem.
    sys.path.insert(0, str(Path.cwd()))
    from local import judge
    from local.harness import runner
    from local.common import KEY_TO_LABEL
    if BY_ID[qid] == "special-stage":
        from local.harness.special_adapter import virtual_sig
        signature = virtual_sig(qid)
        judge.parse_python_snippet = lambda _: signature
        judge.extract_plain_entry = lambda *_: {}
        judge.DESIGN_QIDS = {284}
        verifier = judge.OutputVerifier
        judge.OutputVerifier = lambda q, cases, **kw: verifier(q, cases, signature=signature)
    if not judge.ASAN_CONFIRM:
        raise RuntimeError("ASan confirmation must be enabled")
    runner.DOCKER_MEM_MB = 3072
    path = Path.cwd() / f"{qid}_{KEY_TO_LABEL[language]}_1.txt"
    path.write_bytes(file.read_bytes())
    result = judge.judge_one(path, "gen", 100, "docker", run_timeout_s=5)
    meta = result["_meta"]
    meta["stage"] = BY_ID[qid]
    meta["code_hash"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if meta.get("dropped_unrepresentable", 0):
        raise ValueError("Unexpected dropped cases")
    if result["state"] == "SUCCESS" and result["ac_status"] == "Accepted":
        count = min(len(judge.load_cases(qid)), 100)
        if not count or result["total_testcases"] != count or result["total_correct"] != count:
            raise ValueError("Incomplete test coverage")
        if language in ("c", "cpp") and meta.get("asan_status") != "passed":
            raise ValueError("Missing sanitizer confirmation")
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["state"] == "SUCCESS" else 2


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify all stage sources without data or Docker")
    ap.add_argument("--qid", type=int)
    ap.add_argument("--lang", help="Language key, e.g. python3 or cangjie")
    ap.add_argument("--bank", type=Path, help="Root of the extracted private evaluation package")
    ap.add_argument("--file", type=Path, help="Final submission after extraction and interface adaptation")
    args = ap.parse_args()
    if args.check:
        if len(BY_ID) != 229 or sum(len(x["qids"]) for x in STAGES.values()) != 229:
            raise ValueError("Problem IDs are incomplete or duplicated")
        for stage, spec in STAGES.items():
            with tempfile.TemporaryDirectory() as tmp:
                assemble(Path(tmp) / "local", stage)
                print(stage, len(spec["qids"]), "OK")
        return 0
    if args.qid not in BY_ID or not all((args.lang, args.bank, args.file)):
        ap.error("Provide --check or a supported --qid with --lang, --bank and --file")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare_data(folder, args.bank, args.qid, args.lang)
        assemble(folder / "local", BY_ID[args.qid])
        return subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), "_judge",
                               str(args.qid), args.lang, str(args.file.resolve())], cwd=tmp).returncode


if __name__ == "__main__":
    if sys.argv[1:2] == ["_judge"]:
        sys.exit(evaluate(int(sys.argv[2]), sys.argv[3], Path(sys.argv[4])))
    sys.exit(main())
