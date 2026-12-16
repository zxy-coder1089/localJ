# -*- coding: utf-8 -*-
"""把本地判题的数据汇总成 `local/dashboard` 用的 SQLite 库。

设计
----
骨架来自主库 `submissions` 表在 **FT_test 100 题**上的全部模型判定（LeetCode 侧），
再叠加本地判定的结果。这样：

- 仪表盘**一上来就能列出全部模型**，不必等本地判题跑完；
- 本地判定随判随填，缺的标记为 `pending`，一眼能看出覆盖进度。

数据来源（全部只读）
--------------------
1. `MCIBench-test/dashboard/.../mcibench.db`（**只读**，`immutable=1`）
   - `submissions`  LeetCode 判定（全部模型）
   - `problems`     题库元数据
2. `local/results/all_models/<model>/results/`   本脚本配套的本地判题结果
3. `SFT_Full/Submit_Result/*_local/`             早期单个模型的本地判题结果
4. `local/results/historical_audit/judged_cache.jsonl`  对拍缓存（含非 FT_test 题）
5. `local/testcases/<qid>/cases.json`            本地语料条数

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
import os
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from functools import lru_cache
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from local.common import LABEL_TO_KEY, load_eval_bank_qids, load_ft_test_qids  # noqa: E402

DASH = REPO / "local" / "dashboard"
OUT_DB = DASH / "packages" / "server" / "data" / "local.db"
ORIG_DB = REPO / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"
CACHE = REPO / "local" / "results" / "historical_audit" / "judged_cache.jsonl"
ALL_MODELS = REPO / "local" / "results" / "all_models"
_BATCH_ROOT = os.environ.get("MCI_BATCH_ROOT")
if _BATCH_ROOT:
    ALL_MODELS = Path(_BATCH_ROOT) / "models"
    SUBMISSION_DB = Path(_BATCH_ROOT) / "candidates.db"
RESULT_ROOT = REPO / "SFT_Full" / "Submit_Result"
ACCEPTED = "Accepted"

TASK_TO_SOURCE = {"gen": "generation", "trans": "translation"}
MODEL_RE = re.compile(r"(Qwen3[-\w.]*?)(?:_server|_zxy|$)")

# 不进仪表盘的模型。原始判题结果照旧保留在 local/results/all_models/ 下，
# 这里只是**不展示**——而且要把"排除了谁、为什么"写进库让前端显示出来，
# 否则看数的人不知道少了哪几块。
EXCLUDED_MODELS: dict[str, str] = {
    "deepseek-v3.2":
        "历史排除策略：LC 与本地编译状态曾存在异常差异，可能涉及代码清洗或提交版本。"
        "缺少 LC 提交原文或哈希，原因尚未证实；排除不代表当前模型表现已被验证。",
    "qwen3-4b-g-sft":
        "历史排除策略：源码库缺少该模型对应的生成代码，只有 LeetCode 侧记录，"
        "尚无法完成同一份代码的本地对拍。",
    "qwen3-32b":
        "历史排除策略：曾观察到编译状态差异，疑似存在评测管线差异，"
        "原因未证实。暂时沿用排除范围，需补齐同源代码证据后重新评估。",
}

SCHEMA = """
DROP TABLE IF EXISTS problems;
CREATE TABLE problems (
    qid INTEGER PRIMARY KEY,
    title TEXT, slug TEXT, difficulty TEXT, url TEXT,
    is_benchmark INTEGER, is_generation_benchmark INTEGER, is_translation_benchmark INTEGER,
    corpus_cases INTEGER,
    in_ft_test INTEGER,
    -- dev = 语料被改动过（改进就是用它的错误驱动的）
    -- holdout = 事后按修改历史分组，仅作描述性比较
    split TEXT
);

DROP TABLE IF EXISTS runs;
CREATE TABLE runs (
    run TEXT PRIMARY KEY,
    model TEXT, task TEXT, source_type TEXT,
    slots INTEGER, local_ac INTEGER, leetcode_ac INTEGER, judged INTEGER
);

