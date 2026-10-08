# 批次 1 快照 snapshot 20261009-005728（判题正确性）

对应发现：**C-004**（P1，自带 import 的 Java 提交必判 CE）、**A-001**（P1，完成信号可伪造）、
**A-006**（P2，FAIL 行解析）、**A-010**（P2，死代码与误导注释）、**A-007①②④**（P2，快照静默失效）。

## 快照身份

| 项 | 值 |
|---|---|
| 仓库 | `D:\MCIBench-main\local` |
| HEAD | `b37558d`（未提交） |
| 快照时间 | 2026-10-09 00:57:28 |
| 工作区 | 脏（8 改 + 2 未跟踪） |
| 镜像 | `local-judge:1` = `806c29c20527` |

| 哈希（SHA-256 前 16） | 文件 |
|---|---|
| `357f042dae10692d` | `harness/render.py` |
| `bdea571cf9b25c53` | `harness/runner.py` |
| `b6b09a1e23e67f93` | `harness/validators.py` |

（上一批次遗留未提交：`gen_testcases/{constraints,auto_fuzz,apply_found}.py`、`testcases/2140/cases.json`）

## 本批次变更

1. **C-004**：新增 `hoist_java_imports()`，把用户自带的 `import ...;` 提到 prelude 之前；
   **普通驱动与设计题驱动都接**。同时给**设计题路径补上 C# 的 `using` 提升**
   （`clean_cs_user_code` 此前只在普通驱动调用）。
2. **A-001**：28 处完成点从"打印 OK 后正常退出"改为**约定退出码 42**；
   `runner.py` 的 `map_status` 改为 `RC_DONE=42` 才判 Accepted；退出码 0 落回 Runtime Error。
   删掉了那句错误的"取最后一行可防伪造"注释，并写明残余风险（同进程蓄意伪造）。
3. **A-006**：`failed_case` 由取**第一条** FAIL 行改为取**最后一条**（驱动的 FAIL 必然是最后一行）。
4. **A-007①②④**：`snapshot_decls` 变量名改用词边界正则；只替换声明名（不动值里的字面量）；
   匹配不到时 **raise** 而不是静默退回未快照的原对象。
5. **A-010**：删除两处未使用的 `val_call`、无调用者的 `snapshots_needed`、
   `snapshot_decls` 的 `keep` 参数；移除误导性的 `import copy` 及其注释。

## 已执行的验证（全部在**本快照**上）

| 验证 | 计划 | 执行 | 通过 | 失败 | 跳过 |
|---|---|---|---|---|---|
| 全量参考解矩阵（100 题 × 8 语言） | 800 | 800 | **800** | 0 | 0 |
| `tests/test_no_early_accept.py` | 3 | 3 | 3 | 0 | 0 |
| `tests/test_validators.py` | 30 | 30 | 30 | 0 | 0 |
| `tests/test_chunked_judging.py` | 6 | 6 | 6 | 0 | 0 |
| `tests/test_attribution.py` | 4 | 4 | 4 | 0 | 0 |
| `tests/test_constraints.py` | 4 | 4 | 4 | 0 | 0 |
| `tests/test_corpus_versioning.py` | 4 | 4 | 4 | 0 | 0 |

**C-004 的专项验证**（主代理亲自执行）：

| 输入 | 修复前 | 修复后 |
|---|---|---|
| q1366 参考解（无自带 import） | Accepted | Accepted |
| 同一份 + 首行 `import java.util.*;` | **Compile Error** | **Accepted** |
| 同一份 + `import static java.util.Arrays.sort;` | — | Accepted |

**A-001 的专项验证**：

| 输入 | 修复前 | 修复后 |
|---|---|---|
| `print("OK") + sys.exit(0)`（python3） | **Accepted 26/26** | Runtime Error |
| `console.log("OK") + process.exit(0)`（js） | — | Runtime Error |
| `fmt.Println("OK")`（golang） | — | Wrong Answer |
| 纯 `sys.exit(0)` | Runtime Error | Runtime Error |
| 8 语言参考解 | 全 AC | **全 AC** |

**C-004 的实际收益**（重判 11 题）：

```
重判前: agrees 6855 / false_ac 104 / false_wa 59 / same_neg 130
重判后: agrees 6871 / false_ac 104 / false_wa 47 / same_neg 126

精确一致率（分母 = 剥掉 20 个 no_lc 后的 7148）: 95.905% -> 96.129%
精确一致率（分母 = 7168，含 no_lc，**即仪表盘总览在用的口径**）: 95.636% -> 95.845%
```

> **N3（复核代理 C 指出，已修）**：本文件原先写"重判前 95.59%"，**不可复现** ——
> 6855/7168 = 95.636%，6855/7148 = 95.905%，都不是 95.59%。根因是我把两个分母
> 混着用了（这正是 C-002 未修导致的）。**上面两个分母都列出**，不再只给一个数。
>
> **N2（C 指出，P1，已确认是我的流程错误）**：`false_wa −12` 可归因 C-004，
> 但 `agrees` 是 **+16**（不是 +12）、`same_neg` 是 **−4** —— 那 4 行
> `same_neg→agrees` **无法定位**，因为批次前的活状态有一部分只存在于
> `local.db-wal`，被 00:57 的全量重建覆盖了，且我没有做逐槽位导出。
> **「只改了这 12 个槽位」这句无法认证。**
> 补救：新增 `local/dashboard/scripts/export_slots.py`（重判前必做的留痕工具），
> 已导出 `after-batch1`。后续任何重判**先导出再动数据**。
> 副产物（C 发现）：**git 跟踪的 `local.db` blob ≠ 活库**（blob agrees 6852/false_wa 62，
> 活库 6855/59），因为指标依赖 WAL —— 任何"从 git blob 复算指标"都会得到错数。

