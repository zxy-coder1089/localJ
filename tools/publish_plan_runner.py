# -*- coding: utf-8 -*-
"""按发布计划串行推进多批：发布 -> 只对真正变动的题重判 -> 下一批。

为什么要"只对变动的题重判"：重判一题约 9 分钟，若整批重判未变动的题纯属浪费；
更重要的是，未发布的题没有 verified 准入，重判会直接抛 IdentityUnavailable。

用法：
    python -m local.tools.publish_plan_runner --plan local/results/scale_publish_plan.json
    python -m local.tools.publish_plan_runner --start 2 --max-batches 2
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from local.common import TESTCASES_DIR  # noqa: E402


def corpus_mtime(qid: int) -> float:
    path = TESTCASES_DIR / str(qid) / "cases.json"
    return path.stat().st_mtime if path.exists() else 0.0


def already_expanded(qid: int) -> bool:
    """该题是否已经做过一次"扩面发布"。

    判据：最后一次发布 status=verified 且 operation=scale_expand。
    用它跳过已完成题，避免重复发布把同样的用例追加两遍
    （生成器是确定性的，重复追加会得到完全相同的用例）。
    """
    path = TESTCASES_DIR / str(qid) / "meta.json"
    if not path.exists():
        return False
    try:
        pubs = json.loads(path.read_text(encoding="utf-8")).get("publications") or []
    except Exception:                                        # noqa: BLE001
        return False
    # 必须扫**全部**发布历史，且不能带 status 条件：
    # q1338 是 scale_expand(unverified) 之后 reverify(verified)，
    # 只看最后一条或只认 verified 的 scale_expand 都会误判成"没扩过"。
    return any(p.get("operation") == "scale_expand" for p in pubs)


def last_status(qid: int) -> str | None:
    path = TESTCASES_DIR / str(qid) / "meta.json"
    if not path.exists():
        return None
    pub = (json.loads(path.read_text(encoding="utf-8")).get("publications") or [{}])[-1]
    return pub.get("status")


def run(cmd: list[str]) -> int:
    print("  $", " ".join(cmd[-6:]), flush=True)
    return subprocess.call(cmd)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default=str(ROOT / "local/results/scale_publish_plan.json"))
    ap.add_argument("--start", type=int, default=1, help="从第几批开始（1 起）")
    ap.add_argument("--max-batches", type=int, default=0, help="最多跑几批（0=全部）")
    ap.add_argument("--retry", type=int, default=2)
    ap.add_argument("--dry_run", action="store_true",
                    help="只打印每批会发布/跳过哪些题，不实际执行")
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    batches = plan["batches"]
    print(f"计划共 {len(batches)} 批、{plan['selected']} 题；从第 {args.start} 批开始")

    done = 0
    empty_streak = 0          # 连续"整批零产出"的批次数，用于熔断
    for idx, batch in enumerate(batches, 1):
        if idx < args.start:
            continue
        if args.max_batches and done >= args.max_batches:
            print("达到 --max-batches，停止")
            break
        done += 1
        print(f"\n=== 第 {idx}/{len(batches)} 批（{len(batch)} 题）===", flush=True)

        # 跳过已扩面的题：否则重复追加同样的用例
        skipped_done = [q for q in batch if already_expanded(q)]
        batch = [q for q in batch if q not in skipped_done]
        if skipped_done:
            print(f"  已扩面、跳过：{skipped_done}", flush=True)
        if not batch:
            print("  本批全部已完成", flush=True)
            empty_streak = 0
            continue

        if args.dry_run:
            for q in batch:
                state = "跳过（已扩面）" if already_expanded(q) else "将发布"
                print(f"    q{q}: {state}")
            continue

        before = {q: corpus_mtime(q) for q in batch}
        rc = run([sys.executable, "-u", "-B", "-X", "utf8", "-m", "local.gen_testcases.scale_batch",
                  "--qids", ",".join(map(str, batch)), "--apply", "--retry", str(args.retry)])
        print(f"  发布退出码 {rc}", flush=True)

        changed = [q for q in batch if corpus_mtime(q) > before[q] + 1e-6]
        ok = [q for q in changed if last_status(q) == "verified"]
        skipped = [q for q in changed if q not in ok]
        print(f"  真正发布: {len(ok)} 题 {ok}", flush=True)
        if skipped:
            print(f"  发布了但准入非 verified（跳过重判）: {skipped}", flush=True)
        if not ok:
            print("  本批没有新语料，跳过重判", flush=True)
            continue

        rc = run([sys.executable, "-u", "-B", "-X", "utf8", "-m",
                  "local.tools.rejudge_corpus_change", "--qids", ",".join(map(str, ok))])
        print(f"  重判+导入退出码 {rc}", flush=True)

        empty_streak = 0 if ok else empty_streak + 1
        if empty_streak >= 2:
            print("\n熔断：连续两批没有任何题发布成功。"
                  "这通常意味着系统性问题（镜像缺失、语料全被拒），继续跑只会白耗时间。",
                  flush=True)
            return


if __name__ == "__main__":
    main()
