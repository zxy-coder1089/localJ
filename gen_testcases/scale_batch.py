# -*- coding: utf-8 -*-
"""批量规模扩面：逐题 生成 → 校验 → 发布，失败重试，可断点续跑。

设计取舍：每个题都通过子进程调用 scale_expand（而不是在进程内复用函数），
这样约束检查、6 语言投票、72 槽位准入、发布锁全部走同一条路径，
不会出现"批量入口绕过闸门"的第二套语义。

用法：
    python -m local.gen_testcases.scale_batch --all-ft --dry_run
    python -m local.gen_testcases.scale_batch --all-ft --apply --retry 2
    python -m local.gen_testcases.scale_batch --qids 2580,2225 --apply
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from local.common import load_ft_test_qids  # noqa: E402
from local.gen_testcases.scale_expand import SCALE_GENERATORS  # noqa: E402

STATE = Path("local/results/scale_batch_state.jsonl")
LOG_DIR = Path("local/results/scale_batch_logs")


def already_published(qid: int) -> bool:
    """状态文件里记过 ok 且语料之后没再变过，就跳过。"""
    p = Path(f"local/testcases/{qid}/cases.json")
    if not p.exists() or not STATE.exists():
        return False
    corpus_time = p.stat().st_mtime
    for line in STATE.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except Exception:
            continue
        # 只认**真正发布过**的记录：dry-run 也会写 status=ok，
        # 若不加 mode 过滤，--apply 会把整批当成"已发布"直接跳过（实测踩到）。
        if (rec.get("qid") == qid and rec.get("status") == "ok"
                and rec.get("mode") == "apply"):
            if rec.get("at_epoch", 0) >= corpus_time:
                return True
    return False


def has_generator(qid: int) -> bool:
    if qid in SCALE_GENERATORS:
        return True
    from local.gen_testcases.auto_scale import build_candidates
    try:
        cands, _ = build_candidates(qid)
        return bool(cands)
    except Exception:
        return False


def run_one(qid: int, dry_run: bool, allow_unparsed: bool, timeout_s: int) -> tuple[str, str]:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / f"q{qid}.log"
    cmd = [sys.executable, "-u", "-B", "-X", "utf8",
           "-m", "local.gen_testcases.scale_expand", "--qids", str(qid),
           "--dry_run" if dry_run else "--apply"]
    if allow_unparsed:
        cmd.append("--allow-unparsed")
    t0 = time.time()
    with log.open("w", encoding="utf-8") as fh:
        proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout_s)
    # 状态判定必须看**全文**：样例输出可能很长（q2575 的 expected 有几千字符），
    # 只看日志尾部会把"校验通过"挤出窗口，导致成功的题被记成 exit_0（实测）。
    text = log.read_text(encoding="utf-8", errors="replace")
    tail = text[-400:]
    if "违反题面约束" in text or "拒绝入库" in text:
        return "constraint_rejected", tail[-160:]
    if "model admission failed" in text:
        return "admission_failed", tail[-160:]
    if "约束未能解析" in text and "拒绝发布" in text:
        return "unparsed_blocked", tail[-160:]
    if proc.returncode == 0 and ("校验通过" in text or "已验证并追加" in text):
        return "ok", f"{time.time() - t0:.0f}s"
    if "模板跳过" in text:
        return "no_generator", tail[-160:]
    return f"exit_{proc.returncode}", tail[-160:]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="")
    ap.add_argument("--all-ft", action="store_true")
    ap.add_argument("--dry_run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--allow-unparsed", action="store_true")
    ap.add_argument("--retry", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--resume", action="store_true", default=True)
    args = ap.parse_args()

    if not args.qids and not args.all_ft:
        ap.error("需要 --qids 或 --all-ft")
    if not args.dry_run and not args.apply:
        ap.error("需要 --dry_run 或 --apply")

    qids = ([int(x) for x in args.qids.split(",") if x.strip()]
            if args.qids else load_ft_test_qids())
    todo = [q for q in qids if has_generator(q)]
    skipped = [q for q in qids if q not in todo]
    if args.resume and args.apply:
        todo = [q for q in todo if not already_published(q)]

    print(f"计划 {len(todo)} 题；无生成器 {len(skipped)} 题；"
          f"{'dry-run' if args.dry_run else 'apply'}")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    t_all = time.time()
    for i, qid in enumerate(todo, 1):
        for attempt in range(args.retry + 1):
            status, detail = run_one(qid, args.dry_run, args.allow_unparsed, args.timeout)
            if status == "ok" or attempt == args.retry:
                break
            print(f"  q{qid} 第 {attempt + 1} 次失败（{status}），重试…")
            time.sleep(5)
        rec = {"qid": qid, "status": status, "detail": detail,
               "at": datetime.now().isoformat(timespec="seconds"),
               "at_epoch": time.time(), "mode": "dry" if args.dry_run else "apply"}
        with STATE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + chr(10))
        print(f"[{i}/{len(todo)}] q{qid} -> {status}  {detail[:80]}")
    print(f"完成，用时 {int(time.time() - t_all)} 秒。状态：{STATE}")


if __name__ == "__main__":
    main()
