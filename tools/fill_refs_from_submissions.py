# -*- coding: utf-8 -*-
"""用主库里 AC 过的提交补参考解：能复用存量就不重新生成。

对每个"有语料但缺某语言参考解"的题：
  1. 从 submissions 取该 (qid, 语言) 最近一条 Accepted 提交；
  2. 用本地语料判它一遍；
  3. Accepted 就写成 <qid>_<Label>_ans1.txt 放进 reference 目录。

用法:
    python -m local.tools.fill_refs_from_submissions --dry-run
    python -m local.tools.fill_refs_from_submissions --workers 3 --limit 200
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import KEY_TO_LABEL  # noqa: E402

LABEL_TO_KEY = {v: k for k, v in KEY_TO_LABEL.items()}
from local.judge import judge_one  # noqa: E402

DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
REF = ROOT / "MCIBench-test" / "solutions" / "reference"
CASES = ROOT / "local" / "testcases"
LANGS = ("python3", "c", "cpp", "csharp", "java", "javascript", "golang", "rust")


def has_ref(qid: int, lang: str) -> bool:
    label = KEY_TO_LABEL[lang]
    return any((REF / str(qid)).glob(f"{qid}_{label}_ans*.txt"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    bench = [r[0] for r in con.execute(
        "select qid from problems where is_generation_benchmark=1 order by qid")]
    sub = {}
    # submissions 只存判定，代码在 gen_codes（按 qid/model/language/attempt 对齐）
    for qid, lang_label, code in con.execute(
            "select s.qid, s.language, g.code from submissions s "
            "join gen_codes g on g.qid=s.qid and g.model_name=s.model_name "
            "  and g.language=s.language and g.attempt_num=s.attempt_num "
            "where s.ac_status='Accepted' and g.code is not null and g.code != '' "
            "order by s.created_at desc"):
        key = LABEL_TO_KEY.get(lang_label)
        if key:
            sub.setdefault((qid, key), code)
    con.close()

    corpora = {int(p.parent.name) for p in CASES.glob("*/cases.json")}
    todo = []
    for qid in bench:
        if qid not in corpora:
            continue
        for lang in LANGS:
            if has_ref(qid, lang):
                continue
            if (qid, lang) not in sub:
                continue
            todo.append((qid, lang))
    print(f"基准题 {len(bench)}，有语料 {len(corpora)}，缺参考解且库里有 AC 提交的槽位: {len(todo)}")
    if args.dry_run or not todo:
        return
    if args.limit:
        todo = todo[: args.limit]

    def work(item):
        qid, lang = item
        label = KEY_TO_LABEL[lang]
        code = sub[(qid, lang)]
        with tempfile.TemporaryDirectory(prefix="refill_") as td:
            p = Path(td) / f"{qid}_{label}_1.txt"
            p.write_text(code, encoding="utf-8")
            try:
                out = judge_one(p, "gen", 1, "docker", 6)
            except Exception as exc:  # noqa: BLE001
                return qid, lang, f"error:{type(exc).__name__}"
        status = out.get("ac_status")
        if status == "Accepted":
            d = REF / str(qid)
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{qid}_{label}_ans1.txt").write_text(code, encoding="utf-8")
            return qid, lang, "filled"
        return qid, lang, status

    ok = fail = 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for i, fut in enumerate(as_completed([pool.submit(work, t) for t in todo]), 1):
            qid, lang, res = fut.result()
            if res == "filled":
                ok += 1
            else:
                fail += 1
            if i % 20 == 0 or i == len(todo):
                print(f"[{i}/{len(todo)}] filled={ok} rejected={fail} last={qid}/{lang}:{res}", flush=True)
    print(f"完成: 填入 {ok}，未通过 {fail}")


if __name__ == "__main__":
    main()