DROP TABLE IF EXISTS slots;
CREATE TABLE slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run TEXT, model TEXT, task TEXT, source_type TEXT,
    qid INTEGER, lang TEXT, src_lang TEXT, tgt_lang TEXT, cand INTEGER,
    leetcode TEXT, local TEXT,
    klass TEXT,
    has_corpus INTEGER,
    origin TEXT,                     -- 兼容旧查询，等于 lc_origin
    lc_origin TEXT,                  -- 该槽位的 **LeetCode** 判定来自哪
    local_origin TEXT,               -- 该槽位的 **本地** 判定来自哪
    stale INTEGER,
    identity_status TEXT, identity_reason TEXT
);

DROP TABLE IF EXISTS local_results;
CREATE TABLE local_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_name TEXT, model TEXT, task TEXT, source_type TEXT,
    qid INTEGER, lang TEXT, src_lang TEXT, tgt_lang TEXT, cand INTEGER,
    state TEXT, ac_status TEXT, total_testcases INTEGER, total_correct INTEGER,
    runtime TEXT, memory TEXT,
    identity_status TEXT, identity_reason TEXT, identity_json TEXT
);

DROP TABLE IF EXISTS corpus_fixes;
CREATE TABLE corpus_fixes (qid INTEGER, kind TEXT, note TEXT);

DROP TABLE IF EXISTS excluded_models;
CREATE TABLE excluded_models (model TEXT PRIMARY KEY, reason TEXT);

