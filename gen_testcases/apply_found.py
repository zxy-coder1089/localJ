# -*- coding: utf-8 -*-
r"""把 auto_fuzz 找到并收缩过的用例校验后补进语料。

流程与手工补用例完全一致，只是自动化了：
  1. 读 `local/results/auto_fuzz_cases.json`
  2. 按题去重
  3. **多语言差分投票校验**（`scale_expand.validate`）——保证期望值是对的
  4. 追加进 `cases.json`（带 `.bak_autofuzz` 备份）
  5. 可选：重判该题的 false_ac 槽位，确认槽位真的翻正

用法
----
    python -m local.gen_testcases.apply_found                     # 干跑，只看
    python -m local.gen_testcases.apply_found --apply             # 真正入库
    python -m local.gen_testcases.apply_found --apply --verify    # 入库并复判
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import KEY_TO_LABEL, TESTCASES_DIR  # noqa: E402
from local.gen_testcases.auto_fuzz import violates_constraints  # noqa: E402
from local.gen_testcases.scale_expand import validate  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
FOUND = REPO / "local" / "results" / "auto_fuzz_cases.json"
LOCAL_DB = REPO / "local" / "dashboard" / "packages" / "server" / "data" / "local.db"
ALL_MODELS = REPO / "local" / "results" / "all_models"


def verify_slots(qid: int) -> None:
    """重判该题的 false_ac 槽位，报告有多少翻正。"""
    from local.judge import judge_one
    if not LOCAL_DB.exists():
        return
    c = sqlite3.connect(f"file:{LOCAL_DB}?mode=ro", uri=True)
    try:
        slots = list(c.execute(
            "SELECT model,lang FROM slots WHERE qid=? AND klass='false_ac'", (qid,)))
    finally:
        c.close()
    if not slots:
        print(f"    q{qid}: 库里没有 false_ac 槽位可复判")
        return

    def run(s):
        model, lang = s
        f = ALL_MODELS / model / "codes" / f"{qid}_{KEY_TO_LABEL[lang]}_1.txt"
        if not f.exists():
            return None
        try:
            return judge_one(f, "gen", 1000, "docker", 20)["ac_status"]
        except Exception:  # noqa: BLE001
            return None

    with ThreadPoolExecutor(max_workers=2) as ex:
        res = [r for r in ex.map(run, slots) if r]
    fixed = [r for r in res if r != "Accepted"]
    print(f"    q{qid}: 复判 {len(res)} 个 -> **{len(fixed)} 个不再 Accepted** "
          f"{dict(Counter(fixed))}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(FOUND))
    ap.add_argument("--apply", action="store_true", help="不传则只干跑")
    ap.add_argument("--verify", action="store_true", help="入库后复判槽位")
    ap.add_argument("--backend", default="docker")
    args = ap.parse_args()

    src = Path(args.file)
    if not src.exists():
        sys.exit(f"找不到 {src}（先跑 auto_fuzz --shrink）")
    data = json.loads(src.read_text(encoding="utf-8"))
    print(f"读入 {src.name}：{len(data)} 题\n")

    total_added = 0
    for qs, items in sorted(data.items(), key=lambda kv: -len(kv[1])):
        qid = int(qs)
        # 去重：不同模型可能收缩出同一个用例
        uniq, seen = [], set()
        for it in items:
            sig = repr(sorted(it["args"].items()))
            if sig not in seen:
                seen.add(sig)
                uniq.append({"args": it["args"],
                             "expected": it.get("expected")})
        p = TESTCASES_DIR / str(qid) / "cases.json"
        if not p.exists():
            print(f"q{qid}: 无 cases.json，跳过")
            continue
        orig = json.loads(p.read_text(encoding="utf-8"))
        # 入库前再挡一道：违反题面约束的用例会让"假设了该约束"的正确解被判错。
        bad = [(c, why) for c in uniq
               for why in [violates_constraints(qid, c)] if why]
        if bad:
            for c, why in bad:
                print(f"    丢弃（违反题面约束：{why}）："
                      f"{json.dumps(c['args'], ensure_ascii=False)[:80]}")
            uniq = [c for c in uniq if violates_constraints(qid, c) is None]
        print(f"q{qid}: 候选 {len(uniq)} 条（原语料 {len(orig)} 条）")
        if not uniq:
            continue

        kept, stats = validate(qid, uniq, args.backend, verbose=False)
        print(f"    差分校验通过 {len(kept)}/{len(uniq)}  {stats}")
        if not kept:
            continue
        for c in kept:
            print(f"      {json.dumps(c, ensure_ascii=False)[:110]}")
        if not args.apply:
            total_added += len(kept)
            continue

        bak = p.with_suffix(".json.bak_autofuzz")
        if not bak.exists():
            shutil.copy2(p, bak)
        orig.extend(kept)
        p.write_text(json.dumps(orig, ensure_ascii=False, indent=1), encoding="utf-8")
        total_added += len(kept)
        print(f"    已追加 -> {len(orig)} 条（备份 {bak.name}）")
        if args.verify:
            verify_slots(qid)

    mode = "已入库" if args.apply else "干跑（加 --apply 才写入）"
    print(f"\n{mode}：共 {total_added} 条用例")


if __name__ == "__main__":
    main()
