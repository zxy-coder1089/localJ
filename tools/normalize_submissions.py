# -*- coding: utf-8 -*-
"""提交前代码归一化（最小化版）：只去掉**文件开头**的空白与 BOM。

为什么只做这一件事：
  模型输出常在开头多一个空格（claude-3-5-haiku 有 37 个槽位），
  我们直接拼进驱动，第一行变成缩进语句 -> IndentationError -> 判 RE；
  而 LeetCode 提交时会去掉首尾空白，同一份代码它判 Accepted。

  但如果顺手把行尾空白也清掉，会改动 7,956 个文件（几乎全部），
  牵连所有槽位的提交哈希，代价远超收益。所以只修真正致命的开头空白。

用法：
    python -m local.tools.normalize_submissions          # 预演
    python -m local.tools.normalize_submissions --apply  # 修改（原文件备份 .orig）
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODES = ROOT / "local/results/all_models"


def normalize(text: str) -> str:
    """只剥离开头的 BOM / 空格 / 制表符 / 空行；其余原样保留。"""
    return text.lstrip("\ufeff \t\r\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    changed_total = 0
    per_model: dict[str, int] = {}
    samples = []
    for model_dir in sorted(p for p in CODES.iterdir() if p.is_dir()):
        codes = model_dir / "codes"
        if not codes.is_dir():
            continue
        n = 0
        # 只有 Python 对"开头空白"敏感（C/C++/Java 的前导空格无害），
        # 收窄到 Python3 可以把改动面从 387 降到真正需要的几十个。
        for f in sorted(codes.glob("*_Python3_*.txt")):
            try:
                original = f.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            fixed = normalize(original)
            if fixed == original:
                continue
            n += 1
            if len(samples) < 3:
                samples.append((model_dir.name, f.name, repr(original[:40])))
            if args.apply:
                bak = f.with_suffix(f.suffix + ".orig")
                if not bak.exists():
                    bak.write_text(original, encoding="utf-8")
                f.write_text(fixed, encoding="utf-8")
        if n:
            per_model[model_dir.name] = n
            changed_total += n

    print(f"{'已修改' if args.apply else '待修改'} {changed_total} 个代码文件")
    for m, c in sorted(per_model.items(), key=lambda kv: -kv[1]):
        print(f"  {m:<34} {c}")
    for s in samples:
        print("  样例:", s)


if __name__ == "__main__":
    main()
