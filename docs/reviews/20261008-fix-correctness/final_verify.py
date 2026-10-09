# -*- coding: utf-8 -*-
r"""最终验证脚本 —— 一次跑完，把交接里每条结论都复现一遍。

**设计原则**：能用纯 Python / SQL 验证的就不跑 Docker；需要 Docker 的单独标注。
每条检查都打印"期望 vs 实际"，最后给出汇总。

用法：
    python -m local.docs.reviews.20261008-fix-correctness.final_verify
    # 或直接
    python local/docs/reviews/20261008-fix-correctness/final_verify.py
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'✓' if ok else '✗'}] {name}" + (f"  —— {detail}" if detail else ""))


print("=" * 72)
print("1. 语料完整性")
print("=" * 72)
from local.common import TESTCASES_DIR, load_ft_test_qids  # noqa: E402
from local.gen_testcases import constraints as K  # noqa: E402

qids = load_ft_test_qids()
tot = bad = 0
for q in qids:
    p = TESTCASES_DIR / str(q) / "cases.json"
    if not p.exists():
        continue
    for c in json.loads(p.read_text(encoding="utf-8")):
        tot += 1
        if K.check(q, c):
            bad += 1
check("语料非法条目为 0", bad == 0, f"{tot} 条，非法 {bad} 条")

dups = 0
for q in qids:
    p = TESTCASES_DIR / str(q) / "cases.json"
    if not p.exists():
        continue
    cs = json.loads(p.read_text(encoding="utf-8"))

    def sig(c):
        a = c.get("args")
        return repr(sorted(a.items())) if isinstance(a, dict) else repr(a)
    dups += len(cs) - len({sig(c) for c in cs})
check("重复 args 为 0", dups == 0, f"重复 {dups} 条")

meta_bad = 0
for q in qids:
    d = TESTCASES_DIR / str(q)
    cp, mp = d / "cases.json", d / "meta.json"
    if not cp.exists() or not mp.exists():
        continue
    n = len(json.loads(cp.read_text(encoding="utf-8")))
    m = json.loads(mp.read_text(encoding="utf-8"))
    if isinstance(m, dict) and m.get("n_cases") != n:
        meta_bad += 1
check("meta.json 的 n_cases 与实际一致", meta_bad == 0, f"不符 {meta_bad} 题")

print()
print("=" * 72)
print("2. 判题正确性（A-001 / A-006 / C-004 / A-007）")
print("=" * 72)
from local.harness.render import hoist_java_imports  # noqa: E402
from local.harness.runner import RC_DONE, map_status  # noqa: E402

check("完成码常量存在且为 42", RC_DONE == 42, f"RC_DONE={RC_DONE}")
check("退出码 0 不再判 Accepted",
      map_status(0, "", 0, "OK")[0] != "Accepted",
      f"map_status(rc=0, 'OK') -> {map_status(0, '', 0, 'OK')[0]}")
check("退出码 42 判 Accepted",
      map_status(0, "", 42, "OK")[0] == "Accepted")
# A-006b：越界 FAIL 行必须被忽略
st, f = map_status(0, "", 3, "FAIL 0\nFAIL 999\n", n_cases=26)
check("越界 FAIL 行被忽略（A-006b）", f == 0, f"failed_case={f}（期望 0）")
st, f = map_status(0, "", 3, "FAIL 5\nFAIL 0\n", n_cases=26)
check("范围内取最后一条（A-006）", f == 0, f"failed_case={f}（期望 0）")

# C-004：import 提升的各种形态
C004 = [
    ("普通", "import java.util.*;\nclass A {}", 1),
    ("尾随注释", "import java.util.*; // needed\nclass A {}", 1),
    ("CRLF", "import java.util.*;\r\nclass A {}", 1),
    ("一行两个", "import a.B; import c.D;\nclass A {}", 2),
    ("多余分号", "import a.B;;\nclass A {}", 1),
    ("方法体语句不动", "class A { void f(){ import_thing(); } }", 0),
    ("文本块内不动", 'class A { String s = """\nimport a.B;\n"""; }', 0),
]
c004_bad = []
for name, src, want in C004:
    got = len(hoist_java_imports(src)[0])
    if got != want:
        c004_bad.append(f"{name}:{got}!={want}")
check("import 提升覆盖 7 种形态", not c004_bad, ";".join(c004_bad) or "7/7")

# A-007：快照的三个静默失效条件
from local.harness.validators import snapshot_decls  # noqa: E402
try:
    snapshot_decls("int other = 1;", 1)
    check("快照匹配不到时 raise（A-007④）", False, "没有 raise")
except ValueError:
    check("快照匹配不到时 raise（A-007④）", True)
import re as _re  # noqa: E402
src12 = "\n".join(f"int _a{i} = {i};" for i in range(12))
snap, names = snapshot_decls(src12, 12)
check("12 个参数无重复声明（A-007①）",
      len(_re.findall(r"_s\d+\b", snap)) == 12 and len(names) == 12,
      f"声明 {len(_re.findall(r'_s[0-9]+', snap))} 个")
snap2, _ = snapshot_decls('char* _a0 = f("_a0");', 1)
check("值里的字面量不被改写（A-007②）", '"_a0"' in snap2, snap2.strip())

print()
print("=" * 72)
print("3. 约束检查器（B-002 / B-006 / B-007 / B-008 / B-010 / B2-005）")
print("=" * 72)
check("q1717 大写被拒（字符集生效）", bool(K.check(1717, {"args": {"s": "AAA", "x": 1, "y": 1}})))
check("q2575 digits 字符集恢复（B3-001）",
      bool(K.check(2575, {"args": {"word": "12a", "m": 1}})) and not K.unparsed(2575),
      f"charset={K.parse(2575).get('_charset')!r}")
check("q1472 设计题被检查（B2-004）",
      bool(K.check(1472, {"ops": ["BrowserHistory", "visit"],
                          "args": [["home"], ["p1"]],
                          "expected": [None, None]})),
      f"charset={K.parse(1472).get('_charset')!r}"
      f"（用合成用例：语料里那条 URL 含数字的已在收尾时移出）")
check("q2616 不再被误拦（B2-005）",
      len(K.unparsed(2616)) == 0 and bool(K.check(2616, {"args": {"nums": [0], "p": -1}})))
check("q1298 行内唯一性（B-002）",
      bool(K.check(1298, {"args": {"status": [1, 1], "candies": [1, 1],
                                    "keys": [[1], [0]], "containedBoxes": [[1, 1], [0]],
                                    "initialBoxes": [0]}})))
check("q624 按行有序（B-010）", bool(K.check(624, {"args": {"arrays": [[3, 1]], "m": 1}})))
check("q624 整数值当长度、非位数（B-007）",
      not K.check(624, {"args": {"arrays": [[1, 3]], "m": 1}}))
check("q2197 数值上界行进未知（B3-002）", len(K.unparsed(2197)) > 0)

print()
print("=" * 72)
print("4. 发布闸门（B-001 / B2-001 / B4-001 / B4-002）")
print("=" * 72)
src_dir = REPO / "local" / "gen_testcases"
gate_tools = {
    "apply_found": "allow-unparsed",
    "scan_corpus": "allow-unparsed",
    "scale_expand": "allow-unparsed",
    "guarantees": "allow-unparsed",
    "clean_oob": "allow-unparsed",
}
for f, flag in gate_tools.items():
    t = (src_dir / f"{f}.py").read_text(encoding="utf-8")
    # 各工具的调用形态不同：`unparsed(q)` / `_unp(q)` / `_c_parse(q).get("_unparsed")`
    # —— 所以三个都认。关键是"闸门真的在"+"有逃生阀"，而不是某个具体拼写。
    has_gate = ("unparsed(" in t or "_unp(" in t or '"_unparsed"' in t)
    check(f"{f} 有未知闸门 + 逃生阀",
          flag in t and "allow_unparsed" in t and has_gate,
          f"flag={'allow-unparsed' in t} gate={has_gate}")
vt = (src_dir / "validate.py").read_text(encoding="utf-8")
check("validate rebuild 有源新鲜度闸门（B4-001）",
      "allow_stale_source" in vt and "allow_drop" in vt)
check("validate 产出原子替换（B4-005）", "partial.replace(out)" in vt)

print()
print("=" * 72)
print("5. 版本证据（C-003 / C-008 / C-009）")
print("=" * 72)
from local.gen_testcases.validate import fingerprint  # noqa: E402
gc = REPO / "local" / "results" / "golden_check.json"
if gc.exists():
    fps = set()
    n = 0
    for line in gc.read_text(encoding="utf-8").splitlines():
        if line.strip():
            fps.add(json.loads(line).get("fingerprint"))
            n += 1
    check("golden_check 指纹与当前版本一致", fps == {fingerprint()},
          f"{n} 条，指纹 {fps}")
    check("golden_check 覆盖 800 条", n == 800, f"{n} 条")
else:
    check("golden_check 存在", False)

jm = src_dir / "judge_all_models.py"
if not jm.exists():
    jm = REPO / "local" / "dashboard" / "scripts" / "judge_all_models.py"
jt = jm.read_text(encoding="utf-8")
check("续跑不再只看文件存在（C-009）", "_result_is_current" in jt)
check("_meta 不再被丢弃（C-008）", 'out["_meta"]' in jt)

print()
print("=" * 72)
print("6. 指标口径（C-001 / C-002）")
print("=" * 72)
db = REPO / "local" / "dashboard" / "packages" / "server" / "data" / "local.db"
if db.exists():
    c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    W = ("lc_origin='submissions' and local_origin='all_models' "
         "and klass<>'no_lc'")
    row = c.execute(f"""select count(*),
        sum(leetcode='Accepted' and local='Accepted'),
        sum(leetcode='Accepted' and local<>'Accepted'),
        sum(leetcode<>'Accepted' and local='Accepted'),
        sum(leetcode<>'Accepted' and local<>'Accepted')
        from slots where {W}""").fetchone()
    N, TP, FN, FP, TN = row
    miss = FP / (FP + TN) * 100 if (FP + TN) else 0
    rej = FN / (TP + FN) * 100 if (TP + FN) else 0
    print(f"      N={N} TP={TP} FN={FN} FP={FP} TN={TN}")
    print(f"      漏检率={miss:.3f}%  误拒率={rej:.3f}%")
    # TN 必须远大于 same_neg（旧实现把 same_neg 当 TN）
    sn = c.execute(f"select count(*) from slots where {W} and klass='same_neg'").fetchone()[0]
    check("TN 不等于 same_neg（C-001）", TN > sn * 10, f"TN={TN} same_neg={sn}")
    check("漏检率在个位数百分比（C-001 修复后）", miss < 10, f"{miss:.3f}%")
    c.close()
else:
    check("local.db 存在", False)

print()
print("=" * 72)
passed = sum(1 for _, ok, _ in RESULTS if ok)
failed = len(RESULTS) - passed
print(f"汇总：{passed} 通过 / {failed} 失败（共 {len(RESULTS)} 项）")
if failed:
    print("\n失败的项：")
    for name, ok, detail in RESULTS:
        if not ok:
            print(f"  ✗ {name}  {detail}")
print("=" * 72)
sys.exit(1 if failed else 0)
