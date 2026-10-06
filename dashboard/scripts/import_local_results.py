# -*- coding: utf-8 -*-
"""把本地判题的数据汇总成 `local/dashboard` 用的 SQLite 库。

数据来源（全部只读）
--------------------
1. `local/results/historical_audit/judged_cache.jsonl`
   对拍缓存：每一行是一个「本地判 vs LeetCode 判」的配对槽位。**这是核心数据**。
2. `SFT_Full/Submit_Result/*_local/`
   本地判题的原始结果（9 字段 LeetCode schema，与主仪表盘同构）。
3. `local/testcases/<qid>/cases.json`
   本地语料规模——修复工作的直接产出。
4. `MCIBench-test/dashboard/packages/server/data/mcibench.db`（**只读**）
   题库元数据（标题/难度/是否基准题）。只 SELECT，不写。

产出
----
`local/dashboard/packages/server/data/local.db`，自带全部数据，运行时不依赖上面任何一项。

用法
----
    python -m local.dashboard.scripts.import_local_results
    python -m local.dashboard.scripts.import_local_results --show
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from local.common import TESTCASES_DIR  # noqa: E402

DASH = REPO / "local" / "dashboard"
OUT_DB = DASH / "packages" / "server" / "data" / "local.db"
CACHE = REPO / "local" / "results" / "historical_audit" / "judged_cache.jsonl"
ORIG_DB = REPO / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
RESULT_ROOT = REPO / "SFT_Full" / "Submit_Result"
ACCEPTED = "Accepted"

# 主仪表盘把 source_type 硬编码成 generation/translation。本地判题沿用同一套
# 取值（gen 对应 generation，trans 对应 translation），因为对拍槽位本来就按
# 这两个任务组织；"来源是本地还是 LeetCode"由 judge 字段表达，不混在 source_type 里。
TASK_TO_SOURCE = {"gen": "generation", "trans": "translation"}

MODEL_RE = re.compile(r"(Qwen3[-\w.]*?)(?:_server|_zxy|$)")


def parse_model(run: str) -> str:
    """从 run 名里取模型名，例如
    `G_baseline_Qwen3-8B_server_pro6000_short_cand5` -> `Qwen3-8B`。"""
    m = MODEL_RE.search(run)
    return m.group(1) if m else run


def parse_task(run: str) -> str:
    """`G_`/`GT_` 用生成任务的题，`T_` 用翻译任务。"""
    return "trans" if run.startswith("T_") else "gen"


def classify(leetcode: str, local: str, has_corpus: bool) -> str:
    """与 `local/audit/report.py` 的 classify 保持一致（同一套口径）。"""
    if not has_corpus:
        return "no_corpus"
    if leetcode == local:
        return "agrees"
    if local == ACCEPTED:
        return "false_ac"
    if leetcode == ACCEPTED:
        return "false_wa"
    return "same_neg"


SCHEMA = """
DROP TABLE IF EXISTS problems;
CREATE TABLE problems (
    qid INTEGER PRIMARY KEY,
    title TEXT, slug TEXT, difficulty TEXT, url TEXT,
    is_benchmark INTEGER, is_generation_benchmark INTEGER, is_translation_benchmark INTEGER,
    corpus_cases INTEGER,            -- 本地语料条数（0 表示不在本地评测集）
    in_ft_test INTEGER               -- 是否属于 100 题评测集
);

DROP TABLE IF EXISTS runs;
CREATE TABLE runs (
    run TEXT PRIMARY KEY,
    model TEXT, task TEXT, source_type TEXT,
    slots INTEGER, local_ac INTEGER, leetcode_ac INTEGER
);

DROP TABLE IF EXISTS slots;
CREATE TABLE slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run TEXT, model TEXT, task TEXT, source_type TEXT,
    qid INTEGER, lang TEXT, src_lang TEXT, tgt_lang TEXT, cand INTEGER,
    leetcode TEXT, local TEXT,
    klass TEXT,                      -- agrees/false_ac/false_wa/same_neg/no_corpus
    has_corpus INTEGER
);

DROP TABLE IF EXISTS local_results;
CREATE TABLE local_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_name TEXT, model TEXT, task TEXT, source_type TEXT,
    qid INTEGER, lang TEXT, src_lang TEXT, tgt_lang TEXT, cand INTEGER,
    state TEXT, ac_status TEXT, total_testcases INTEGER, total_correct INTEGER,
    runtime TEXT, memory TEXT
);

DROP TABLE IF EXISTS corpus_fixes;
CREATE TABLE corpus_fixes (
    qid INTEGER, kind TEXT, note TEXT
);

