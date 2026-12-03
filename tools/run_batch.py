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


# --------------------------------------------------------------------------
# 代码翻译批次：源语言代码 -> 目标语言译文 -> 判题 -> pass@k / 行为保持率
# --------------------------------------------------------------------------
MAIN_DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"


def _trans_prompt(source_code: str, interface: str, src_label: str, tgt_label: str) -> str:
    """与 SFT 训练数据同一套翻译提示词（SFT/data/loader.build_translation_prompt）。"""
    return f"""Task Description:
- You need to translate the given source programming language program code into the corresponding target programming language according to the given function/class interface.
- Source programming language: {src_label}
- Target programming language: {tgt_label}
- Source programming code: {source_code}
- The interface must not be modified, and the input/output types must remain consistent.
- Only the function body/class method implementation should be provided. Do not include main(), test cases, comments, or any explanation.
- **Critical Requirement:** Output ONLY the code of the function body/class methods.
  - No explanations, no analysis, no comments (including inline comments).
  - No test cases, main() function, or any code outside the required function/class methods.
  - No additional text before, between, or after the code.
  - Stop immediately after the final line of the solution code.
Function/class interface:
{interface}
"""


def load_generated(model: str, qid: int, label: str, attempt: int) -> str | None:
    """取该模型此前生成的源代码（gen_codes），翻译的输入只来自这里。"""
    import sqlite3
    con = sqlite3.connect("file:" + str(MAIN_DB) + "?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT code FROM gen_codes WHERE model_name=? AND qid=? AND language=? AND attempt_num=?",
            (model, qid, label, attempt)).fetchone()
    finally:
        con.close()
    return row[0] if row and row[0] else None


def _gen_result_status(model: str, qid: int, key: str, attempt: int) -> str | None:
    """源代码自己的判题结论，用于算"行为保持率"。"""
    p = ROOT / "local" / "results" / "all_models" / model / "results" / str(qid) / f"{qid}_{key}_{attempt}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("ac_status")
    except Exception:  # noqa: BLE001
        return None


def compute_trans_metrics(model: str, qids: list[int], src_key: str, tgt_keys: list[str],
                          samples: int, result_dir: Path) -> dict:
    """按 (源语言, 目标语言) 统计 pass@1 / pass@N / 稳定性 / 行为保持率。"""
    out = {"task": "trans", "samples": samples, "src": src_key,
           "targets": tgt_keys, "models": {model: {"pairs": {}}}}
    for tgt in tgt_keys:
        slots = pass1 = passN = stable = unstable = preserved = comparable = 0
        for q in qids:
            votes = []
            for k in range(1, samples + 1):
                p = result_dir / str(q) / f"{q}_{src_key}_{tgt}_{k}.json"
                if not p.exists():
                    continue
                try:
                    status = json.loads(p.read_text(encoding="utf-8")).get("ac_status")
                except Exception:  # noqa: BLE001
                    continue
                votes.append(status == "Accepted")
                src_status = _gen_result_status(model, q, src_key, k)
                if src_status:
                    comparable += 1
                    if (src_status == "Accepted") == (status == "Accepted"):
                        preserved += 1
            if not votes:
                continue
            n, c = len(votes), sum(votes)
            slots += 1
            pass1 += c / n
            passN += 1 if c else 0
            if c == n:
                stable += 1
            elif c == 0:
                pass
            else:
                unstable += 1
        if not slots:
            continue
        # 源程序自己的通过率：和翻译后的对比，才看得出"翻译掉了多少"
        src_votes = []
        for q in qids:
            for k in range(1, samples + 1):
                status = _gen_result_status(model, q, src_key, k)
                if status:
                    src_votes.append(status == "Accepted")
        out["models"][model]["pairs"][f"{src_key}->{tgt}"] = {
            "src": src_key, "tgt": tgt, "slots": slots,
            "pass1": round(pass1 / slots, 4),
            "passN_rate": round(passN / slots, 4),
            "stability": round(stable / slots, 4),
            "instability": round(unstable / slots, 4),
            "source_pass1": round(sum(src_votes) / len(src_votes), 4) if src_votes else None,
            "source_slots": len(src_votes),
            "preservation": round(preserved / comparable, 4) if comparable else None,
            "preservation_slots": comparable,
        }
    return out