**C-004 的复核结论**（审查代理 C 独立执行，snapshot 同上）：

| 项 | 结论 |
|---|---|
| 核心反例 | **已关闭**（它自己跑了 3 次判题：无 import AC 11/11、`import java.util.*;` AC 11/11、尾随注释形态 CE） |
| 编码通路覆盖 | **已覆盖**（静态确证：`hoist_java_imports` 在 `use_enc` 计算之前调用，编码分支只改 `class Judge` 内部数据来源） |
| 12 个槽位归属 | **完全吻合**（逐槽位 diff 出 `Compile Error/false_wa → Accepted/agrees` 恰好 12 行，模型/题号/语言逐一相同） |
| N1（尾随注释） | **仍存在 → 已修**（见下） |
| N2（变更不可认证） | **仍存在 → 流程补救**（见上） |
| N3（数字分母） | **仍存在 → 已修**（见上） |

## 仍需复核的点（交给审查者）

- **A 复核**：A-001 的退出码方案是否在**所有语言**下都不误伤（本轮已补做 8/8 实测）；
  A-006 取最后一行是否足够；A-007①②④ 的修改有没有引入新的静默路径；
  A-010 清理后有没有残留引用。
- **C 复核**：C-004 的修复是否覆盖所有路径（普通 / 设计题 / 编码通路）；
  那 12 个槽位的翻正是否就是本修复造成的（有无其它同源效应）。
- **未验证**：`hoist_java_imports` 对**编码通路**（`use_enc`）与 C# 设计题的实机效果；
  A-007③（C 的 `char*` 别名）**未修**，当前不可达但已登记。

## 复核后的追加修复（第二轮）

### 审查代理 C 的复核（C-004）

| 项 | 结论 |
|---|---|
| 核心反例 | **已复核关闭**（C 独立跑了 3 次判题：无 import AC 11/11、`import java.util.*;` AC 11/11） |
| 编码通路覆盖 | **已覆盖**（静态确证：`hoist_java_imports` 在 `use_enc` 计算之前调用） |
| 12 个槽位归属 | **完全吻合**（逐槽位 diff 恰好 12 行，模型/题号/语言逐一相同） |
| **N1 / P2** | 正则漏**尾随注释** → **已修**（12 形态用例 12/12） |
| **N2 / P1** | 变更不可认证（无逐槽位导出、WAL 被覆盖）→ **已做流程补救**（新增 `export_slots.py`，已导出 `after-batch1`） |
| **N3 / P2** | 数字分母混用 → **已修**（两个分母都列出） |

### 审查代理 A 的复核（A-001 / A-006 / A-007 / A-010）

**流程问题（A 发现，我的失误）**：A 复核期间我在 **01:03:31** 改了 `render.py`
（加 A-002/A-003 的显式失败）。A 按哈希把证据分离（判题证据属于 `357f042dae10692d`），
并在新哈希上重做了廉价不变量检查 —— 处理得当，但**我不该在只读审查期间动受审文件**。

| 项 | 结论 |
|---|---|
| A-001 完成信号 | **已复核关闭**（A 用与 judge 完全相同的包装在容器内实测 **8/8 EXIT=42**；控制组 `return 0` → 0） |
| A-006 取 FAIL 行 | 原缺陷已关闭，但 **A 报出新反例 A-006b**（见下） |
| A-007① 子串 | **已复核关闭**（12 参数合成例：12 行、无重复声明） |
| A-007② 值被改写 | **已复核关闭**（`char* _s0 = f("_a0");` 值保真） |
| A-007④ 静默退回 | 行为已关闭；**诊断残留 → 已修**（改抛 `UnsupportedProblemError`，`state=UNSUPPORTED` 会入库） |
| A-010 死代码 | 代码已关闭；**2 处残留 → 已修**（删 `_OK` 死字典；改 `tests/test_no_early_accept.py` 与 `docs/交接文档.md:350+` 里过时的"退出码 0 且最后一行 OK"规则描述与错误论断） |

**A-006b / P2（A 实测复现，主代理端到端确认）**：

```
提交用 atexit.register(lambda: print("FAIL 999"))，
driver 打印 FAIL 0 并 exit(3) 之后 atexit 再打印 FAIL 999
-> 取最后一条 FAIL 得到 total_correct=999 > total_testcases=26
```

**这是我修 A-006 时引入的**：取第一条时该反例给 0（正确值），取最后一条给 999。
两个方向都可被蓄意利用，所以根治不是"选第一条还是最后一条"，而是**范围校验**：

| 做法 | atexit 越界 | 提交先打印 | 正常 |
|---|---|---|---|
| 取第一条（原） | 0 ✓ | 错 ✗ | ✓ |
| 取最后一条（A-006 的修法） | **999 ✗** | 0 ✓ | ✓ |
| **只接受 [0, n_cases] 内、取最后一条（现行）** | **0 ✓** | **0 ✓** | **17 ✓** |

`map_status(..., n_cases=limit)` 过滤越界行；`judge.py` 两条路径再 `_clamp_failed` 兜底。
**第一版我漏了 Docker 路径**（那是实际使用的路径），端到端复现仍是 26，已修。

### A 提出的观察（非缺陷，记录备查）

- `/usr/bin/time` 现在对**每次成功运行**都会往 stderr 写
  `Command exited with non-zero status 42`。它只进 `_meta.error`（不入库），
  `_TIME_RE`/`_MEM_RE`、infra 签名、ASan 签名均不受影响 —— 但排查日志时**不要读成异常**。