CREATE INDEX idx_slots_qid ON slots(qid);
CREATE INDEX idx_slots_model ON slots(model);
CREATE INDEX idx_slots_klass ON slots(klass);
CREATE INDEX idx_slots_run ON slots(run);
CREATE INDEX idx_lr_qid ON local_results(qid);
"""

# 本次工作修过语料的题（写进库里供前端标注）
CORPUS_FIXES = [
    (624, "A 输入保证", "删除降序子数组（违反 arrays[i] 升序保证），false_wa 9/9"),
    (1298, "A 输入保证", "status 与 candies 长度不等，删除该用例"),
    (1338, "A 输入保证", "arr 长度为奇数（题面要求偶数），删除 3 条"),
    (1304, "B 任意合法答案", "加 sum_zero 答案谓词，8 语言接入，false_wa 19/19"),
    (1922, "C int64", "按声明类型放行 int64，n 上限 2^31-1 → 2^53-1，16/16"),
    (2348, "C int64", "答案 5e9 可表示，7/7"),
    (1550, "D/E 规模", "补 n=1/2 边界 + 大规模，21/21"),
    (2179, "E 规模", "语料 11 → 10^5，答案达 1.67e14，8/8"),
    (2390, "E 规模", "字符串 10^5，5/5"),
    (1673, "E 定向搜索", "find_divergence 找到并列场景，4/4"),
    (2270, "E 规模", "57/57"),
    (2187, "E 规模", "12/12"),
    (2575, "E 规模", "19/20"),
    (2616, "E 规模", "10/10"),
    (2009, "E 规模", "4/4"),
    (1014, "E 规模", "3/3"),
    (2537, "E 规模", "2/2"),
    (2588, "E 规模", "1/3"),
    (1717, "E 规模", "1/3"),
    (1957, "E 规模", "0/3（硬件速度差异，不可复刻）"),
    (2145, "E 规模", "0/4（结构性不可敏感：溢出不改变答案）"),
]


def read_problem_meta() -> dict[int, dict]:
    """从主仪表盘的库里**只读**取题库元数据。

    用 `immutable=1`：告诉 SQLite 这个文件不会被改动，于是它**不会创建
    `-wal`/`-shm` 边车文件**。用 `mode=ro` 仍会在原目录留下那两个文件，
    那就等于动了别人的目录——虽然主库内容没变，也不该留下痕迹。
    """
    if not ORIG_DB.exists():
        print(f"  警告：找不到 {ORIG_DB}，题目元数据将为空")
        return {}
    conn = sqlite3.connect(f"file:{ORIG_DB}?immutable=1", uri=True)
    out: dict[int, dict] = {}
    try:
        cur = conn.execute(
            "SELECT qid,title,slug,difficulty,is_benchmark,"
            "is_generation_benchmark,is_translation_benchmark FROM problems")
        for qid, title, slug, diff, isb, isg, ist in cur:
            out[qid] = {"title": title or "", "slug": slug or "",
                        "difficulty": diff or "",
                        "is_benchmark": isb, "is_generation_benchmark": isg,
                        "is_translation_benchmark": ist}
    finally:
        conn.close()
    return out


def corpus_size(qid: int) -> int:
    p = TESTCASES_DIR / str(qid) / "cases.json"
    if not p.exists():
        return 0
    try:
        return len(json.loads(p.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true", help="只打印统计，不写库")
    args = ap.parse_args()

    OUT_DB.parent.mkdir(parents=True, exist_ok=True)
    if OUT_DB.exists() and not args.show:
        OUT_DB.unlink()

    print("读取题目元数据（只读主库）…")
    meta = read_problem_meta()
    print(f"  {len(meta)} 题")

    print("读取对拍缓存…")
    rows: list[dict] = []
    if CACHE.exists():
        with CACHE.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    rows.append(json.loads(line))
    print(f"  {len(rows)} 个槽位")

    print("读取本地判题结果目录…")
    local_rows: list[dict] = []
    if RESULT_ROOT.exists():
        for d in sorted(RESULT_ROOT.iterdir()):
            if not d.is_dir() or "_local" not in d.name:
                continue
            run_name = d.name.replace("Submit_Results_", "").replace("_local", "")
            # 布局是 <run>/<qid>/<qid>_<lang>_<cand>.json，按题目分子目录。
            files = [f for f in d.rglob("*.json") if f.name != "judge_meta.json"]
            if not files:
                continue
            model = parse_model(run_name)
            for f in files:
                m = re.match(r"^(?P<qid>\d+)_(?P<lang>[a-zA-Z0-9#]+)_"
                             r"(?:(?P<src>[a-zA-Z0-9#]+)_(?P<tgt>[a-zA-Z0-9#]+)_)?"
                             r"(?P<cand>\d+)\.json$", f.name)
                if not m:
                    continue
                try:
                    j = json.loads(f.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                gd = m.groupdict()
                is_trans = gd["src"] is not None
                local_rows.append({
                    "run_name": run_name, "model": model,
                    "task": "trans" if is_trans else "gen",
                    "source_type": TASK_TO_SOURCE["trans" if is_trans else "gen"],
                    "qid": int(gd["qid"]),
                    "lang": gd["lang"] if not is_trans else (gd["tgt"] or ""),
                    "src_lang": gd["src"] or "", "tgt_lang": gd["tgt"] or "",
                    "cand": int(gd["cand"]),
                    "state": j.get("state", ""), "ac_status": j.get("ac_status", ""),
                    "total_testcases": j.get("total_testcases", 0),
                    "total_correct": j.get("total_correct", 0),
                    "runtime": j.get("runtime", ""), "memory": j.get("memory", ""),
                })
    print(f"  {len(local_rows)} 条本地结果")

    if args.show:
        kl = Counter(classify(r["leetcode"], r["local"],
                              corpus_size(r["qid"]) > 0) for r in rows)
        print(f"\n分类分布: {dict(kl)}")
        print(f"本地结果按模型: {dict(Counter(r['model'] for r in local_rows))}")
        return

    conn = sqlite3.connect(OUT_DB)
    try:
        conn.executescript(SCHEMA)

        # 题目
        all_qids = set(meta) | {r["qid"] for r in rows} | {r["qid"] for r in local_rows}
        for q in sorted(all_qids):
            m = meta.get(q, {})
            cc = corpus_size(q)
            conn.execute(
                "INSERT OR REPLACE INTO problems VALUES (?,?,?,?,?,?,?,?,?,?)",
                (q, m.get("title", ""), m.get("slug", ""), m.get("difficulty", ""),
                 f"https://leetcode.com/problems/{m.get('slug','')}/" if m.get("slug") else "",
                 m.get("is_benchmark", 0), m.get("is_generation_benchmark", 0),
                 m.get("is_translation_benchmark", 0), cc, int(cc > 0)))

        # 槽位 + run 汇总
        by_run: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            has = corpus_size(r["qid"]) > 0
            task = parse_task(r["run"])
            rec = (r["run"], parse_model(r["run"]), task, TASK_TO_SOURCE[task],
                   r["qid"], r.get("lang") or "", r.get("src") or "",
                   r.get("tgt") or "", r.get("cand") or 0,
                   r.get("leetcode", ""), r.get("local", ""),
                   classify(r.get("leetcode", ""), r.get("local", ""), has), int(has))
            conn.execute(
                "INSERT INTO slots (run,model,task,source_type,qid,lang,src_lang,"
                "tgt_lang,cand,leetcode,local,klass,has_corpus) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rec)
            by_run[r["run"]].append(r)

        for run, rs in by_run.items():
            task = parse_task(run)
            conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?)",
                         (run, parse_model(run), task, TASK_TO_SOURCE[task],
                          len(rs), sum(1 for r in rs if r.get("local") == ACCEPTED),
                          sum(1 for r in rs if r.get("leetcode") == ACCEPTED)))

        # 本地结果
        conn.executemany(
            "INSERT INTO local_results (run_name,model,task,source_type,qid,lang,"
            "src_lang,tgt_lang,cand,state,ac_status,total_testcases,total_correct,"
            "runtime,memory) VALUES (:run_name,:model,:task,:source_type,:qid,:lang,"
            ":src_lang,:tgt_lang,:cand,:state,:ac_status,:total_testcases,"
            ":total_correct,:runtime,:memory)", local_rows)

        conn.executemany("INSERT INTO corpus_fixes VALUES (?,?,?)", CORPUS_FIXES)
        conn.commit()

        n_slots = conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0]
        n_kl = dict(conn.execute("SELECT klass,COUNT(*) FROM slots GROUP BY klass"))
        print(f"\n写入 {OUT_DB}")
        print(f"  文件大小 {OUT_DB.stat().st_size/1e6:.2f} MB")
        print(f"  problems={conn.execute('SELECT COUNT(*) FROM problems').fetchone()[0]}"
              f"  runs={conn.execute('SELECT COUNT(*) FROM runs').fetchone()[0]}"
              f"  slots={n_slots}"
              f"  local_results={conn.execute('SELECT COUNT(*) FROM local_results').fetchone()[0]}"
              f"  corpus_fixes={conn.execute('SELECT COUNT(*) FROM corpus_fixes').fetchone()[0]}")
        print(f"  分类分布: {n_kl}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