def _ensure_sources(models, src_keys, qids, samples, args, work, qids_file, temperature, status, log):
    """--source-mode generate：源语言没有生成结果时，先现场生成并判题。"""
    from local.common import KEY_TO_LABEL as K2L

    recs_all = [json.loads(l) for l in RECORDS.read_text(encoding="utf-8").splitlines() if l.strip()]
    for model in models:
        for src_key in src_keys:
            label = K2L[src_key]
            todo = [q for q in qids if not load_generated(model, q, label, 1)]
            if not todo:
                continue
            todo_set = set(todo)
            records = [r for r in recs_all if r["problem_id"] in todo_set and r["target_lang"] == label]
            if not records:
                status.set(message=f"{label} 没有生成模板，跳过现场生成")
                continue
            status.set(message=f"现场生成 {len(records)} 条 {label} 源代码（{model}）")
            for k in range(1, samples + 1):
                status.set(stage=f"gen-source:{model}:{k}/{samples}")
                rec_file = work / f"source_{model}_{src_key}.s{k}.jsonl"
                rec_file.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                                    encoding="utf-8")
                out = work / f"source_{model}_{src_key}.s{k}.json"
                run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.gen_pilot",
                     "--key", args.key, "--model", model, "--workers", str(args.workers),
                     "--max-tokens", str(args.max_tokens), "--temperature", str(temperature),
                     "--records", str(rec_file.relative_to(ROOT)), "--out", str(out.relative_to(ROOT))], log)
                if out.exists():
                    run([PY, "-B", "-X", "utf8", str(ROOT / "tmp" / "insert_eval500.py"),
                         model, str(out), "--attempt", str(k)], log)
                run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.judge_lcb_batch",
                     "--models", model, "--qids-file", str(qids_file.relative_to(ROOT)),
                     "--workers", "3", "--attempt", str(k), "--langs", src_key], log)


def _write_trans_db(batch: str, models: list[str], qids: list[int], src_keys: list[str],
                    tgt_all: list[str], samples: int, work: Path, metrics: dict) -> Path | None:
    """翻译批次也落一个独立库，方便事后查/做切片（不写主库）。"""
    import sqlite3
    from local.common import KEY_TO_LABEL as K2L

    out = DATA / f"local_{batch}.db"
    if out.exists():
        out.unlink()
    con = sqlite3.connect(str(out))
    try:
        con.execute(
            "CREATE TABLE trans_slots (model TEXT, qid INTEGER, src TEXT, tgt TEXT,"
            " attempt INTEGER, status TEXT, correct INTEGER, total INTEGER,"
            " PRIMARY KEY (model, qid, src, tgt, attempt))")
        rows = 0
        for model in models:
            result_root = work / "results" / model
            if not result_root.is_dir():
                continue
            for src_key in src_keys:
                for tgt in tgt_all:
                    if tgt == src_key:
                        continue
                    for q in qids:
                        for k in range(1, samples + 1):
                            p = result_root / str(q) / f"{q}_{src_key}_{tgt}_{k}.json"
                            if not p.exists():
                                continue
                            try:
                                d = json.loads(p.read_text(encoding="utf-8"))
                            except Exception:  # noqa: BLE001
                                continue
                            con.execute(
                                "INSERT OR REPLACE INTO trans_slots VALUES (?,?,?,?,?,?,?,?)",
                                (model, q, K2L[src_key], K2L[tgt], k,
                                 d.get("ac_status"), d.get("total_correct", 0),
                                 d.get("total_testcases", 0)))
                            rows += 1
        con.commit()
    finally:
        con.close()
    print(f"写入 {out}（{rows} 个翻译槽位）", flush=True)
    return out

