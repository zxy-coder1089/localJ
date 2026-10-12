> 历史记录：本文保留当时的状态和结论，当前状态统一见 [当前状态](D:/MCIBench-main/local/docs/当前状态.md)。修复实施仍在进行，不能用本文的历史通过数验收新版本。

# 交接 —— 批次 `20261009-fix-guards`

> **本文件只描述"最终版本的状态"。** 过程叙述（批次、每次修了什么、我的失误）
> 全部移到 `archive/`，本文件里**不出现任何手写数字**。
>
> - 状态表由 `python -m local.tools.gen_status_table --write` **生成**
> - 一致性由 `python -m local.tools.gen_status_table --check` 断言（过期即失败）
> - 手写数字由 `python -m local.tools.gen_status_table --lint` 拦截
>
<!-- lint-allow -->
> **为什么这么做**：上一版交接文档里手写的数字**漂移了**（语料写成 2665、实际 2622；
> 二元一致率写 97.90%、实际 97.89%；TLE 写 41、实际 40；WA 写 47、实际 48），
> 而且同时存在 7 组互相矛盾的陈述（审查代理 C 的 C-106 逐条给了行号）。
> 手写数字**必然**漂移 —— 因为数据在变，文档不会自动跟。
<!-- lint-end -->

## §A 当前状态（自动生成，勿手改）

<!-- BEGIN GENERATED -->
### 快照区（仅供参考，**不**参与 --check —— HEAD 每提交一次就变）

| 项 | 值 | 来源 |
|---|---|---|
| 仓库 HEAD | `1133d65` | git |
| 工作区 | 干净 | git |
| 镜像 | `` | docker |

### 数据区（**必须**与当前数据一致，否则 --check 失败）

<!-- BEGIN DATA -->
| 项 | 值 | 来源 |
|---|---|---|
| 语料 | **2622 条** / 100 题 | 遍历 `testcases/*/cases.json` |
| 判题器指纹 | `不可用（指纹的作用是证明「这次判定和上次是同一件事」；少了镜像这一点就不成立。）` | `validate.fingerprint()` |
| `golden_check.json` | 800 条，`status_full=Accepted` **800** | 逐行解析 |
| 记录里的指纹 | ['5fbb3683a17e2e58'] | 同上 |
| 结果文件数 | 8779 | `results/all_models/**/*.json` |
| 其中带 `_identity` | 0 | 同上 |
| `_judge_version` 分布 | {'ceae30d9ca6b82dc': 8768} | 同上 |
| 槽位快照 | 13 份 | `results/slot_snapshots/` |
| 语料变更清单 | 5 份 | `results/corpus_changes/` |
| 可比槽位 N | **7148** | `lc_origin='submissions' AND local_origin='all_models' AND klass<>'no_lc'` |
| 2×2 | TP=4192 FN=47 FP=104 TN=2805 | SQL |
| 精确一致率 | **96.19%** = 6876/7148 | SQL |
| 二元一致率 | **97.89%** = (4192+2805)/7148 | SQL |
| 漏检率 | **3.575%** = 104/(104+2805) | SQL |
| 误拒率 | **1.109%** = 47/(4192+47) | SQL |
| klass 分布 | {'agrees': 6876, 'false_ac': 104, 'false_wa': 47, 'same_neg': 121} | SQL |
| `no_lc` | 20 | SQL |
| `false_ac` 按 LC 判定 | {'Compile Error': 4, 'Runtime Error': 12, 'Time Limit Exceeded': 40, 'Wrong Answer': 48} | SQL |
| `false_wa` 按本地判定 | {'Runtime Error': 41, 'Time Limit Exceeded': 1, 'Wrong Answer': 5} | SQL |
<!-- END DATA -->
<!-- END GENERATED -->

## §B 本批次实际执行过的验证

> 规范要求"只报告实际执行过的验证"。**未执行的**在 §C 逐条列出。

