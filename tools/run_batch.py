# -*- coding: utf-8 -*-
"""一键批量评测：生成 -> 写入 -> 判题 -> 兜底 -> 导入独立批次库。

用法：
  python -m local.tools.run_batch --batch eval_20261116_2000 \
      --models kimi-k2.5,qwen-plus --key sk-xxx

产物：
  local/results/batches/<batch>.status.json   进度（前端读这个）
  local/dashboard/packages/server/data/local_<batch>.db   本批专用仪表盘库

设计要点：
- 每个批次一个库，历史批次不受影响（导入时排除其它批次模型）。
- 状态文件每步原子写入，前端轮询即可显示进度。
- 生成失败的槽位记入 failed，不阻塞后续模型。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
DATA = ROOT / "local" / "dashboard" / "packages" / "server" / "data"
BATCH_DIR = ROOT / "local" / "results" / "batches"
RECORDS = ROOT / "SFT" / "data" / "eval_materials" / "generation_eval500.jsonl"
LANGS = ["C", "C++", "C#", "Golang", "Java", "JavaScript", "Python3", "Rust"]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Status:
    def __init__(self, batch: str, models: list[str]):
        self.path = BATCH_DIR / f"{batch}.status.json"
        self.data = {
            "batch": batch,
            "state": "pending",
            "stage": "",
            "models": {m: {"generated": 0, "judged": 0, "state": "pending"} for m in models},
            "database": str(DATA / f"local_{batch}.db"),
            "started_at": now(),
            "updated_at": now(),
            "message": "",
        }
        self.write()

    def write(self) -> None:
        BATCH_DIR.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = now()
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def set(self, **kw) -> None:
        self.data.update(kw)
        self.write()

    def model(self, name: str, **kw) -> None:
        self.data["models"].setdefault(name, {})
        self.data["models"][name].update(kw)
        self.write()


def run(cmd: list[str], log: Path) -> int:
    with log.open("a", encoding="utf-8") as fh:
        fh.write(f"\n=== [{now()}] {' '.join(cmd)} ===\n")
        fh.flush()
        return subprocess.call(cmd, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--languages", default=",".join(LANGS))
    ap.add_argument("--qids-file", default=str(ROOT / "local" / "eval_bank.txt"))
    ap.add_argument("--key", default=os.environ.get("MCIBENCH_API_KEY", ""))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-tokens", default="8192")
    ap.add_argument("--skip-generate", action="store_true", help="只用已有代码，重判并导入")
    args = ap.parse_args()

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    langs = [x.strip() for x in args.languages.split(",") if x.strip()]
    qids = []
    for line in Path(args.qids_file).read_text(encoding="utf-8").splitlines():
        s = line.split("#", 1)[0].strip()
        if s.isdigit():
            qids.append(int(s))
    qset = set(qids)

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    log = BATCH_DIR / f"{args.batch}.log"
    status = Status(args.batch, models)
    qids_file = BATCH_DIR / f"{args.batch}.qids.txt"
    qids_file.write_text(",".join(str(q) for q in qids), encoding="utf-8")

    status.set(state="running", stage="prepare",
               message=f"{len(models)} 个模型 × {len(qset)} 题 × {len(langs)} 语言")

    # 本批要生成的材料
    recs = []
    for line in RECORDS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["problem_id"] in qset and r["target_lang"] in langs:
            recs.append(r)
    records = BATCH_DIR / f"{args.batch}.records.jsonl"
    records.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n", encoding="utf-8")
    status.set(stage="prepare", message=f"待生成 {len(recs)} 条/模型")

    for model in models:
        status.model(model, state="generating")
        status.set(stage=f"generate:{model}")
        out = BATCH_DIR / f"{args.batch}.{model}.json"
        if not args.skip_generate:
            if not args.key:
                status.set(state="failed", message="缺少 API key（--key 或 MCIBENCH_API_KEY）")
                return
            run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.gen_pilot", "--key", args.key,
                 "--model", model, "--workers", str(args.workers), "--max-tokens", str(args.max_tokens),
                 "--records", str(records.relative_to(ROOT)), "--out", str(out.relative_to(ROOT))], log)
        if out.exists():
            run([PY, "-B", "-X", "utf8", str(ROOT / "tmp" / "insert_eval500.py"), model, str(out)], log)
            try:
                d = json.loads(out.read_text(encoding="utf-8"))
                status.model(model, generated=len(d.get("results") or []))
            except Exception:  # noqa: BLE001
                pass

        status.model(model, state="judging")
        status.set(stage=f"judge:{model}")
        run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.judge_lcb_batch",
             "--models", model, "--qids-file", str(qids_file.relative_to(ROOT)),
             "--workers", "3"], log)
        run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.judge_compact_fallback",
             "--models", model, "--qids-file", str(qids_file.relative_to(ROOT)),
             "--langs", "c,cpp"], log)
        # 只统计本批题目范围内的结果，避免把历史结果算进本批进度
        res_dir = ROOT / "local" / "results" / "all_models" / model / "results"
        judged = 0
        if res_dir.exists():
            for f in res_dir.rglob("*.json"):
                try:
                    if int(f.parent.name) in qset:
                        judged += 1
                except ValueError:
                    continue
        status.model(model, judged=judged, state="done")

    # 导入本批独立库：排除所有不属于本批的模型
    status.set(stage="import", message="写入批次库")
    all_models = sorted(p.name for p in (ROOT / "local" / "results" / "all_models").iterdir()
                        if p.is_dir() and (p / "results").exists())
    others = [m for m in all_models if m not in models]
    out_db = DATA / f"local_{args.batch}.db"
    cmd = [PY, "-u", "-B", "-X", "utf8", "-m", "local.dashboard.scripts.import_local_results",
           "--out", str(out_db), "--exclude-models", ",".join(others)]
    rc = run(cmd, log)
    status.set(state="done" if rc == 0 else "failed", stage="done",
               message="批次库已生成" if rc == 0 else "批次库导入失败，见日志")
    print(json.dumps({"batch": args.batch, "database": str(out_db), "rc": rc}, ensure_ascii=False))


if __name__ == "__main__":
    main()