def run_trans(args, models: list[str], qids: list[int], qids_file: Path, status, log: Path) -> None:
    # 注意：不要 import local.common.LANGS（那是 key 列表），本模块顶层的 LANGS
    # 才是标签列表（Python3/Rust/...），这里用标签做全语言对展开。
    from local.common import KEY_TO_LABEL as K2L, load_snippet

    label_to_key = {v: k for k, v in K2L.items()}

    def to_key(value: str) -> str:
        """同时接受 key（python3）和标签（Python3）。"""
        value = value.strip()
        if value in K2L:
            return value
        if value in label_to_key:
            return label_to_key[value]
        raise SystemExit(f"未知语言：{value}")

    raw_src = args.src_lang.strip().lower()
    if raw_src == "all":
        # 全语言对：每个语言都当一次源语言，目标为其余全部语言
        src_keys = [label_to_key[label] for label in LANGS]
    else:
        src_keys = [to_key(args.src_lang)]

    tgt_all: list[str] = []
    for part in args.languages.split(","):
        if part.strip():
            key = to_key(part)
            if key not in tgt_all:
                tgt_all.append(key)
    if not tgt_all and len(src_keys) == 1:
        raise SystemExit("目标语言为空")
    if len(src_keys) > 1:
        # 全语言对时目标是"除自己以外的全部语言"
        tgt_all = [label_to_key[label] for label in LANGS]

    samples = max(1, args.samples)
    temperature = args.temperature if args.temperature > 0 else (0.7 if samples > 1 else 0.0)

    work = ROOT / "local" / "results" / "trans" / args.batch
    work.mkdir(parents=True, exist_ok=True)

    status.set(task="trans",
               src=(K2L[src_keys[0]] if len(src_keys) == 1 else "全部"),
               targets=[K2L[t] for t in tgt_all],
               slots_expected=len(qids) * len(tgt_all) * samples)

    if args.source_mode == "generate":
        if not args.key:
            status.set(state="failed", message="缺少 API key（--key 或 MCIBENCH_API_KEY）")
            return
        _ensure_sources(models, src_keys, qids, samples, args, work, qids_file,
                        temperature, status, log)

    for src_key in src_keys:
        tgt_keys = [t for t in tgt_all if t != src_key]
        if not tgt_keys:
            continue
        if len(src_keys) > 1:
            status.set(current_src=K2L[src_key])
        for model in models:
            code_root = work / "codes" / model
            result_root = work / "results" / model
            source_dir = work / "sources" / model
            code_root.mkdir(parents=True, exist_ok=True)
            result_root.mkdir(parents=True, exist_ok=True)
            source_dir.mkdir(parents=True, exist_ok=True)

            status.model(model, state="translating", samples=samples)
            missing: list[str] = []
            for k in range(1, samples + 1):
                status.set(stage=f"translate:{model}:{k}/{samples}")
                records = []
                for qid in qids:
                    source = load_generated(model, qid, K2L[src_key], k)
                    if not source:
                        missing.append(f"q{qid}#{k}")
                        continue
                    # 落一份源程序快照，详情页并排显示用（不依赖主库）
                    snap = source_dir / f"{qid}_{K2L[src_key]}_{k}.txt"
                    if not snap.exists():
                        snap.write_text(source, encoding="utf-8")
                    for tgt in tgt_keys:
                        records.append({
                            "qid": qid, "src": src_key, "tgt": tgt, "attempt": k,
                            "prompt": _trans_prompt(source, load_snippet(qid, tgt),
                                                    K2L[src_key], K2L[tgt]),
                        })
                if not records:
                    continue
                if not args.key:
                    status.set(state="failed", message="缺少 API key（--key 或 MCIBENCH_API_KEY）")
                    return
                rec_file = work / f"{model}.{src_key}.s{k}.jsonl"
                rec_file.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                                    encoding="utf-8")
                run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.trans_pilot",
                     "--key", args.key, "--model", model, "--workers", str(args.workers),
                     "--max-tokens", str(args.max_tokens), "--temperature", str(temperature),
                     "--records", str(rec_file.relative_to(ROOT)),
                     "--out-dir", str(code_root.relative_to(ROOT))], log)
                status.model(model, generated=len(list(code_root.glob("*.txt"))))

            if missing and len(src_keys) == 1:
                status.set(message=f"{len(set(missing))} 个槽位缺源代码（该模型未在源语言上生成过），已跳过")

            status.model(model, state="judging")
            for k in range(1, samples + 1):
                status.set(stage=f"judge:{model}:{k}/{samples}")
                run([PY, "-u", "-B", "-X", "utf8", "-m", "local.judge", "-submit_trans",
                     f"{args.batch}_{src_key}",
                     "--code_root", str(code_root), "--out_dir", str(result_root),
                     "-id_list", ",".join(str(q) for q in qids), "--max_workers", "3"], log)
                done = len(list(result_root.glob("*/*.json"))) if result_root.exists() else 0
                status.model(model, judged=done)
            status.model(model, state="done")

    status.set(stage="metrics", message="计算 pass@k 与行为保持率")
    metrics = {"task": "trans", "samples": samples,
               "src": (K2L[src_keys[0]] if len(src_keys) == 1 else "全部"),
               "targets": [K2L[t] for t in tgt_all], "models": {}}
    for model in models:
        pairs = {}
        for src_key in src_keys:
            tgt_keys = [t for t in tgt_all if t != src_key]
            if not tgt_keys:
                continue
            sub = compute_trans_metrics(model, qids, src_key, tgt_keys, samples,
                                        work / "results" / model)
            pairs.update(sub["models"][model]["pairs"])
        metrics["models"][model] = {"pairs": pairs}
    metrics_path = BATCH_DIR / f"{args.batch}.metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
    db_path = _write_trans_db(args.batch, models, qids, src_keys, tgt_all, samples, work, metrics)
    status.set(metrics=str(metrics_path), **({"database": str(db_path)} if db_path else {}))

    # 预算行为矩阵（单源语言时才有明确的"源程序"行）
    if args.behavior_problems > 0 and len(src_keys) == 1:
        behave = qids[: min(args.behavior_problems, len(qids))]
        status.set(stage="behavior", message="计算行为相似性矩阵",
                   behavior_total=len(behave), behavior_done=0)
        for i, q in enumerate(behave, 1):
            run([PY, "-u", "-B", "-X", "utf8", "-m", "local.tools.behavior_matrix",
                 "--batch", args.batch, "--qid", str(q), "--samples", str(samples),
                 "--max-cases", str(args.behavior_cases), "--workers", str(args.workers)], log)
            status.set(behavior_done=i, message=f"行为矩阵 {i}/{len(behave)}（q{q}）")

    status.set(stage="done", state="done", message="翻译批次完成")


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
    ap.add_argument("--task", default="gen", choices=("gen", "trans"),
                    help="gen=代码生成；trans=代码翻译（--languages 此时是目标语言）")
    ap.add_argument("--src-lang", default="", help="翻译的源语言 key（如 python3）；all=全语言对")
    ap.add_argument("--source-mode", default="existing", choices=("existing", "generate"),
                    help="翻译源码来源：existing=复用已有生成结果；generate=缺失时现场生成")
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

    if args.task == "trans":
        # 翻译批次：源语言代码复用该模型已有的生成结果，译文落 Submit_Trans 布局后由 judge.py 判题
        run_trans(args, models, qids, qids_file, status, log)
        return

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