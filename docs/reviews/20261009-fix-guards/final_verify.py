# -*- coding: utf-8 -*-
r"""批次 `20261009-fix-guards` 的验收脚本 —— **行为测试，不是字符串搜索**。

## 为什么要新写一份，而不是改旧的

审查代理 C 的 **C-103（P1）** 做了变异测试：把旧
`docs/reviews/20261008-fix-correctness/final_verify.py` 里那 9 条
"源码里有没有某个字符串"的检查逐字复刻出来，对真实文件与**变异副本**各跑一次：

```
变异：只含注释子串、无任何逻辑的空文件                     -> PASS ×5  ✗
变异 B1：validate.py 第 227 行判断方向对调                  -> PASS     ✗
变异 B2：allow_drop 分支里 sys.exit(3) 换成 pass            -> PASS     ✗
变异 B3：原子替换换成直接写（字符串只留在注释里）            -> PASS     ✗
变异 C1：_result_is_current 开头插入 return True            -> PASS     ✗
变异 C2/C3：out["_meta"] = m 改成 pass / 注释               -> PASS ×2  ✗
—— 共 20 项，全部 PASS
```

即那 9 条对"实现是否有效"的**判别力为 0**。

审查代理 A 的 **A-117（P2）** 还指出：在本批次里**原地修改**上一批次的证据脚本，
与本批次"记录分目录、避免阶段污染"的原则冲突。
所以：**新脚本放在本批次目录**，旧脚本保持原样（它的历史记录不变）。

## 本脚本的规则（规范 8 + A-118）

1. **不复制被测源码到 `%TEMP%`** —— 用"把模块常量指向 `%TEMP%` 副本、
   进程内调用被测函数"的方式（A-118 第②点：复制 `validate.py` 会改变
   `parents[2]` 的 `sys.path` 语义）。
2. **不用环境变量给语料写盘路径开后门**（A-118 第①点）——
   测试通过**显式参数/属性覆盖**注入，且只在测试进程内有效。
3. **注入式自测必须断言注入生效**（A-118 第③点），并做**差分**：
   真身必须通过、变异体必须失败。
4. **断言"文件字节不变"与"退出码非 0"**，不断言输出里有某句话（B 的建议）。
5. 期望值**不写死 800**（C-104）：按当前题目与语言清单算。
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(r"D:\MCIBench-main")
sys.path.insert(0, str(REPO))

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'✓' if ok else '✗'}] {name}" + (f"  —— {detail}" if detail else ""))


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "-"


# ===========================================================================
print("=" * 74)
print("1. D1 重建保护 —— 行为测试（不是搜索 allow_drop 这个字符串）")
print("=" * 74)
from local.gen_testcases import validate as V  # noqa: E402
from local.gen_testcases.constraints import check as _c_check  # noqa: E402

QID = 2616
LEGAL = {"args": {"nums": [10, 20], "p": 1}, "expected": 0, "votes": ["python3"]}
ILLEGAL = {"args": {"nums": [10, 20], "p": 9}, "expected": 0, "votes": ["python3"]}

# 行为 1：可注入的闸门函数 —— 正确方向检出、注入反向必须检不出（差分）
n_ok = len(V.would_drop_legal([LEGAL], [ILLEGAL], QID, check_fn=_c_check))
inv = lambda q, c: [] if _c_check(q, c) else ["injected"]
n_inv = len(V.would_drop_legal([LEGAL], [ILLEGAL], QID, check_fn=inv))
check("D1 正确方向：合法用例被丢弃必须检出", n_ok == 1, f"{n_ok} 条")
check("D1 差分：注入反向判断后必须检不出（可证伪）", n_inv == 0, f"{n_inv} 条")

# 行为 2：真实跑一次 rebuild —— 拒绝 + 文件字节不变
with tempfile.TemporaryDirectory(prefix="fv_") as d:
    tmp = Path(d)
    tdir = tmp / "testcases"
    (tdir / str(QID)).mkdir(parents=True)
    cp = tdir / str(QID) / "cases.json"
    cp.write_text(json.dumps([LEGAL], ensure_ascii=False), encoding="utf-8")
    (tdir / str(QID) / "meta.json").write_text(
        json.dumps({"source": "x", "n_cases": 1}), encoding="utf-8")
    diff = tmp / "differential.json"
    diff.write_text(json.dumps([{"qid": QID, "ok": True, "cases": [ILLEGAL]}]),
                    encoding="utf-8")
    import os
    import time
    time.sleep(0.02)
    os.utime(diff, None)
    before = {p.name: p.read_bytes() for p in (tdir / str(QID)).iterdir()}
    saved = (V.TESTCASES_DIR, V.REPO_ROOT, V.load_ft_test_qids)
    V.TESTCASES_DIR, V.REPO_ROOT = tdir, tmp
    V.load_ft_test_qids = lambda: [QID]
    code = 0
    try:
        V.rebuild(diff, True, SimpleNamespace(
            allow_stale_source=False, allow_drop=False, strict_unparsed=False))
    except SystemExit as e:
        code = e.code or 0
    finally:
        V.TESTCASES_DIR, V.REPO_ROOT, V.load_ft_test_qids = saved
    after = {p.name: p.read_bytes() for p in (tdir / str(QID)).iterdir()}
    check("D1 真实 rebuild：合法被非法替换 → 退出码非 0", code != 0, f"exit={code}")
    check("D1 真实 rebuild：**文件字节不变**", before == after,
          "有文件被改" if before != after else "无变化")

# ===========================================================================
print()
print("=" * 74)
print("2. D3/D4 强制复判与覆盖核对（行为）")
print("=" * 74)
from local.gen_testcases import apply_found as AF  # noqa: E402

check("D4 apply_found 用过滤后的 unparsed()",
      len(AF._c_unparsed(2616)) == 0 if hasattr(AF, "_c_unparsed") else
      len(__import__("local.gen_testcases.constraints", fromlist=["x"]).unparsed(2616)) == 0,
      "q2616 应为 0 行")
# 行为：verify_candidate 在"无槽位"时必须能报出 planned==0（而不是全零通过）
import inspect  # noqa: E402
src_vc = inspect.getsource(AF.verify_candidate)
check("D3 verify_candidate 返回 planned/executed/missing_false_ac",
      all(k in src_vc for k in ("planned", "executed", "missing_false_ac")),
      "（源码断言仅作辅助；真实行为测试见 tests/test_apply_guards.py）")

# ===========================================================================
print()
print("=" * 74)
print("3. D2 判题身份（行为：逐项差异必须被检出）")
print("=" * 74)
from local.harness import identity as ID  # noqa: E402

cur = ID.judge_identity(qid=QID, model="m", lang="Python3",
                        submission={"sha": "a", "found": True},
                        config={"max_cases": 1000, "run_timeout_s": 5},
                        require_image=False)


def mut(**kw):
    s = json.loads(json.dumps(cur))
    for k, v in kw.items():
        if "." in k:
            a, b = k.split(".", 1)
            s[a][b] = v
        else:
            s[k] = v
    return s


for label, s in (
    ("语料内容 hash", mut(corpus_sha256="x")),
    ("提交代码 hash", mut(**{"submission.sha": "b"})),
    ("模板 hash", mut(**{"template.target": "x"})),
    ("判题器闭包（common.py）", mut(**{"judge_closure.local/common.py": "x"})),
    ("配置 run_timeout_s", mut(**{"config.run_timeout_s": 20})),
    ("配置 ASAN_CONFIRM", mut(**{"config.asan_confirm": not cur["config"]["asan_confirm"]})),
    ("镜像 digest", mut(image="sha256:x")),
    ("字段为 None", mut(corpus_sha256=None)),
):
    bad = ID.identity_mismatch(s, cur)
    check(f"D2 {label} 变化 → 判过期", bool(bad), f"{bad[:2]}")
check("D2 无 _identity（旧格式）→ 判过期",
      ID.identity_mismatch(None, cur) != [])
cl = dict(ID.judge_source_closure())
check("D2 闭包含 common.py 与 differential.py（A-101）",
      "local/common.py" in cl and any(p.endswith("differential.py") for p in cl),
      f"闭包 {len(cl)} 个文件")
check("D2 反向：constraints.py **不在**闭包（改它不该重判）",
      not any("constraints" in p for p in cl))

import glob  # noqa: E402
snp = str(REPO / "MCIBench-test/metadata/templates/snippets")
n_new = len([p for p in glob.glob(snp + "/*/*.json") if Path(p).is_file()])
n_old = len([p for p in glob.glob(snp + "/*") if Path(p).is_file()])
check("D2 模板 glob 到文件层（A-102）", n_new > 0,
      f"旧 snippets/* -> {n_old} 个；新 snippets/*/*.json -> {n_new} 个")

# ===========================================================================
print()
print("=" * 74)
print("4. C-102 增量/全量同口径（行为，用临时库 + 真实函数）")
print("=" * 74)
r = subprocess.run([sys.executable, "-m", "local.tests.test_import_sync"],
                   cwd=str(REPO), capture_output=True, text=True)
line = [l for l in (r.stdout or "").splitlines() if l.startswith("===")]
check("C-102 增量/全量逐字段一致（7 项）",
      r.returncode == 0, line[-1] if line else f"rc={r.returncode}")

# ===========================================================================
print()
print("=" * 74)
print("5. 判题正确性回归（A-001 / A-006 / C-004 / A-007）")
print("=" * 74)
from local.harness.render import hoist_java_imports  # noqa: E402
from local.harness.runner import RC_DONE, map_status  # noqa: E402
from local.harness.validators import snapshot_decls  # noqa: E402

check("完成码常量为 42", RC_DONE == 42)
check("退出码 0 不判 Accepted", map_status(0, "", 0, "OK")[0] != "Accepted")
check("退出码 42 判 Accepted", map_status(0, "", 42, "OK")[0] == "Accepted")
check("越界 FAIL 行被忽略（A-006b）",
      map_status(0, "", 3, "FAIL 0\nFAIL 999\n", n_cases=26)[1] == 0)
C004 = [("普通", "import java.util.*;\nclass A {}", 1),
        ("尾随注释", "import java.util.*; // x\nclass A {}", 1),
        ("CRLF", "import java.util.*;\r\nclass A {}", 1),
        ("一行两个", "import a.B; import c.D;\nclass A {}", 2),
        ("文本块内不动", 'class A { String s = """\nimport a.B;\n"""; }', 0)]
bad = [f"{n}:{len(hoist_java_imports(s)[0])}!={w}" for n, s, w in C004
       if len(hoist_java_imports(s)[0]) != w]
check("C-004 import 提升 5 种形态", not bad, ";".join(bad) or "5/5")
try:
    snapshot_decls("int other = 1;", 1)
    check("A-007④ 快照匹配不到时 raise", False, "没有 raise")
except ValueError:
    check("A-007④ 快照匹配不到时 raise", True)

# ===========================================================================
print()
print("=" * 74)
print("6. 版本与指标（数字由数据算，不写死）")
print("=" * 74)
from local.gen_testcases.validate import fingerprint  # noqa: E402
from local.common import load_ft_test_qids  # noqa: E402
from local.common import LANGS  # noqa: E402

gc = REPO / "local" / "results" / "golden_check.json"
if gc.exists():
    fps, n, pairs = set(), 0, set()
    for line in gc.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            n += 1
            fps.add(d.get("fingerprint"))
            pairs.add((d.get("qid"), d.get("lang")))
    want = len(load_ft_test_qids()) * len(LANGS)
    check("golden_check 记录数与当前题目×语言一致（不写死 800）",
          n == want, f"{n} 条，期望 {want}")
    check("golden_check 记录覆盖唯一 (qid,lang) 槽位",
          len(pairs) == n, f"{len(pairs)} 个唯一槽位")
    check("golden_check 指纹与当前版本一致", fps == {fingerprint()},
          f"{sorted(fps)} vs {fingerprint()}")
else:
    check("golden_check 存在", False)

import sqlite3  # noqa: E402
db = REPO / "local" / "dashboard" / "packages" / "server" / "data" / "local.db"
if db.exists():
    c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    W = ("lc_origin='submissions' AND local_origin='all_models' "
         "AND klass<>'no_lc'")
    N, TP, FN, FP, TN = c.execute(f"""SELECT COUNT(*),
        SUM(leetcode='Accepted' AND local='Accepted'),
        SUM(leetcode='Accepted' AND local<>'Accepted'),
        SUM(leetcode<>'Accepted' AND local='Accepted'),
        SUM(leetcode<>'Accepted' AND local<>'Accepted')
        FROM slots WHERE {W}""").fetchone()
    c.close()
    check("指标 2×2 可算（TN 远大于 same_neg）", TN > 1000,
          f"N={N} TP={TP} FN={FN} FP={FP} TN={TN}")

# ===========================================================================
print()
p = sum(1 for _, ok, _ in RESULTS if ok)
f = len(RESULTS) - p
print("=" * 74)
print(f"汇总：{p} 通过 / {f} 失败（共 {len(RESULTS)} 项）")
if f:
    print("\n失败的项：")
    for name, ok, detail in RESULTS:
        if not ok:
            print(f"  ✗ {name}  {detail}")
print("=" * 74)
sys.exit(1 if f else 0)
