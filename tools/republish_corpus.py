# -*- coding: utf-8 -*-
"""按已验证约束重新发布语料（内容不变，只更新准入状态）。

两条路径：
  * 默认：重新跑完整准入（72 槽位复判）——慢，大数组题可达 40 分钟；
  * --reuse-admission：复用上一次发布留下的准入证据（要求语料字节未变、
    证据无 broken/regressed/judge_error），只把 status 改正为 verified。

为什么允许复用：本次场景是"语料内容一模一样，只是把此前解析不出的约束行核验掉了"，
72 槽位的复判结果与上次完全相同，再跑一遍只是重复劳动。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import TESTCASES_DIR  # noqa: E402
from local.gen_testcases.constraints import unparsed  # noqa: E402
from local.gen_testcases.corpus_io import atomic_save, publish_checked_cases  # noqa: E402

CLEAN_KEYS = ("broken", "regressed", "judge_error", "missing")


def corpus_sha(cases: list) -> str:
    return hashlib.sha256(json.dumps(cases, ensure_ascii=False, indent=1).encode("utf-8")).hexdigest()


def reuse(path: Path, cases: list, meta: dict) -> bool:
    pubs = meta.get("publications") or []
    if not pubs:
        print("   没有历史发布记录，无法复用")
        return False
    last = pubs[-1]
    ver = last.get("verification") or {}
    if not ver:
        print("   上一次发布没有准入证据")
        return False
    dirty = {k: ver.get(k) for k in CLEAN_KEYS if ver.get(k)}
    if dirty:
        print(f"   准入证据不干净：{dirty}")
        return False
    if ver.get("executed") != ver.get("planned"):
        print(f"   准入未执行完：{ver.get('executed')}/{ver.get('planned')}")
        return False
    if last.get("new_sha256") != corpus_sha(cases):
        print("   语料字节与上次发布不一致，拒绝复用")
        return False
    meta.setdefault("publications", []).append({
        "recorded_at": datetime.now().isoformat(timespec="seconds"),
        "status": "verified",
        "reasons": [],
        "operation": "reverify",
        "old_sha256": last.get("new_sha256"),
        "new_sha256": last.get("new_sha256"),
        "verification": ver,
        "evidence_reused_from": last.get("recorded_at"),
    })
    atomic_save(path.with_name("meta.json"), meta)
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", required=True)
    ap.add_argument("--dry_run", action="store_true")
    ap.add_argument("--reuse-admission", action="store_true",
                    help="语料未变时复用上一次的准入证据（跳过 72 槽位复判）")
    args = ap.parse_args()

    qids = [int(x) for x in args.qids.split(",") if x.strip()]
    for qid in qids:
        path = TESTCASES_DIR / str(qid) / "cases.json"
        if not path.exists():
            print(f"q{qid}: 没有语料，跳过")
            continue
        unknown = unparsed(qid)
        if unknown:
            print(f"q{qid}: 仍有未核验约束，拒绝重发 -> {unknown[:2]}")
            continue
        old_bytes = path.read_bytes()
        cases = json.loads(old_bytes)
        meta_path = path.with_name("meta.json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        last = (meta.get("publications") or [{}])[-1]
        print(f"q{qid}: {len(cases)} 条，当前准入 {last.get('status')}")
        if args.dry_run:
            continue
        if args.reuse_admission:
            if reuse(path, cases, meta):
                print(f"q{qid}: 已按 verified 重发（复用 {last.get('recorded_at')} 的准入证据）")
            else:
                print(f"q{qid}: 复用失败，改用完整重发")
                publish_checked_cases(path, cases, old_bytes, "reverify")
        else:
            publish_checked_cases(path, cases, old_bytes, "reverify")
            print(f"q{qid}: 重发完成")
        after = json.loads(meta_path.read_text(encoding="utf-8"))
        print(f"q{qid}: 新准入 {after['publications'][-1]['status']}")


if __name__ == "__main__":
    main()
