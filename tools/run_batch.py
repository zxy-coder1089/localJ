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
LANGS = ["C", "C++", "C#", "Golang", "Java", "JavaScript", "Python3", "Rust",
        "Cangjie", "ArkTS"]


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")



LANG_KEY = {"C": "c", "C++": "cpp", "C#": "csharp", "Golang": "golang",
            "Java": "java", "JavaScript": "javascript", "Python3": "python3", "Rust": "rust",
            "Cangjie": "cangjie", "ArkTS": "arkts"}


def compute_metrics(models: list[str], qids: list[int], langs: list[str], samples: int) -> dict:
    """按批次统计 pass@1 / pass@N / 稳定性，以及模型两两的行为相似度。

    pass@1：所有候选的平均通过率（单次生成能过的概率估计）
    pass@N：N 个候选里至少一个通过的比例
    稳定性：N 个候选全过 / 全不过 / 混合 三种情况各占多少
    相似度：同一槽位上两个模型的通过率越接近越相似（1 - 平均绝对差）
    """
    out = {"samples": samples, "models": {}, "similarity": {"models": [], "matrix": [], "verdict": []}}
    vectors: dict[str, dict[tuple[int, str], float]] = {}
    for model in models:
        res_dir = ROOT / "local" / "results" / "all_models" / model / "results"
        per_lang = {}
        vec: dict[tuple[int, str], float] = {}
        tot_slots = tot_pass = 0
        all_correct = all_wrong = unstable = passed_any = 0
        for q in qids:
            for lang in langs:
                key = LANG_KEY.get(lang, lang.lower())
                votes = []
                for k in range(1, samples + 1):
                    f = res_dir / str(q) / f"{q}_{key}_{k}.json"
                    if not f.exists():
                        continue
                    try:
                        votes.append(json.loads(f.read_text(encoding="utf-8")).get("ac_status"))
                    except Exception:  # noqa: BLE001
                        continue
                if not votes:
                    continue
                n = len(votes)
                c = sum(1 for v in votes if v == "Accepted")
                rate = c / n
                vec[(q, lang)] = rate
                tot_slots += 1
                tot_pass += rate
                if c > 0:
                    passed_any += 1
                if c == n:
                    all_correct += 1
                elif c == 0:
                    all_wrong += 1
                else:
                    unstable += 1
                row = per_lang.setdefault(lang, {"slots": 0, "pass1": 0.0, "passN": 0, "unstable": 0})
                row["slots"] += 1
                row["pass1"] += rate
                row["passN"] += 1 if c > 0 else 0
                row["unstable"] += 1 if 0 < c < n else 0
        if tot_slots == 0:
            continue
        vectors[model] = vec
        for row in per_lang.values():
            row["pass1"] = round(row["pass1"] / row["slots"], 4)
            row["passN_rate"] = round(row["passN"] / row["slots"], 4)
            row["unstable_rate"] = round(row["unstable"] / row["slots"], 4)
        out["models"][model] = {
            "slots": tot_slots,
            "pass1": round(tot_pass / tot_slots, 4),
            "passN_rate": round(passed_any / tot_slots, 4),
            "all_correct": all_correct,
            "all_wrong": all_wrong,
            "unstable": unstable,
            "stability": round(all_correct / tot_slots, 4),
            "instability": round(unstable / tot_slots, 4),
            "per_lang": per_lang,
        }

    # 行为相似性矩阵：只比较两个模型都有结果的槽位
    names = [m for m in models if m in vectors]
    matrix, verdict = [], []
    for a in names:
        row_s, row_v = [], []
        for b in names:
            common = set(vectors[a]) & set(vectors[b])
            if not common:
                row_s.append(None)
                row_v.append(None)
                continue
            diff = sum(abs(vectors[a][s] - vectors[b][s]) for s in common) / len(common)
            same = sum(1 for s in common if (vectors[a][s] >= 0.5) == (vectors[b][s] >= 0.5))
            row_s.append(round(1 - diff, 4))
            row_v.append(round(same / len(common), 4))
        matrix.append(row_s)
        verdict.append(row_v)
    out["similarity"] = {"models": names, "matrix": matrix, "verdict": verdict}
    return out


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
    ap.add_argument("--samples", type=int, default=1,
                    help="每个槽位生成几个候选（pass@k 的 k）；>1 时会升温采样")
    ap.add_argument("--temperature", type=float, default=0.0,
                    help="采样温度；samples>1 时默认 0.7")
    ap.add_argument("--behavior-problems", type=int, default=5,
                    help="批次末尾为前 N 道题预算行为矩阵（0=不算）；点击即可查看")
    ap.add_argument("--behavior-cases", type=int, default=5,
                    help="预算行为矩阵时每题采样多少个用例")
    args = ap.parse_args()

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    langs = [x.strip() for x in args.languages.split(",") if x.strip()]
    qids = []
    # utf-8-sig：Windows 下用 PowerShell 生成的清单常带 BOM，
    # 用 utf-8 读会让第一个题号变成 "﻿40" 而被丢弃。
    for line in Path(args.qids_file).read_text(encoding="utf-8-sig").splitlines():
        s = line.split("#", 1)[0].strip()
        # 兼容两种写法：一行一个题号，或逗号分隔（其它工具用的是后者）
        for part in s.replace(",", " ").split():
            if part.isdigit():
                qids.append(int(part))
    qset = set(qids)

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    log = BATCH_DIR / f"{args.batch}.log"
    status = Status(args.batch, models)
    if not qids:
        raise SystemExit(f"题目清单为空：{args.qids_file}")
    # 注意：不要写回 --qids-file 本身。之前用 <batch>.qids.txt 作输出，
    # 与用户传入的清单同名，解析失败时会把源文件覆盖成空。
    qids_file = BATCH_DIR / f"{args.batch}.qids.used.txt"
    qids_file.write_text(",".join(str(q) for q in qids), encoding="utf-8")

    status.set(state="running", stage="prepare", qids=sorted(qset),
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

    samples = max(1, args.samples)
    # 前端进度条用：期望槽位 = 记录数 × 采样数（每模型）
    status.set(languages=langs, slots_expected=len(recs) * samples)
    temperature = args.temperature if args.temperature > 0 else (0.7 if samples > 1 else 0.0)

    for model in models:
        status.model(model, state="generating", samples=samples)
        for k in range(1, samples + 1):
            status.set(stage=f"generate:{model}:{k}/{samples}")
            out = BATCH_DIR / f"{args.batch}.{model}.s{k}.json"
            if not args.skip_generate:
                if not args.key:
                    status.set(state="failed", message="缺少 API key（--key 或 MCIBENCH_API_KEY）")
                    return
                run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.gen_pilot", "--key", args.key,
                     "--model", model, "--workers", str(args.workers), "--max-tokens", str(args.max_tokens),
                     "--temperature", str(temperature),
                     "--records", str(records.relative_to(ROOT)), "--out", str(out.relative_to(ROOT))], log)
            if out.exists():
                run([PY, "-B", "-X", "utf8", str(ROOT / "tmp" / "insert_eval500.py"), model, str(out),
                     "--attempt", str(k)], log)
                try:
                    d = json.loads(out.read_text(encoding="utf-8"))
                    status.model(model, generated=len(d.get("results") or []))
                except Exception:  # noqa: BLE001
                    pass

        status.model(model, state="judging")

        def count_judged(upto: int) -> int:
            """只数本批 (qid, 语言, 第 k 次) 对应的结果文件。

            旧实现用 rglob 按 qid 数，会把历史批次同题的结果也算进来
            （q40 上就多算了 50 条），进度条会瞬间跳过 55%。
            """
            n = 0
            base = ROOT / "local" / "results" / "all_models" / model / "results"
            for rec in recs:
                q = rec["problem_id"]
                label = rec["target_lang"]
                key = LANG_KEY.get(label, label.lower())
                d = base / str(q)
                for kk in range(1, upto + 1):
                    if (d / f"{q}_{key}_{kk}.json").exists():
                        n += 1
            return n

        for k in range(1, samples + 1):
            status.set(stage=f"judge:{model}:{k}/{samples}")
            run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.judge_lcb_batch",
                 "--models", model, "--qids-file", str(qids_file.relative_to(ROOT)),
                 "--workers", "3", "--attempt", str(k)], log)
            run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.judge_compact_fallback",
                 "--models", model, "--qids-file", str(qids_file.relative_to(ROOT)),
                 "--langs", "c,cpp"], log)
            status.model(model, judged=count_judged(k))
        # 判题失败要显式暴露：Docker 掉线时 judge 会逐条失败但退出码仍是 0，
        # 批次看起来"完成"其实没有结果。
        fails = ROOT / "local/results/lcb_judge_failures.csv"
        if fails.exists():
            try:
                rows = fails.read_text(encoding="utf-8-sig").splitlines()[1:]
                mine = [r for r in rows if r.startswith(model + ",")]
                if mine:
                    status.model(model, failed=len(mine))
                    status.set(message=f"{model} 有 {len(mine)} 条判题失败（多为 Docker 未运行）")
            except Exception:  # noqa: BLE001
                pass

        status.model(model, judged=count_judged(samples), state="done")

    # 计算 pass@k 与稳定性指标（多候选时才有意义）
    status.set(stage="metrics", message="计算 pass@k 与稳定性")
    metrics = compute_metrics(models, qids, langs, samples)
    metrics_path = BATCH_DIR / f"{args.batch}.metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
    status.set(metrics=str(metrics_path))

    # 预算行为矩阵：判题阶段就生成，前端点开即看（不再现场重跑）
    if args.behavior_problems > 0 and samples > 1:
        behave = qids[: min(args.behavior_problems, len(qids))]
        status.set(stage="behavior", message="计算行为相似性矩阵",
                   behavior_total=len(behave), behavior_done=0)
        for i, q in enumerate(behave, 1):
            run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.behavior_matrix",
                 "--batch", args.batch, "--qid", str(q),
                 "--samples", str(samples), "--max-cases", str(args.behavior_cases),
                 "--workers", str(args.workers), "--langs", ",".join(langs)], log)
            status.set(behavior_done=i, message=f"行为矩阵 {i}/{len(behave)}（q{q}）")

    # 导入本批独立库：用白名单（--only-models）。
    # 白名单能让导入器跳过其它模型的身份校验：1 个模型约 2 分钟，
    # 用"排除法"则要对全部 4 万多条结果逐条校验，要 30 分钟以上。
    status.set(stage="import", message="写入批次库")
    out_db = DATA / f"local_{args.batch}.db"
    cmd = [PY, "-u", "-B", "-X", "utf8", "-m", "local.dashboard.scripts.import_local_results",
           "--out", str(out_db), "--only-models", ",".join(models),
           "--qids", ",".join(str(q) for q in qids)]
    rc = run(cmd, log)
    status.set(state="done" if rc == 0 else "failed", stage="done",
               message="批次库已生成" if rc == 0 else "批次库导入失败，见日志")
    print(json.dumps({"batch": args.batch, "database": str(out_db), "rc": rc}, ensure_ascii=False))


if __name__ == "__main__":
    main()