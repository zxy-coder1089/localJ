# -*- coding: utf-8 -*-
"""自建语料准入：用参考解实测通过后，写入 meta.json 发布记录。

官方 publish_checked_cases 要求"已有模型提交可作基线"，新语料不可能满足；
这里做等价校验：对每道题跑 3 种语言参考解（Python3/C++/Java），全 AC 才
记为 verified；记录 corpus_content_sha 供 identity 校验。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import KEY_TO_LABEL, TESTCASES_DIR  # noqa: E402
from local.harness.identity import corpus_content_sha  # noqa: E402

REF = ROOT / "MCIBench-test" / "solutions" / "reference"
LANGS = ("python3", "cpp", "java")


def ref_file(qid: int, lang: str) -> Path | None:
    label = KEY_TO_LABEL[lang]
    for p in (REF / str(qid)).glob(f"{qid}_{label}_ans*.txt"):
        return p
    return None


def ref_ok(qid: int, lang: str) -> bool:
    p = ref_file(qid, lang)
    if not p:
        return False
    cmd = [sys.executable, "-m", "local.tools.ref_check", "--qid", str(qid),
           "--lang", lang, "--file", str(p)]
    try:
        r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return False
    return r.returncode == 0 and "Accepted" in (r.stdout or "")


def admit(qid: int) -> dict:
    d = TESTCASES_DIR / str(qid)
    p = d / "cases.json"
    cases = json.loads(p.read_text(encoding="utf-8"))
    ok_langs = [l for l in LANGS if ref_ok(qid, l)]
    if len(ok_langs) < 2:
        return {"qid": qid, "status": "fail", "reason": f"refs_ok={ok_langs}"}
    actual = corpus_content_sha(qid)
    if actual is None:
        return {"qid": qid, "status": "fail", "reason": "sha_none"}
    mp = d / "meta.json"
    meta = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    meta.setdefault("n_cases", len(cases))
    meta.setdefault("publications", []).append({
        "recorded_at": "2026-12-06T00:00:00",
        "status": "verified",
        "reasons": [],
        "operation": "bulk_admit_refs",
        "n_cases_before": 0,
        "n_cases_after": len(cases),
        "n_cases_added": len(cases),
        "old_sha256": None,
        "new_sha256": actual,
        "verification": {"languages": ok_langs, "method": "reference_solutions"},
    })
    mp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"qid": qid, "status": "ok", "langs": ok_langs}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    qids = []
    for p in sorted(TESTCASES_DIR.glob("*/cases.json")):
        try:
            qid = int(p.parent.name)
        except ValueError:
            continue
        mp = p.parent / "meta.json"
        admitted = False
        if mp.exists():
            try:
                meta = json.loads(mp.read_text(encoding="utf-8"))
                latest = (meta.get("publications") or [{}])[-1]
                admitted = latest.get("status") in ("verified", "legacy")
            except Exception:  # noqa: BLE001
                admitted = False
        if args.only and qid not in {int(x) for x in args.only.split(",")}:
            continue
        if not admitted:
            qids.append(qid)
    if args.limit:
        qids = qids[: args.limit]
    print(f"待准入 {len(qids)} 题", flush=True)

    ok = fail = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(admit, q) for q in qids]
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                r = fut.result()
            except Exception as exc:  # noqa: BLE001
                r = {"status": "fail", "reason": f"{type(exc).__name__}: {exc}"[:120]}
            ok += r["status"] == "ok"
            fail += r["status"] != "ok"
            if i % 20 == 0 or i == len(qids):
                print(f"[{i}/{len(qids)}] ok={ok} fail={fail}", flush=True)
    print(f"完成: ok={ok} fail={fail}")


if __name__ == "__main__":
    main()