CREATE INDEX idx_slots_qid ON slots(qid);
CREATE INDEX idx_slots_model ON slots(model);
CREATE INDEX idx_slots_klass ON slots(klass);
"""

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


def classify(leetcode: str, local: str, has_corpus: bool) -> str:
    """与 `local/audit/report.py` 的 classify 口径一致；多一个 pending 表示待判。

    `no_lc` 是新增的：主库里有 20 个槽位的 LeetCode 判定为空（提交没被 LC 记录）。
    这种槽位**不能**参与一致性统计——没有对照就没有一致性可言。
    此前它们被算成 false_ac（本地 AC + LC 空 -> 走 local == ACCEPTED 分支），
    等于把"不知道"当成了"不过"。
    """
    if not has_corpus:
        return "no_corpus"
    if not local:
        return "pending"
    if not leetcode:
        return "no_lc"
    if leetcode == local:
        return "agrees"
    if local == ACCEPTED:
        return "false_ac"
    if leetcode == ACCEPTED:
        return "false_wa"
    return "same_neg"


def slot_fields_full(leetcode: str, lv: str, has: bool, l_origin: str,
                     result: dict | None = None) -> dict:
    result = result or {}
    status = result.get("identity_status") or ("unverifiable" if lv else "missing")
    return {"local": lv, "local_origin": l_origin,
            "stale": int(status != "current"), "has_corpus": int(has),
            "klass": classify(leetcode, lv, has), "identity_status": status,
            "identity_reason": result.get("identity_reason") or
                               ("identity not available" if lv else "no result")}


# 2026-11-02：1000 -> 100。全部 254 道题的语料都不超过 100 条（实测最大 100），
# 两者在现有数据上完全等价；统一到 100 是为了和 judge_lcb_batch 的落盘配置一致，
# 否则导入时会把刚判完的 16k 个槽位全部判成 stale（config.max_cases 不匹配）。
CURRENT_CONFIG = {"max_cases": 100, "run_timeout_s": 5}


def inspect_result(payload: dict, *, model: str, qid: int, lang: str, cand: int,
                   environment_error: str = "") -> tuple[str, str]:
    """Match the canonical current profile; never infer freshness from a directory."""
    from local.harness.identity import (IDENTITY_SCHEMA, identity_errors,
        identity_mismatch, slot_identity, IdentityUnavailable, ImageUnavailable, result_errors)
    saved = payload.get("_identity")
    if isinstance(saved, dict) and saved.get("schema") != IDENTITY_SCHEMA:
        return "stale", "identity schema changed"
    errors = identity_errors(saved)
    if errors:
        return "unverifiable", ", ".join(errors)
    invalid_result = result_errors(payload)
    if invalid_result:
        return "unverifiable", ", ".join(invalid_result)
    if environment_error:
        return "unverifiable", environment_error
    try:
        current = slot_identity(SUBMISSION_DB if _BATCH_ROOT else ORIG_DB, qid=qid, model=model, lang=lang,
                                attempt=cand, config=CURRENT_CONFIG)
    except ImageUnavailable:
        raise
    except (IdentityUnavailable, OSError, sqlite3.Error) as e:
        return "unverifiable", str(e)
    mismatch = identity_mismatch(saved, current)
    return ("stale", ", ".join(mismatch)) if mismatch else ("current", "")


_QWEN_RE = re.compile(r"qwen3-(?:(\d)-(\d+)|(\d+))b")


def load_local_rows_tagged() -> list[dict]:
    """**两条路径共用的**本地结果装载器 —— 必须在这里打 `local_origin`。

    顺序要紧：`load_local_all_models()` 是当前口径的新结果，
    `load_local_early()` 是早期的单模型结果（旧语料、旧超时、旧编译器）。
    两者对 **qwen3-8b** 会撞同一批键，而索引是"后写覆盖先写"，
    所以必须把**新的放后面**，否则旧结果会把新结果盖掉
    （这个 bug 曾让 qwen3-8b 显示成 49.1%、188 个 false_wa）。

    **C-102**：增量路径此前**没有**给 `local_origin` 打标签就建索引，
    于是它写回去的来源恒为空串，与全量不一致（实测 N=0 vs 7148）。
    """
    early = [] if _BATCH_ROOT else load_local_early()
    for r in early:
        r.update(local_origin="early", identity_status="unverifiable",
                 identity_reason="legacy result without identity", identity_json="")
    fresh = load_local_all_models()
    for r in fresh:
        r["local_origin"] = "all_models"
    return early + fresh
def model_from_run(run: str) -> str:
    """把对拍缓存的 run 名映射成**主库 submissions 里的规范模型名**。

    两边的命名不一致，不映射就会把同一个模型算成两个：
        run 名                      submissions 里的名字
        G_baseline_Qwen3-8B_...  -> qwen3-8b
        G_sft_Qwen3-1-7B_...     -> qwen3-1.7b-g-sft
        T_baseline_Qwen3-4B_...  -> qwen3-4b
    """
    r = run.lower()
    m = _QWEN_RE.search(r)
    if not m:
        return run
    base = (f"qwen3-{m.group(1)}.{m.group(2)}b" if m.group(1)
            else f"qwen3-{m.group(3)}b")
    if "sft" in r:
        # GT_ 前缀是生成+翻译联合 SFT，必须排在 G/T 之前判，否则 "GT_sft_..."
        # 会被 startswith("g") 误判成 -g-sft（GT 的 run 名同时含 G 和 sft）。
        if r.startswith("gt"):
            return base + "-gt-sft"
        # G_ 前缀是代码生成任务的 SFT，T_ 前缀是翻译任务的 SFT。
        return base + ("-g-sft" if r.startswith("g") else "-t-sft")
    return base


def parse_model(run: str) -> str:
    return model_from_run(run)


def open_orig() -> sqlite3.Connection:
    """只读打开主库，同时读取已提交的 WAL 数据。"""
    return sqlite3.connect(ORIG_DB.resolve().as_uri() + "?mode=ro", uri=True)


SPLIT: dict[int, str] = {}


def load_split() -> dict[int, str]:
    """读开发集/留出集划分（见 local/gen_testcases/make_split.py）。

    该划分是事后描述性分组，不构成独立、无偏的留出验证。
    """
    p = REPO / "local" / "testcases" / "_split.json"
    if not p.exists():
        return {}
    m = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for q in m.get("dev", []):
        out[int(q)] = "dev"
    for q in m.get("holdout", []):
        out[int(q)] = "holdout"
    return out


@lru_cache(maxsize=None)
def corpus_size(qid: int) -> int:
    from local.common import TESTCASES_DIR
    p = TESTCASES_DIR / str(qid) / "cases.json"
    if not p.exists():
        return 0
    try:
        return len(json.loads(p.read_text(encoding="utf-8")))
    except Exception:  # noqa: BLE001
        return 0


def load_leetcode_side(ft: list[int]) -> list[dict]:
    """从主库取 FT_test 上全部模型的 LeetCode 判定（骨架）。"""
    if not ORIG_DB.exists():
        print(f"  警告：找不到主库 {ORIG_DB}")
        return []
    qs = ",".join(str(q) for q in ft)
    conn = open_orig()
    out: list[dict] = []
    try:
        cur = conn.execute(f"""
            SELECT qid, model_name, language, src_lang, tgt_lang, attempt_num,
                   ac_status, source_type
            FROM submissions
            WHERE qid IN ({qs}) AND attempt_num = 1
              AND source_type = 'generation' AND language <> ''""")
        for qid, model, label, src, tgt, cand, status, stype in cur:
            lang = LABEL_TO_KEY.get(label)
            if not lang:
                continue
            out.append({
                "qid": int(qid), "model": model, "lang": lang,
                "src_lang": src or "", "tgt_lang": tgt or "",
                "cand": int(cand or 1), "task": "gen",
                "source_type": TASK_TO_SOURCE["gen"],
                "leetcode": status or "", "origin": "submissions",
            })
    finally:
        conn.close()
    return out


def load_problem_meta() -> dict[int, dict]:
    if not ORIG_DB.exists():
        return {}
    conn = open_orig()
    out: dict[int, dict] = {}
    try:
        for qid, title, slug, diff, isb, isg, ist in conn.execute(
                "SELECT qid,title,slug,difficulty,is_benchmark,"
                "is_generation_benchmark,is_translation_benchmark FROM problems"):
            out[int(qid)] = {"title": title or "", "slug": slug or "",
                             "difficulty": diff or "", "is_benchmark": isb,
                             "is_generation_benchmark": isg,
                             "is_translation_benchmark": ist}
    finally:
        conn.close()
    return out


def load_local_all_models() -> list[dict]:
    """本脚本配套的本地判题结果：all_models/<model>/results/<qid>/*.json"""
    out: list[dict] = []
    environment_error = ""
    if not ALL_MODELS.exists():
        return out
    for model_dir in sorted(ALL_MODELS.iterdir()):
        if not model_dir.is_dir():
            continue
        # 白名单外的模型直接跳过：身份校验要逐条哈希代码与判题闭包，
        # 一个模型约 4000 条、耗时数分钟；批次导入只需要本批模型。
        if ONLY_MODELS and model_dir.name not in ONLY_MODELS:
            continue
        run_name = f"{model_dir.name}_local"
        for f in sorted((model_dir / "results").rglob("*.json")):
            m = re.match(r"^(?P<qid>\d+)_(?P<lang>[a-zA-Z0-9#]+)_(?P<cand>\d+)\.json$",
                         f.name)
            if not m:
                continue
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(j, dict):
                continue
            from local.harness.identity import ImageUnavailable
            try:
                status, reason = inspect_result(j, model=model_dir.name,
                    qid=int(m.group("qid")), lang=m.group("lang"), cand=int(m.group("cand")),
                    environment_error=environment_error)
            except ImageUnavailable as e:
                environment_error = "image unavailable: " + str(e)
                status, reason = "unverifiable", environment_error
            out.append({
                "identity_status": status, "identity_reason": reason,
                "identity_json": json.dumps(j.get("_identity"), ensure_ascii=False),
                "run_name": run_name, "model": model_dir.name, "task": "gen",
                "source_type": TASK_TO_SOURCE["gen"],
                "qid": int(m.group("qid")), "lang": m.group("lang"),
                "src_lang": "", "tgt_lang": "", "cand": int(m.group("cand")),
                "state": j.get("state", ""), "ac_status": j.get("ac_status", ""),
                "total_testcases": j.get("total_testcases", 0),
                "total_correct": j.get("total_correct", 0),
                "runtime": j.get("runtime", ""), "memory": j.get("memory", ""),
            })
    return out


def load_local_early() -> list[dict]:
    """早期 *_local 目录（布局 <run>/<qid>/<qid>_<lang>_<cand>.json）。"""
    out: list[dict] = []
    if not RESULT_ROOT.exists():
        return out
    for d in sorted(RESULT_ROOT.iterdir()):
        if not d.is_dir() or "_local" not in d.name:
            continue
        run_name = d.name.replace("Submit_Results_", "").replace("_local", "")
        model = parse_model(run_name)
        for f in sorted(d.rglob("*.json")):
            if f.name == "judge_meta.json":
                continue
            m = re.match(r"^(?P<qid>\d+)_(?P<lang>[a-zA-Z0-9#]+)_(?P<cand>\d+)\.json$",
                         f.name)
            if not m:
                continue
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            out.append({
                "run_name": run_name, "model": model, "task": "gen",
                "source_type": TASK_TO_SOURCE["gen"],
                "qid": int(m.group("qid")), "lang": m.group("lang"),
                "src_lang": "", "tgt_lang": "", "cand": int(m.group("cand")),
                "state": j.get("state", ""), "ac_status": j.get("ac_status", ""),
                "total_testcases": j.get("total_testcases", 0),
                "total_correct": j.get("total_correct", 0),
                "runtime": j.get("runtime", ""), "memory": j.get("memory", ""),
            })
    return out


def load_audit_cache() -> list[dict]:
    """对拍缓存：含非 FT_test 的题与 trans 任务，用于补充骨架之外的部分。"""
    out: list[dict] = []
    if not CACHE.exists():
        return out
    with CACHE.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            task = "trans" if r["run"].startswith("T_") else "gen"
            out.append({
                "qid": int(r["qid"]), "model": parse_model(r["run"]),
                "lang": r.get("lang") or "", "src_lang": r.get("src") or "",
                "tgt_lang": r.get("tgt") or "", "cand": int(r.get("cand") or 1),
                "task": task, "source_type": TASK_TO_SOURCE[task],
                "leetcode": r.get("leetcode", ""), "local": r.get("local", ""),
                "origin": "audit_cache",
            })
    return out


def refresh_local_only() -> None:
    """Refresh the same snapshot as a full import, within one SQLite transaction."""
    if not OUT_DB.exists():
        raise SystemExit(f"{OUT_DB} does not exist; run full import first")
    import_database(SimpleNamespace(show=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--incremental", action="store_true",
                    help="只把新出的本地判定写回，不重建库（可服务运行中执行）")
    ap.add_argument("--out", default="",
                    help="输出库路径；默认写 local.db。不同评测批次用不同文件，避免混在一起")
    ap.add_argument("--exclude-models", default="",
                    help="逗号分隔的模型名，本次构建不纳入（用于把其它批次排除在外）")
    ap.add_argument("--only-models", default="",
                    help="白名单：只纳入这些模型。批次隔离优先用它，比排除法可靠")
    ap.add_argument("--qids", default="",
                    help="只导入这些题号（逗号分隔）；批次库应该只含本批题目")
    ap.add_argument("--list-models", action="store_true",
                    help="只打印最终纳入的模型，不建库（用于校验过滤）")
    args = ap.parse_args()

    global OUT_DB
    if args.out:
        OUT_DB = Path(args.out).resolve()
    if args.exclude_models:
        for name in (x.strip() for x in args.exclude_models.split(",")):
            if name:
                EXCLUDED_MODELS[name] = "其它评测批次：本库按批次隔离，该模型属于别的批次。"
    global ONLY_MODELS
    ONLY_MODELS = {x.strip() for x in args.only_models.split(",") if x.strip()}
    if ONLY_MODELS:
        # 白名单模式下，凡是白名单外的模型一律排除；对不在白名单里的名字补上原因，
        # 让 excluded_models 表完整反映"本库为什么没有它"。
        for p in ALL_MODELS.iterdir() if ALL_MODELS.exists() else []:
            if p.is_dir() and p.name not in ONLY_MODELS:
                EXCLUDED_MODELS.setdefault(p.name, "其它评测批次：本库按批次隔离，该模型属于别的批次。")

    if args.incremental:
        refresh_local_only()
        return

    import_database(args)


ONLY_MODELS: set[str] = set()


def _allowed(model: str) -> bool:
    return (not ONLY_MODELS) or model in ONLY_MODELS


def import_database(args) -> None:
    corpus_size.cache_clear()
    # LC 骨架只有历史 100 题有 LeetCode 提交侧；评测题库标记（in_ft_test）改用当前 500 题。
    ft = load_ft_test_qids()
    bank = load_eval_bank_qids()
    print(f"FT_test 题数 = {len(ft)}；当前评测题库 = {len(bank)} 题")

    global SPLIT
    SPLIT = load_split()
    print(f"开发/留出划分：dev {sum(1 for v in SPLIT.values() if v=='dev')} 题，"
          f"holdout {sum(1 for v in SPLIT.values() if v=='holdout')} 题")

    print("读取题库元数据（只读主库）…")
    meta = load_problem_meta()
    print(f"  {len(meta)} 题")

    print("读取主库 LeetCode 判定（骨架，覆盖全部模型）…")
    skeleton = [] if _BATCH_ROOT else load_leetcode_side(ft)
    print(f"  {len(skeleton)} 槽位，{len({s['model'] for s in skeleton})} 个模型")

    print("读取本地判题结果…")
    # 顺序要紧：`load_local_all_models()` 是当前口径的新结果，
    # `load_local_early()` 是 SFT_Full 里早期的单模型结果（旧语料、旧超时、旧编译器）。
    # 两者对 **qwen3-8b** 会撞同一批键（qid,lang,cand），而下面建索引时是"后写覆盖先写"，
    # 所以必须把**新的放后面**，否则旧结果会把新结果盖掉。
    # 这个 bug 曾让 qwen3-8b 显示成 49.1%、188 个 false_wa——其实全是旧数据。
    #
    # 同时给每条打上 **local_origin**：本地判定的来源必须与 LeetCode 来源分开记录。
    # 此前两者解耦（origin 记的是 LC 来源），前端无法识别本地判定其实来自旧缓存——
    # qwen3-1.7b-g-sft 的 778 条就是这样被当成"当前口径"的。
    # **C-102**：与增量路径共用同一个装载器（标签只打一处）
    local_rows = load_local_rows_tagged()
    print(f"  {len(local_rows)} 条")

    print("读取对拍缓存…")
    cache = [] if _BATCH_ROOT else load_audit_cache()
    print(f"  {len(cache)} 槽位")

    # 本地判定索引：(task, model, qid, lang, src, tgt, cand) -> 结果
    def key(model, task, qid, lang, src, tgt, cand):
        return (task, model, qid, lang, src or "", tgt or "", cand)

    local_idx: dict[tuple, dict] = {}
    for r in local_rows:
        local_idx[key(r["model"], r["task"], r["qid"], r["lang"],
                      r["src_lang"], r["tgt_lang"], r["cand"])] = r
    for r in cache:
        k = key(r["model"], r["task"], r["qid"], r["lang"],
                r["src_lang"], r["tgt_lang"], r["cand"])
        if k not in local_idx and r.get("local"):
            local_idx[k] = {"ac_status": r["local"], "state": "",
                            "total_testcases": 0, "total_correct": 0,
                            "runtime": "", "memory": "",
                            "run_name": "audit_cache", "model": r["model"],
                            "task": r["task"], "source_type": r["source_type"],
                            "qid": r["qid"], "lang": r["lang"],
                            "src_lang": r["src_lang"], "tgt_lang": r["tgt_lang"],
                            "cand": r["cand"],
                            # 对拍缓存里的本地判定是旧口径（旧语料/旧超时/旧编译器）
                            "local_origin": "audit_cache"}

    # 组装槽位：骨架 ∪ 缓存，排除掉已判定为数据有问题的模型
    slots: dict[tuple, dict] = {}
    skipped = 0
    for s in skeleton:
        if s["model"] in EXCLUDED_MODELS or not _allowed(s["model"]):
            skipped += 1
            continue
        k = key(s["model"], s["task"], s["qid"], s["lang"],
                s["src_lang"], s["tgt_lang"], s["cand"])
        slots[k] = dict(s)
    for r in cache:
        if r["model"] in EXCLUDED_MODELS or not _allowed(r["model"]):
            skipped += 1
            continue
        k = key(r["model"], r["task"], r["qid"], r["lang"],
                r["src_lang"], r["tgt_lang"], r["cand"])
        if k not in slots:
            slots[k] = dict(r)
    if skipped:
        print(f"  已排除 {len(EXCLUDED_MODELS)} 个模型的 {skipped} 个槽位："
              f"{', '.join(EXCLUDED_MODELS)}")

    # 2026-11-02：骨架来自"LeetCode 提交"，而新导入的题库（LCB 154 题）
    # 没有 LeetCode 判定，压根不在骨架里 —— 只按骨架建槽会把这些题的
    # 本地结果**静默丢弃**（实测 8,556 条只进了 204 条）。
    # 这里补一轮：有本地结果但骨架里没有的，按 no_lc 建槽。
    added = 0
    for k, r in local_idx.items():
        if k in slots or r["model"] in EXCLUDED_MODELS or not _allowed(r["model"]):
            continue
        slots[k] = {
            "run": f"{r['model']}_local", "model": r["model"], "task": r["task"],
            "source_type": r.get("source_type") or "generation",
            "qid": r["qid"], "lang": r["lang"],
            "src_lang": r["src_lang"], "tgt_lang": r["tgt_lang"], "cand": r["cand"],
            "leetcode": "", "origin": "local_only", "lc_origin": "",
            "local_origin": r.get("local_origin") or "all_models",
            "has_corpus": 1 if corpus_size(r["qid"]) > 0 else 0,
        }
        added += 1
    if added:
        print(f"  骨架外补入 {added} 个槽位（无 LeetCode 判定的新题）")

    # 批次库只收本批题目：否则会把同一模型的历史结果（几百题）一起带进来，
    # 页面上的"题目列表"和通过率口径都会和批次对不上。
    if getattr(args, "qids", ""):
        qset = {int(x) for x in args.qids.replace(" ", ",").split(",") if x.strip().isdigit()}
        local_rows = [r for r in local_rows if r["qid"] in qset and _allowed(r["model"])]
        before = len(slots)
        slots = {k: v for k, v in slots.items() if v["qid"] in qset}
        print(f"  按题目过滤：{before} -> {len(slots)} 个槽位（{len(qset)} 道题）")

    if getattr(args, "list_models", False):
        models = sorted({s["model"] for s in slots.values()})
        print(f"纳入模型 {len(models)} 个: {', '.join(models)}")
        print(f"槽位 {len(slots)}")
        return

    if args.show:
        kl = Counter(classify(s.get("leetcode", ""),
                              local_idx.get(k, {}).get("ac_status", ""),
                              corpus_size(s["qid"]) > 0)
                     for k, s in slots.items())
        print(f"\n槽位 {len(slots)}，分类分布 {dict(kl)}")
        print(f"模型 {len({s['model'] for s in slots.values()})} 个")
        return

    OUT_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(OUT_DB, timeout=30)
    try:
        conn.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)

        all_qids = set(meta) | {s["qid"] for s in slots.values()} | {r["qid"] for r in local_rows}
        if getattr(args, "qids", ""):
            all_qids &= {s["qid"] for s in slots.values()} or set()
        for q in sorted(all_qids):
            m = meta.get(q, {})
            cc = corpus_size(q)
            conn.execute(
                "INSERT OR REPLACE INTO problems VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (q, m.get("title", ""), m.get("slug", ""), m.get("difficulty", ""),
                 f"https://leetcode.com/problems/{m.get('slug','')}/" if m.get("slug") else "",
                 m.get("is_benchmark", 0), m.get("is_generation_benchmark", 0),
                 m.get("is_translation_benchmark", 0), cc, int(q in set(bank)),
                 SPLIT.get(q, "")))

        by_model: dict[str, list] = defaultdict(list)
        for k, s in slots.items():
            lr = local_idx.get(k)
            lv = (lr or {}).get("ac_status", "") or s.get("local", "")
            has = corpus_size(s["qid"]) > 0
            # 本地判定的来源：优先取索引里的（那才真正提供了 lv），
            # 否则用槽位自带的。空字符串表示本地没判过。
            l_origin = (lr or {}).get("local_origin") or ""
            # **C-102**：字段由**唯一**的构造函数算，与增量路径共用
            f = slot_fields_full(s.get("leetcode", ""), lv, has, l_origin, lr)
            conn.execute(
                "INSERT INTO slots (run,model,task,source_type,qid,lang,src_lang,"
                "tgt_lang,cand,leetcode,local,klass,has_corpus,origin,lc_origin,"
                "local_origin,stale,identity_status,identity_reason) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"{s['model']}_local", s["model"], s["task"], s["source_type"],
                 s["qid"], s["lang"], s["src_lang"], s["tgt_lang"], s["cand"],
                 s.get("leetcode", ""), f["local"], f["klass"], f["has_corpus"],
                 s.get("origin", "audit_cache"), s.get("origin", "audit_cache"),
                 f["local_origin"], f["stale"], f["identity_status"], f["identity_reason"]))
            by_model[s["model"]].append((s.get("leetcode", ""), lv, s["task"],
                                         s["source_type"]))

        for model, rows in by_model.items():
            task = "trans" if sum(1 for r in rows if r[2] == "trans") > len(rows) / 2 else "gen"
            conn.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?)",
                         (f"{model}_local", model, task, TASK_TO_SOURCE[task],
                          len(rows),
                          sum(1 for r in rows if r[1] == ACCEPTED),
                          sum(1 for r in rows if r[0] == ACCEPTED),
                          sum(1 for r in rows if r[1])))

        conn.executemany(
            "INSERT INTO local_results (run_name,model,task,source_type,qid,lang,"
            "src_lang,tgt_lang,cand,state,ac_status,total_testcases,total_correct,"
            "runtime,memory,identity_status,identity_reason,identity_json) "
            "VALUES (:run_name,:model,:task,:source_type,:qid,:lang,"
            ":src_lang,:tgt_lang,:cand,:state,:ac_status,:total_testcases,"
            ":total_correct,:runtime,:memory,:identity_status,:identity_reason,:identity_json)", local_rows)
        conn.executemany("INSERT INTO corpus_fixes VALUES (?,?,?)", CORPUS_FIXES)
        conn.executemany("INSERT INTO excluded_models VALUES (?,?)",
                         list(EXCLUDED_MODELS.items()))
        conn.commit()

        n_kl = dict(conn.execute("SELECT klass,COUNT(*) FROM slots GROUP BY klass ORDER BY 2 DESC"))
        n_model = conn.execute("SELECT COUNT(DISTINCT model) FROM slots").fetchone()[0]
        print(f"\n写入 {OUT_DB}  ({OUT_DB.stat().st_size/1e6:.2f} MB)")
        print(f"  problems={conn.execute('SELECT COUNT(*) FROM problems').fetchone()[0]}"
              f"  models={n_model}"
              f"  slots={conn.execute('SELECT COUNT(*) FROM slots').fetchone()[0]}"
              f"  local_results={conn.execute('SELECT COUNT(*) FROM local_results').fetchone()[0]}"
              f"  corpus_fixes={conn.execute('SELECT COUNT(*) FROM corpus_fixes').fetchone()[0]}")
        print(f"  分类分布: {n_kl}")
    finally:
        _close_and_compact(conn)


def _close_and_compact(conn) -> None:
    """关连接后压缩 WAL 并切回 DELETE 日志模式。

    之前每次导入都会留下一个不断增长的 -wal（实测涨到 200 MB）。WAL 模式下
    读请求要沿着 WAL 走，服务端页面就会越来越卡、必须经常刷新。这里在导入
    结束时做一次 TRUNCATE checkpoint，把 -wal 清掉，下次读直接命中主文件。
    """
    try:
        conn.close()
    except Exception:  # noqa: BLE001
        return
    try:
        c = sqlite3.connect(str(OUT_DB), timeout=60)
        try:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            c.execute("PRAGMA journal_mode=DELETE")
        finally:
            c.close()
        leftover = OUT_DB.with_name(OUT_DB.name + "-wal")
        if leftover.exists():
            print(f"  WAL 仍未清空: {leftover.stat().st_size/1e6:.1f} MB")
        else:
            print("  WAL 已清空，日志模式 = DELETE")
    except sqlite3.Error as e:  # noqa: BLE001
        print(f"  WAL 清理失败（服务可能正在使用该库）: {e}")


if __name__ == "__main__":
    main()