| 验证 | 命令 | 结果 | 时间 |
|---|---|---|---|
| 单元/行为测试（6 个套件） | `python -m local.tests.<name>` | **58 通过 / 0 失败** | 2026-10-09 12:0x |
| 行为测试版验收脚本 | `python local/docs/reviews/20261009-fix-guards/final_verify.py` | **28 通过 / 1 失败**（唯一失败项是 `golden_check` 指纹，当时 docker 抖动，见 §C） | 2026-10-09 12:2x |
| 全量参考解矩阵 | `python -m local.gen_testcases.validate` | **800/800 accepted**（跑了 2 次；第 2 次绑定的指纹是稳定值 `5fbb3683a17e2e58`） | 2026-10-09 13:1x |
| 语料合法性 | `python -m local.gen_testcases.scan_corpus` | 100 题 / 2622 条 / **非法 0** | 2026-10-09 12:0x |
| D1 行为测试 | `python -m local.tests.test_rebuild_guards` | **13/0**（含"注入反向判断必须检不出"的可证伪点） | 同上 |
| D2 行为测试 | `python -m local.tests.test_identity` | **15/0**（含反向：`constraints.py` 不在闭包 → 改它不该重判） | 同上 |
| D3/D4 行为测试 | `python -m local.tests.test_apply_guards` | **14/0**（**桩替换，未跑 Docker**，已声明） | 同上 |
| C-102 行为测试 | `python -m local.tests.test_import_sync` | **7/0**，关键数字 **增量 N=7148 == 全量 N=7148**（修复前 C 实测 6348 vs 7148） | 同上 |

**本批次的 6 条缺陷与处理**：

| # | 缺陷 | 处理 | 复核 |
|---|---|---|---|
| 1 | `validate.py:227` 丢弃保护**判断写反** | `would_drop_legal()` 抽成**可注入**的模块级函数，方向修正；写盘前对**全部候选**校验 `check()` + `expected` 非空；两阶段写盘（plan/outcome 分离） | 审查代理 B 端到端复现过反向行为；本批次行为测试 13 条 |
| 2 | 缓存只比语料**条数**；增量导入不闭环 | 新建 `local/harness/identity.py`（全仓唯一实现）：**闭包式**判题器 + per-qid 语料 hash + **模板对** + 镜像 + 生效配置（含 ASAN）+ **库文本**提交代码 hash；增量与全量共用 `slot_fields_full()` 与 `load_local_rows_tagged()` | A-101/102/108/109/110/111/112、C-101/102/107 |
| 3 | `apply_found` 的 `--verify` 可选；零覆盖放行 | `--apply` **强制** `--verify`；`planned==0` / `judge_error>0` / `missing_false_ac>0` / `broken>0` / `regressed>0` 一律拒绝；非 `false_ac` 缺失只记录 | B-104/105/112、A-106/107/113 |
| 4 | `apply_found:290` 读**原始** `_unparsed` | 两个入口（`apply_found` **与** `scale_expand`）都改用过滤后的 `constraints.unparsed()` | B-106 |
| 5 | `final_verify.py` 是**字符串搜索** | 新脚本放**本批次目录**（旧脚本原地保留，A-117）；29 项全是行为测试；C-103 证明旧脚本 9 条检查的判别力为 0（20 个变异全 PASS） | C-103/104、A-117/118 |
| 6 | 交接混多阶段状态 | 本文件：只留生成区 + 验证记录 + 遗留；`STATUS` 由脚本生成；`--lint` 拦截手写数字 | C-106 |

## §C 遗留与未验证（**这些不是"已修好"**）

### 未执行

| 项 | 为什么没做 |
|---|---|
| **全量重判（必需）** | 身份与指纹都变了 → 状态表里 `_judge_version` 仍是旧的 `ceae30d9ca6b82dc`、带 `_identity` 的结果是 **0** ⇒ **8768 个结果全部过期**。重判约 209 分钟，**本批次未执行** |
| `final_verify.py` 的"变异自测" | C-103 用 20 个变异证明了**旧**脚本无效；新脚本有差分点（D1 注入、T10 桩），但**还没**做 C 那种"对整个新脚本做变异"的自证 |
<!-- lint-allow -->
| C-105 口径（`GetModelStats` 7168 / `metrics` 7148 / `GetProblem` 无过滤） | **未做**。C 实测 9 个模型里 6 个在两个页面显示不同一致率（最多差 0.70pp）；题目详情页 62.8% 是非现役行。这**推翻**了上一批次"C-002 复核关闭"的结论 |
<!-- lint-end -->
| A-112 的"身份不匹配就不导入" | **只做了一半**：现在保证增量与全量**一致**，但还没做到"身份过期的结果不进主统计" |
| A-114 / A-115 / A-116 / A-120、C-108 / C-109 / C-110 | P2，未做 |
| 运行预算与超时标定 | 未做 |

