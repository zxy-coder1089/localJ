# -*- coding: utf-8 -*-
"""用 API 批量补参考解（仓颉 / ArkTS）：生成 -> ref_check -> 按失败信息修复。

等价于 .claude/skills/ref-solution 的自动化版本，只是把 "Agent 自己迭代"
换成 "脚本喂失败信息、模型改代码"。

用法:
    python -m local.tools.refgen_api --langs cangjie --only 857 --attempts 3 --key sk-xxx
    python -m local.tools.refgen_api --langs cangjie,arkts --limit 200 --workers 3 --key sk-xxx
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import KEY_TO_LABEL  # noqa: E402
from local.tools.gen_pilot import call  # noqa: E402

DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
REF = ROOT / "MCIBench-test" / "solutions" / "reference"
SNIP = ROOT / "MCIBench-test" / "metadata" / "templates" / "snippets"
DESC = ROOT / "MCIBench-test" / "metadata" / "problems" / "descriptions"
CASES = ROOT / "local" / "testcases"
WORK = ROOT / "local" / "results" / "refgen"

LANG_HINT = {
    "cangjie": (
        "Cangjie rules - follow EXACTLY, common mistakes are fatal:"
        " import std.collection.* for ArrayList; import std.convert.* for Int64.parse."
        " class Solution with func methods."
        " A function with no return value is declared ': Unit' - there is NO 'Void' type."
        " Array length is a property: a.size (NOT a.size()); ArrayList too: l.size."
        " Create arrays with Array<Int64>(n, repeat: 0)."
        " There is NO ternary ?: - use if/else expressions."
        " There is NO null - use Option<T>/None/Some(v) only when needed."
        " Rune has NO char literal: write Rune(66); a quoted char is a String."
        " Sorting: arr.sort(). Strings: s.split(sep), s.replace(a, b)."
        " Never write a bare { ... } block; always if/while/for or func."
        " Loops: for (i in 0..n). Single file, no main, no debug prints."
    ),
    "arkts": (
        "ArkTS rules: class Solution with methods; single numeric type number (double, exact <= 2^53); "
        "use const/let and explicit types; number[] / string[]; never use any; no console.log; no main."
    ),
}


def load_desc(qid: int) -> str:
    d = DESC / str(qid)
    if not d.exists():
        return ""
    for p in sorted(d.glob("*")):
        if p.suffix.lower() in (".txt", ".md"):
            return p.read_text(encoding="utf-8", errors="replace")[:6000]
    return ""


def load_snippet_text(qid: int, label: str) -> str:
    p = SNIP / str(qid) / f"{label}.json"
    if not p.exists():
        return ""
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return p.read_text(encoding="utf-8", errors="replace")
    return json.dumps(data, ensure_ascii=False, indent=1)[:2000]


def py_ref(qid: int) -> str:
    p = REF / str(qid) / f"{qid}_Python3_ans1.txt"
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""


def has_ref(qid: int, lang: str) -> bool:
    label = KEY_TO_LABEL[lang]
    return any((REF / str(qid)).glob(f"{qid}_{label}_ans*.txt"))


def strip_code(text: str) -> str:
    m = re.search(r"\`\`\`[a-zA-Z0-9+#]*\n(.*?)\`\`\`", text, re.S)
    if m:
        return m.group(1).strip()
    return text.strip()


def build_prompt(qid: int, lang: str, prev: str, error: str) -> str:
    label = KEY_TO_LABEL[lang]
    parts = [
        f"You are writing a {label} reference solution for a LeetCode-style problem (qid {qid}).",
        LANG_HINT.get(lang, ""),
        "\n## Problem statement\n" + (load_desc(qid) or "(description unavailable)"),
        "\n## Required interface (class/method names and types must match EXACTLY)\n"
        + (load_snippet_text(qid, label) or "(no template)"),
        "\n## Working Python reference (algorithm only - do NOT transliterate line by line)\n"
        + (py_ref(qid) or "(none)"),
        "\n## Rules\n- single file, no main, no debug prints, standard library only\n"
        "- output ONLY the code, no explanation, no markdown fences",
    ]
    if prev:
        parts.append("\n## Your previous attempt\n" + prev[:4000])
        parts.append("\n## It failed the judge with\n" + error[:2500])
        parts.append("\nFix the problem and output the complete corrected file.")
    return "\n".join(p for p in parts if p)


def run_ref_check(qid: int, lang: str, path: Path) -> tuple[bool, str]:
    label = KEY_TO_LABEL[lang]
    cmd = [sys.executable, "-m", "local.tools.ref_check", "--qid", str(qid),
           "--lang", lang, "--file", str(path)]
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return False, "ref_check timeout"
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode == 0 and "Accepted" in out, out.strip()


def gen_one(qid: int, lang: str, key: str, model: str, attempts: int) -> dict:
    label = KEY_TO_LABEL[lang]
    target = WORK / lang
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{qid}_{label}_1.txt"
    prev, error = "", ""
    for it in range(1, attempts + 1):
        text = ""
        for _retry in range(2):  # API 读超时很常见，先原地重试一次再算失败
            try:
                text = call(key, model, build_prompt(qid, lang, prev, error),
                            max_tokens=16384, temperature=0.2)
                break
            except Exception:  # noqa: BLE001
                time.sleep(2)
        if not text:
            error = "api timeout"
            continue
        code = strip_code(text)
        if not code:
            error = "empty response"
            continue
        path.write_text(code, encoding="utf-8")
        ok, out = run_ref_check(qid, lang, path)
        if ok:
            dest = REF / str(qid)
            dest.mkdir(parents=True, exist_ok=True)
            (dest / f"{qid}_{label}_ans1.txt").write_text(code, encoding="utf-8")
            return {"qid": qid, "lang": lang, "status": "ok", "iterations": it}
        prev, error = code, out
    return {"qid": qid, "lang": lang, "status": "fail", "iterations": attempts, "error": error[:200]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default="cangjie,arkts")
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--attempts", type=int, default=3)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--model", default="gpt-5")
    ap.add_argument("--key", required=True)
    ap.add_argument("--out", default="local/results/refgen/api_runs.jsonl")
    args = ap.parse_args()

    langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    corpora = {int(p.parent.name) for p in CASES.glob("*/cases.json")}
    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    bench = [r[0] for r in con.execute(
        "select qid from problems where is_generation_benchmark=1 order by qid")]
    con.close()

    todo = []
    for qid in bench:
        if qid not in corpora:
            continue
        if args.only and qid not in {int(x) for x in args.only.split(",")}:
            continue
        for lang in langs:
            if not has_ref(qid, lang):
                todo.append((qid, lang))
    if args.limit:
        todo = todo[: args.limit]
    print(f"待生成 {len(todo)} 个槽位（语料 {len(corpora)} 题，语言 {langs}）", flush=True)

    ok = fail = 0
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "a", encoding="utf-8") as fh, \
            ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(gen_one, q, l, args.key, args.model, args.attempts) for q, l in todo]
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                r = fut.result()
            except Exception as exc:  # noqa: BLE001
                r = {"status": "error", "error": f"{type(exc).__name__}: {exc}"[:200]}
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
            fh.flush()
            ok += r.get("status") == "ok"
            fail += r.get("status") != "ok"
            print(f"[{i}/{len(todo)}] q{r.get('qid')} {r.get('lang')} {r.get('status')} "
                  f"it={r.get('iterations')} (ok={ok} fail={fail})", flush=True)
    print(f"完成: ok={ok} fail={fail}")


if __name__ == "__main__":
    main()
