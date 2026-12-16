# -*- coding: utf-8 -*-
"""从仓颉模板机械转换成 ArkTS 模板，并用官方前端做编译校验。

背景：ArkTS 不是 LeetCode 语言，题库里只有 500 题子集有模板（基准集内 257 题）。
仓颉模板覆盖 1,478/1,489，两者接口一一对应，可以确定性地转换，不需要模型。

用法:
    python -m local.tools.gen_arkts_templates --dry-run
    python -m local.tools.gen_arkts_templates --workers 4 --limit 100
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SNIP = ROOT / "MCIBench-test" / "metadata" / "templates" / "snippets"
DB = ROOT / "MCIBench-test" / "dashboard" / "packages" / "server" / "data" / "mcibench.db"

SCALARS = {
    "Int64": "number", "Float64": "number", "String": "string",
    "Bool": "boolean", "Rune": "string", "Unit": "void",
}


def to_ts_type(t: str) -> str:
    t = t.strip()
    if t in SCALARS:
        return SCALARS[t]
    m = re.fullmatch(r"(?:Array|ArrayList)<(.+)>", t)
    if m:
        inner = to_ts_type(m.group(1))
        return inner + "[]"
    return "number"


def convert(cangjie: str) -> str:
    lines = []
    for line in cangjie.splitlines():
        s = line.strip()
        if s.startswith("func "):
            # func name(a: T, b: U): R {
            m = re.match(r"func\s+(\w+)\s*\((.*?)\)\s*:\s*(.+?)\s*\{", s)
            if m:
                name, params, ret = m.groups()
                ps = []
                for part in params.split(","):
                    if ":" not in part:
                        continue
                    pn, pt = part.split(":", 1)
                    ps.append(f"{pn.strip()}: {to_ts_type(pt)}")
                indent = line[: len(line) - len(line.lstrip())]
                lines.append(f"{indent}{name}({', '.join(ps)}): {to_ts_type(ret)} {{")
                continue
        if s.startswith("init("):
            m = re.match(r"init\s*\((.*?)\)\s*\{", s)
            if m:
                ps = []
                for part in m.group(1).split(","):
                    if ":" not in part:
                        continue
                    pn, pt = part.split(":", 1)
                    ps.append(f"{pn.strip()}: {to_ts_type(pt)}")
                indent = line[: len(line) - len(line.lstrip())]
                lines.append(f"{indent}constructor({', '.join(ps)}) {{")
                continue
        # 注释块：let obj: X = X(...) -> var obj = new X(...)
        line = re.sub(r"let (\w+): (\w+) = (\w+)\(", r"var \1 = new \2(", line)
        line = re.sub(r"let (\w+) = ", r"var \1 = ", line)
        lines.append(line)
    return "\n".join(lines)


def stub(code: str) -> str:
    """把空方法体替换成 throw，保证编译能过类型检查。"""
    return re.sub(r"\{\s*\}", "{ throw new Error('stub'); }", code)


def check_compile(code: str, timeout: int = 120) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="arkts_") as td:
        p = Path(td) / "driver.ts"
        p.write_text(code, encoding="utf-8")
        cmd = ["docker", "run", "--rm", "--network", "none", "--memory", "1500m",
               "-v", f"{td}:/w", "-w", "/w", "local-judge:2",
               "node", "/opt/arkts/node_modules/ohos-typescript/bin/tsc",
               "--target", "ES2020", "--module", "commonjs", "--noEmit",
               "--skipLibCheck", "--noEmitOnError", "driver.ts"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        out = (r.stdout or "") + (r.stderr or "")
        return r.returncode == 0, out.strip()[:400]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="覆盖内容仍是仓颉代码的坏模板")
    args = ap.parse_args()

    import sqlite3
    con = sqlite3.connect("file:" + str(DB) + "?mode=ro", uri=True)
    bench = [r[0] for r in con.execute("select qid from problems where is_generation_benchmark=1 order by qid")]
    con.close()

    todo = []
    for q in bench:
        d = SNIP / str(q)
        if not (d / "Cangjie.json").exists():
            continue
        tgt = d / "ArkTS.json"
        if not tgt.exists():
            todo.append(q)
        elif args.force:
            try:
                body = json.loads(tgt.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                todo.append(q)
                continue
            if "func " in body and "number" not in body:
                todo.append(q)
    print(f"可转换的题: {len(todo)}（缺 ArkTS 模板且有仓颉模板）", flush=True)
    if args.limit:
        todo = todo[: args.limit]
    if args.dry_run:
        return

    ok = fail = 0
    fails = []
    def work(q: int):
        d = SNIP / str(q)
        src = json.loads((d / "Cangjie.json").read_text(encoding="utf-8"))
        code = convert(src)
        good, msg = check_compile(stub(code))
        if good:
            (d / "ArkTS.json").write_text(json.dumps(code, ensure_ascii=False), encoding="utf-8")
            return q, True, ""
        return q, False, msg

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(work, q) for q in todo]
        for i, fut in enumerate(as_completed(futs), 1):
            try:
                q, good, msg = fut.result()
            except Exception as exc:  # noqa: BLE001
                q, good, msg = 0, False, f"{type(exc).__name__}: {exc}"
            ok += good
            fail += (not good)
            if not good:
                fails.append((q, msg))
            if i % 20 == 0 or i == len(todo):
                print(f"[{i}/{len(todo)}] ok={ok} fail={fail}", flush=True)
    print(f"完成: 写入 {ok}，编译失败 {fail}")
    for q, msg in fails[:10]:
        print("  fail", q, msg[:120])


if __name__ == "__main__":
    main()
