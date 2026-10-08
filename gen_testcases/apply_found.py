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


def verify_candidate(qid: int, candidate: list[dict], backend: str,
                     workers: int = 2) -> dict:
    """在**内存里**用候选语料重判该题的全部槽位，返回双向统计。

    用 `cases_override` 而不是先写盘再判——**先验证、后发布**，
    所以不需要"发现变差再回滚"这一步。

    必须**双向**看：只统计"不再 Accepted"是不够的，它既包括
    `false_ac` 被修好（好），也包括 `agrees` 被弄坏（坏）。
    上一轮就是这样把 39 个被弄坏的槽位报成了"改善"。
    """
    from concurrent.futures import ThreadPoolExecutor

    from local.common import KEY_TO_LABEL
    from local.judge import judge_one

    if not LOCAL_DB.exists():
        return {"skipped": "无 local.db"}
    c = sqlite3.connect(f"file:{LOCAL_DB}?mode=ro", uri=True)
    try:
        slots = list(c.execute(
            "SELECT model,lang,klass,local FROM slots WHERE qid=? "
            "AND lc_origin='submissions'", (qid,)))
    finally:
        c.close()

    def run(s):
        model, lang, klass, old_local = s
        f = ALL_MODELS / model / "codes" / f"{qid}_{KEY_TO_LABEL[lang]}_1.txt"
        if not f.exists():
            return None
        try:
            st = judge_one(f, "gen", 1000, backend, 20,
                           cases_override=candidate)["ac_status"]
        except Exception:  # noqa: BLE001
            return None
        was_ac = old_local == "Accepted"
        now_ac = st == "Accepted"
        if was_ac and not now_ac:
            return "fixed" if klass == "false_ac" else "broken"
        if (not was_ac) and now_ac:
            return "recovered" if klass == "false_wa" else "regressed"
        return "same"

    with ThreadPoolExecutor(max_workers=workers) as ex:
        res = [r for r in ex.map(run, slots) if r]
    return {k: res.count(k) for k in
            ("fixed", "broken", "recovered", "regressed", "same")}


def main() -> None:
    ap = argparse.ArgumentParser(
        description="把对拍找到的用例校验后补进语料。"
                    "候选语料先在内存里验证，通过才写盘。")
    ap.add_argument("--file", default=str(FOUND))
    ap.add_argument("--apply", action="store_true", help="不传则只干跑")
    ap.add_argument("--verify", action="store_true",
                    help="入库前在内存里双向验证（推荐；需要 docker）")
    ap.add_argument("--force", action="store_true",
                    help="即使净收益为负也写入")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--backend", default="docker")
    args = ap.parse_args()

    src = Path(args.file)
    if not src.exists():
        sys.exit(f"找不到 {src}（先跑 auto_fuzz --shrink）")
    data = json.loads(src.read_text(encoding="utf-8"))
    print(f"读入 {src.name}：{len(data)} 题\n")

    total_added = 0
    total_fixed = total_broken = 0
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

        # 先验证、后发布：在内存里用候选语料重判该题全部槽位，**双向**统计
        if args.verify:
            cand = orig + kept
            vr = verify_candidate(qid, cand, args.backend, args.workers)
            if "skipped" in vr:
                print(f"    跳过双向验证：{vr['skipped']}")
            else:
                fixed = vr.get("fixed", 0)
                broken = vr.get("broken", 0)
                total_fixed += fixed
                total_broken += broken
                print(f"    双向验证：修好 {fixed}  弄坏 {broken}  "
                      f"（false_wa 转正 {vr.get('recovered',0)}  "
                      f"退步 {vr.get('regressed',0)}）")
                if broken > fixed and not args.force:
                    print(f"    **净收益为负，不入库**（需 --force 强制）")
                    continue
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

    mode = "已入库" if args.apply else "干跑（加 --apply 才写入）"
    if args.verify:
        print(f"\n净收益：修好 {total_fixed}，弄坏 {total_broken}")
    print(f"{mode}：共 {total_added} 条用例")


if __name__ == "__main__":
    main()