### 开放问题（**当前语料未触发 ≠ 已经修好**）

| 编号 | 内容 |
|---|---|
| **A-004** | 分块路径的**编译时间**计入运行截止（当前语料 4.80 MB < 预算 6 MB，分块 0 次触发） |
| **A-005** | 基础设施故障分类：docker 卡死记成提交 TLE；提交可以触发中止整批 |
| **A-009** | checker 在**被判进程内**执行，耗时计入提交的 5 s 预算（按题面上界扩语料前必须先处理） |
| **完成信号** | 仍依赖被测进程：蓄意 `exit(42)` 可伪造。**A-114 的推导**：D2/D3 不会让它更易利用，但"完成数匹配"数的是**执行过的槽位**，不是判定可信度 ⇒ 建议在 `_meta` 标 `completion: exit42-unauthenticated` |

### 环境限制（影响复核前提，必须说明）

**Docker Desktop 在这台机器上间歇性失灵**：实测同一时刻
`docker images local-judge:1` 能看到镜像、而 `docker image inspect local-judge:1`
报 `No such image`；连续 9 次失败后又成功。

**后果（这是我实测发现的，比 A-119 描述的更严重）**：
`validate.fingerprint()` 里镜像那一项会让**同一个工作树在同一台机器上**给出
**两个不同的"当前指纹"**（实测 20 分钟内看到 `93d99a8a3afd48c4` 与
`5fbb3683a17e2e58`，差别就是镜像）。其中一次 `validate` 因此把 800/800
绑在了**镜像不可用**的指纹上。

**已修**：`image_digest()` 重试 3 次（间隔 2 s / 4 s）；
`fingerprint()` **拿不到镜像就直接失败**（用能用的值顶替比失败更糟 —— 那正是抖动）。
**仍存在**：docker 抖动时 `validate` 与 `final_verify` 会**整体失败**（这是刻意的）。

### 主代理在本批次犯的错（保留记录，不删除）

1. **`--no-verify` 写成"打印警告后照常写盘"** —— 审查代理 A（A-113）指出这正是本批次要消灭的缺陷类型。已改为必须 `--no-verify` **与** `--force` 同时。
2. **manifest 里的 D3 验收式 `sum(counts) == len(plan)` 不可实现**（`sum()` 迭代 dict 键 → `TypeError`）且改对了也**恒真**（A-106）。
3. **`build_verify_plan` 没限定 `local_origin`** —— 会锁死 22/22 个待发布题（A-107 / B-112 各自独立算出同一结论）。
4. **design 文档里的哈希成本"72.96 s / 8.32 ms 每个"错了 85–165 倍**（A-116 实测 0.44–0.86 s）。
5. **C-102 的修复只做了一半**：我把字段构造抽成共用函数，但**标签本身**（`local_origin`）在增量路径里根本没打 → 测试一跑就红（N=0 vs 7148）。**这是行为测试抓到的，不是我的阅读。**
6. **同一类错误在本批次出现 5 次**：修复"看起来对了"、实际只做了一半，靠行为测试才发现。这恰好印证 C-103 —— 字符串搜索式的验收**永远抓不到**这类问题。

### 归档

- 上一批次的交接与报告：`docs/reviews/20261008-fix-correctness/`
  （`HANDOVER.md` / `triage.md` / `report-{A,B,C}.md` / `verification-log.md`）
- 本批次的过程记录：`docs/reviews/20261009-fix-guards/`
  （`manifest.md` / `主代理独立复核.md` / `design-*.md` / `report-{B,AC}.md` / `verification-log.md`）
