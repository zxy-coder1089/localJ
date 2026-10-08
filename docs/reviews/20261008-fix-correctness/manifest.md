# 审查批次 snapshot 20261008-231439

## 一、用户目标、修改边界、验收条件（≤10 行）

```
目标：按用户评审的优先级修复影响判题正确性与评估结论的缺陷，且不以"调高一致率"为手段。
可核验现象：q2140 语料被误删到 6 条（题面 brainpower 上界应为 10^5，我写成 4）；
           q922 篡改输入的提交被判 Accepted（checker 用了被改过的输入）。
本次允许修改：gen_testcases/{constraints,auto_fuzz,apply_found,scan_corpus}.py、
             harness/{render,validators}.py、testcases/2140/cases.json。
达到以下行为才算完成：约束与题面原文一致且误删用例已恢复；checker 只用调用前的输入快照；
                   新增/修改的检查器进入真实生产链路；参考解矩阵在当前快照上全过。
必须保持：输入合法、答案规则正确、状态分类有依据、结果版本可追踪、删除用例可逐条解释。
本次不覆盖：指标公式(#3)、版本绑定(#4)、入库门禁(#5)、holdout 措辞(#6)、
           分块超时(#7)、排除模型证据(#8) —— 已登记，不在本批次验收范围。
已知限制：Docker 单容器 1536 MB；并发审查时不跑全量回归（避免内存争抢造成假 CE）。
```

## 二、快照身份

| 项 | 值 |
|---|---|
| 仓库 | `D:\MCIBench-main\local`（独立 Git 仓库） |
| HEAD | `b37558d`（2026-10-08 22:19:29 +0800） |
| 分支 / 远端 | `main` / `b37558d0e439021e599424eebadcc8ec7b38268e` |
| 快照时间 | 2026-10-08 23:14:39 |
| 工作区状态 | **脏**（6 改 + 1 未跟踪） |
| Docker 镜像 | `local-judge:1` id `806c29c20527` |

### 已修改文件的内容哈希（SHA-256 前 16）

| 哈希 | 文件 |
|---|---|
| `7c0f76f8cff166e6` | `gen_testcases/constraints.py` |
| `c150fbc3d840d03a` | `gen_testcases/auto_fuzz.py` |
| `620938589bcca3c8` | `gen_testcases/apply_found.py` |
| `caf2bdffb9985151` | `harness/render.py` |
| `45dc199d9d75c7ad` | `harness/validators.py` |
| `36d1ed32eeef28ca` | `testcases/2140/cases.json` |

### 相关但本批次未改的文件（供审查者追踪调用链）

| 哈希 | 文件 |
|---|---|
| `6ef84d441fbc9443` | `judge.py` |
| `d0cf3b31538d005f` | `harness/runner.py` |
| `4d3dfca98d776a14` | `gen_testcases/scan_corpus.py` |
| `bc2fab4724a9f023` | `gen_testcases/validate.py` |
| `4d3b4eab9fdb63fd` | `gen_testcases/make_split.py` |

### 未跟踪文件（**非本次任务产物，未改动**）

`docs/DeepSeekHarness多子代理开发审查规范.md` —— 用户提供的流程规范。

## 三、本批次变更内容（供审查者定位）

1. **约束修正**：`constraints.py` 的 `VERIFIED[2140]._rows.questions[1].max` 由 `4` 改为 `100000`
   （题面原文 `1 <= pointsi, brainpoweri <= 105`，我此前写成 4 且无依据）；
   `testcases/2140/cases.json` 由 6 条恢复为 17 条。
2. **统一检查入口**：`auto_fuzz.violates_constraints` 改为委托 `constraints.check`；
   `constraints.check` 新增排序/排列检查。
3. **输入快照**：`validators.snapshot_decls` 由输入声明生成 `_s{j}` 快照；
   `render.py` 的 python3/共用分支/Java/C 分支改为「调用提交前先取快照，checker 只用快照」。

## 四、审查者职责（规范第 3 节）

| 角色 | 范围 |
|---|---|
| A 判题语义与跨语言运行 | `judge.py`、`harness/`：checker 原始输入、多解条件、类型、跨语言、完成判定、分块、预算 |
| B 语料约束与入库 | `gen_testcases/`、`testcases/`：约束来源、生成收缩、真实入库链、防退化、发布失败行为 |
| C 评估口径与证据 | `audit/`、`dashboard/`、结果缓存与交接：指标分母、来源、版本、增量更新、结论措辞 |

## 五、已知未验证项（主代理声明，审查者不必重复）

- 输入快照改动的**全量参考解矩阵未跑完**（上次跑到 cpp/csharp/golang 失败后修正，尚未复跑）
- 多语言篡改输入的**负向反例只在 Python 上执行过**
- 指标公式（#3）已知有误，本批次不修

## 六、验证日志索引

（审查过程中追加）
