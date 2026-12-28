# MCIBench 多语言题库与本地判题系统

MCIBench 使用同一道题的测试用例评测多种语言的生成代码和跨语言译文。当前生成评测覆盖 **1,489 道题、10 种语言**。L1 和 L2 三个批次共取得 **288,900 条有效判定**。

## 题库范围与数据恢复

| 范围 | 题数 | 内容与用途 |
|---|---:|---|
| [公开仓库的基准用例](testcases/) | 100 | 稳定性和翻译共用的题目子集，题号与 `MCIBench-test/metadata/TransCode_targ_ids.txt` 一致 |
| [v3 数据包与恢复说明](docs/benchmark-data.md) | 1,260 | 2026-12-17 存档，12,600 个题目与语言组合的默认参考解均通过本地用例 |
| 本次全库生成评测 | 1,489 | 在 v3 题目范围上新增 229 题，题号与 `MCIBench-test/metadata/GenCode_ids.txt` 一致 |

**复现范围**　克隆本仓库可取得判题代码与 100 题基准用例。v3 数据包可恢复原有 1,260 题。复现本次全库评测还需另行取得新增题目的题面、接口、测试用例、参考解及配套判题配置。上表中的 `MCIBench-test/` 路径相对于工作区根目录。

## 三批实验结果

截至 2026-12-28，各批次均有 10 个模型参与，所有计划提交均已得到判定。通过率按通过本地测试的提交数除以有效判定数计算，编译错误、答案错误、运行错误和超时等均计入分母。

| 批次 | 每个模型的评测范围 | 有效判定 | 通过数 | 通过率 |
|---|---|---:|---:|---:|
| L1 代码生成 `eval10_all_v2` | 1,489 题 × 10 种语言 × 1 次 | 148,900 | 124,621 | **83.69%** |
| L1 生成稳定性 `stab10_all_v2` | 100 题 × 10 种语言 × 5 次 | 50,000 | 40,617 | **81.23%** |
| L2 代码翻译 `trans10_all_v2` | 100 题 × 90 个有向语言对 × 1 次 | 90,000 | 72,412 | **80.46%** |

- **生成**　新增 229 题只进入生成批次。生成批次使用 `glm-5.3-flash`，稳定性和翻译批次在对应位置使用 `gemma-3-4b-it-ssvip`，其余 9 个模型相同。跨批次比较时需控制题目和模型范围。
- **稳定性**　同一模型在同一道题、同一种语言下的 5 次提交构成一组。10,000 组中，7,189 组全部通过，1,515 组部分通过，1,296 组全部未通过。至少一次通过的组占 **87.04%**，表中的 81.23% 按单份提交计算。
- **翻译**　10 种源语言各对应 9 种目标语言。10,000 份源程序单独核验，未计入 90,000 份译文。源程序通过的 69,597 个配对中，61,543 份译文也通过，通过保持率为 **88.43%**。若把双方均未通过的 9,534 对也计为一致，全部配对的判定一致率为 **78.97%**。判定一致无法证明程序行为等价。

本次统计包含历史补判与原模型补样。末轮 10 个位置均采用第一份可判代码，其中 3 份旧 C 提交因 ASan 检查超时重新采样。原始回执单独保留。各轮的判题版本和输出长度上限有差异，结果仅反映本地测试范围。

### 仓颉编译错误与行为相似度

稳定性批次的 5,000 份仓颉提交中，**1,107 份通过编译（22.14%）**，其中 1,017 份通过测试（编译后通过率 91.87%，全量通过率 20.34%）。同一批 100 道题的仓颉参考解在相同判题镜像下均通过历史回归。

按每份失败提交的首条编译诊断统计，3,893 份编译失败中有 2,108 份（54.15%）在 `for`、`while` 或 `if` 处缺少圆括号，例如写成 `if remaining == 0 {`。这些错误在提交适配前就已出现。另有 395 份首条诊断为成员或方法不存在，涉及 `append`、`sort` 等调用。单份代码可能同时含有多种错误。

编译失败会影响[行为相似性矩阵](#行为相似性矩阵)。仓颉的 10,000 个不重复候选对中，全部候选对的平均相似度为 **15.38%**。只保留双方均通过编译的 1,605 对时，均值为 **95.83%**。后者只覆盖 16.05% 的候选对，不能代表所有仓颉输出。

## 本地判题环境

判题器在 Docker 沙箱中编译、运行代码，可用 `--network none` 断网判题。结果沿用历史 LeetCode JSON 格式，便于导入数据库和[本地仪表盘](dashboard/README.md)。调用远程模型生成代码需要联网。

| 语言 | key | 判题工具链 | 镜像内路径 |
|---|---|---|---|
| Python3 | `python3` | CPython 3.12 | 系统 |
| C | `c` | gcc 13 | 系统 |
| C++ | `cpp` | g++ 13 + uthash | 系统 |
| C# | `csharp` | .NET 8（离线 NuGet）| `/opt/dotnet` |
| Java | `java` | OpenJDK 21 | 系统 |
| JavaScript | `javascript` | Node 20 | 系统 |
| Golang | `golang` | Go 1.22 | 系统 |
| Rust | `rust` | rustc 1.79 | 系统 |
| **仓颉 Cangjie** | `cangjie` | **cjc 1.0.5**（SDK 268 MB → `/opt/cangjie`）| `/opt/cangjie/bin/cjc` |
| **ArkTS** | `arkts` | **ohos-typescript 4.9.5-r10**（TS 分支，纯 JS 实现）+ Node 执行 | `/opt/arkts/node_modules/ohos-typescript` |

> ArkTS 使用 `ohos-typescript` 编译并由 Node 执行，验证范围限于函数和类接口，未覆盖真机运行或 ArkUI。

## 目录结构

```
local/
  common.py                路径/语言常量（LANGS=10，CORE_LANGS=原 8 语言）
  judge.py                 drop-in 判题器（核心入口）
  harness/
    typespec.py            签名类型系统（Python3 签名 → TypeSpec；ArkTS number 按 53 位）
    render.py              10 语言测试驱动渲染器（普通版 + 设计版）
    output_drivers.py      输出协议驱动（含 output_cangjie.py / output_arkts.py）
    runner.py              编译+运行执行器（host / docker 双后端）
    container_supervisor.py 容器内 runner
    dataio.py              编码输入通路（突破源码字面量规模上限）
  docker/
    Dockerfile             十语言镜像（ubuntu + 10 工具链 + 仓颉 SDK + ohos-typescript）
    judge_exec.sh          容器内编译/运行入口（`cangjie) cjc -O2 …`、`arkts) node …/tsc`）
    vendor/                离线依赖（gitignored）：仓颉 SDK 268 MB、ohos-typescript 6.9 MB
  tools/
    ref_check.py           单题单语言跑全量用例，输出 Accepted 或第一处不一致
    refgen_todo.py         扫描缺参考解的 (qid, lang)
    refgen_status.py       十语言覆盖矩阵
    refgen_run.ps1         GLM(Claude Code) 批量生成：两遍 flash→pro、分片、配额等待
    refgen_codex.ps1       Codex 批量生成：-Model gpt-6-luna、配额感知
    wait_and_run_codex.ps1 等额度恢复后自动起分片
    run_batch.py           批次评测：生成→入库→判题→指标→行为矩阵→导入批次库
    behavior_matrix.py     行为相似性矩阵（Code-MUE 口径：语义 token + 谱熵 U）
  lab/                     Lab 侧：metrics.py（Code-MUE 内核）、behavior.py、catalog.py 等
  dashboard/               仪表盘（Go 服务 + Vue3 前端），批次评测与 Lab 页面
  testcases/<qid>/cases.json  每题基准测试用例或恢复后的语料
  results/                 参考解、批次、行为矩阵、回执等产物
```

## 使用流程

以下命令从工作区根目录执行，假定本仓库位于 `local/`，题面、接口和评测材料已按对应版本准备好。

### 1. 构建判题镜像（在线一次，离线部署用 docker save/load）

```bash
# 需要先把两个离线依赖放进 local/docker/vendor/（gitignore，不进版本库）
#   cangjie-sdk-linux-x64-1.0.5.tar.gz        268.7 MB
#   ohos-typescript-4.9.5-r10.tgz               6.9 MB
docker build -t local-judge:2 local/docker
docker save local-judge:2 | gzip > local-judge-2.tar.gz   # 4.52 GB，拷到离线机
docker load < local-judge-2.tar.gz
```

> `local-judge:1`（8 语言，2.73 GB）保留用于复现更早的历史结果；新评测统一用 `:2`。

### 2. 判题（新评测产物 → 同构结果 JSON）

```bash
python local/judge.py -submit_gen   demo_gen --max_cases 30 --max_workers 4
python local/judge.py -submit_trans demo_trans --max_cases 30 --max_workers 4
# 分批并行：-id_list "40,624,1014"
```

结果写入 `Submit_Result/Submit_Results[_Trans]_<run_name>/` 下的题号目录。判题器会跳过已有结果文件。比较不同版本时请使用新的运行名称，并核对 `judge_meta.json` 中的判题版本、镜像和语料哈希。

### 3. 批量评测

显式指定 `--qids-file`，每行一个题号。请先准备题号清单和环境变量 `MCIBENCH_API_KEY`。示例会调用模型，可能产生费用，模型名称以实际服务配置为准。

```bash
python -m local.tools.run_batch --batch eval_demo --models "kimi-k2.5" \
  --languages "Python3,C,C++,C#,Java,JavaScript,Golang,Rust,Cangjie,ArkTS" \
  --qids-file local/results/batches/demo.qids.txt \
  --samples 5 --temperature 0.7 --workers 4 \
  --behavior-problems 5 --behavior-cases 5
```

也可通过本地仪表盘选择模型、语言、题号、采样次数和行为矩阵题数。默认服务端口为 8090。

## 代码翻译（trans）

历史批次 `trans10_all_v2` 使用各模型自己的源程序快照，源程序可能未通过测试。当前 [`run_batch.py`](tools/run_batch.py) 新建翻译任务仅支持 `--source-mode verified_reference`，各模型使用同题、同源语言下经过验证的参考源码。两种取源方式会影响通过率，比较时应注明批次及取源方式。

```bash
# 单一源语言，Python 3 译为 Rust 和仓颉
python -m local.tools.run_batch --batch trans_demo --models kimi-k2.5 \
  --task trans --src-lang python3 --languages "Rust,Cangjie" \
  --qids-file local/results/batches/demo.qids.txt --samples 1

# 对题号清单中的每道题展开全部 90 个方向
python -m local.tools.run_batch --batch trans_all --models kimi-k2.5 \
  --task trans --src-lang all --source-mode verified_reference \
  --qids-file local/results/batches/demo.qids.txt --samples 1
```

[`translation_references.py`](tools/translation_references.py) 负责选择和验证参考源码。译文按目标语言运行同一题的测试用例。可在批次详情中对照源程序、译文及判定，相关文件位于 `local/results/trans/<batch>/`。

## 判题语义

- 测试驱动按题目接口构造原生参数，调用函数或类方法，再按题目规格核对结果。
- 常见判定包括通过（AC）、答案错误（WA）、编译错误（CE）、运行错误（RE）、超时（TLE）和内存超限（MLE）。
- `judge.py` 默认每题最多使用 30 个用例，可通过 `--max_cases` 设置上限。历史批次的具体设置以对应回执为准。
- Docker 沙箱默认使用单核和 3,072 MiB 内存，限制进程数，编译与运行分别限时。批量运行时应为编译阶段预留内存。

## 输入规模上限与编码通路

驱动原本把用例**以源码字面量嵌入**，这条路有硬上限（实测，8 语言时代）：

| n | python3 | c | cpp | java | javascript | csharp | golang | rust |
|---|---|---|---|---|---|---|---|---|
| 5,000 | OK | OK | OK | OK | OK | OK | OK | OK |
| 10,000 | OK | OK | OK | **CE** | OK | OK | OK | OK |
| 20,000 | OK | OK | OK | CE | OK | OK | OK | **CE** |

Java 撞 64KB 单方法字节码上限、Rust 撞常量上限。`harness/dataio.py` 在用例超出阈值时改用
「编码 token 流 + 运行时解析」，实测 n=100000 在 8 语言下全部通过；小语料仍走字面量路径。

**新语言的两个坑**（2026-11 实测）：

| 语言 | 现象 | 处理 |
|---|---|---|
| 仓颉 | `cjc` 编译嵌套数组/字符串字面量极慢：q3169（1.6 MB）>10 min；q3243 的 35 个 <8 KB 用例全部内联也跑不完 120 s | 一维 int 容器 >32 KB、**嵌套容器 >1 KB**、字符串数组 >8 KB 改走 `_mciInts*`/`_mciStrs*` 紧凑通道（`"a,b;c,d"` + 运行时解析）。 |
| 仓颉 | 无 Rune 字面量（`'B'` 是 String）| 统一生成 `Rune(<codepoint>)` |
| ArkTS | `number` 是 IEEE-754 双精度 | 位宽声明按 **53** 计算（与 JavaScript 一致），避免用完 64 位导致丢用例 |
| ArkTS | 大驱动 | `tsc` 对 2 MB 驱动约 1.2 s，120 s 预算充足；判题器按 1.5 MB 分块 |

## 参考解（reference）与生成工具链

参考解目录：
`MCIBench-test/solutions/reference/<qid>/<qid>_<Label>_ans1.txt`（`load_reference` 的唯一路径）。

原 1,260 题的参考解覆盖与校验见 [v3 存档说明](docs/benchmark-data.md)。

可用以下工具检查参考解覆盖范围，并按题目和语言验证候选文件。

```powershell
python -m local.tools.refgen_status                        # 覆盖矩阵
python -m local.tools.refgen_todo --langs arkts            # 缺哪些
python -m local.tools.ref_check --qid 40 --lang arkts --file MCIBench-test/solutions/reference/40/40_ArkTS_ans1.txt --json
powershell -File local/tools/refgen_run.ps1   -Langs arkts -Shard 1 -Shards 3 -TwoPass -Json   # GLM 路线
powershell -File local/tools/refgen_codex.ps1 -Langs arkts -Shard 1 -Shards 3 -Model gpt-6-luna # Codex 路线
```

编写参考解时只使用题面、接口和允许查阅的参考资料。不得从 `cases.json` 的 `expected` 反推答案，也不得修改判题规则来通过测试。

## 行为相似性矩阵

[`behavior_matrix.py`](tools/behavior_matrix.py) 使用 Code-MUE 方法，在相同的探测输入上执行多份候选代码。可通过 `--behavior-problems` 和 `--behavior-cases` 指定题数和每题的探针数。

1. 将每个探针的输出按题目规格归一化。多解题中通过校验的等价答案归为同类，异常按类型比较。编译失败、超时和未分类失败分别隔离。
2. 两份候选的相似度为归一化结果相同的探针比例。对角线为 1，编译失败的候选与其他候选的相似度为 0。
3. 用相似度矩阵的归一化特征值计算谱熵 `U`，衡量候选行为的分散程度。低谱熵表示在这些输入上行为集中，仍需结合测试通过率判断正确性。

本次稳定性实验使用每题 5 个探针，100 题共 10,000 组 5 × 5 矩阵。每组取 10 个不同的候选对，不计对角线。补入 39 份候选后，更新了 21 题的 38 组，其余 9,962 组保留原缓存。

复核发现，q2288 的两份 GPT-5 Go 提交在历史判题中报 `undefined: big`，探针执行时有输出。两个版本对 `math/big` 的自动导入规则不同，涉及该组的 7 个候选对。统计保留历史正式判定。

## 已知口径差异

1. 测试用例与 LeetCode 隐藏测试不同 → 与历史结果不可直接混比，报告需注明 judge 版本
   （见 `judge_meta.json`）。
2. 列表顺序与多解答案的处理由具体题目的校验规则决定。
3. runtime/memory 为本地容器实测，percentile 置 0.0。
4. `submit_id` 置 0（下游只用文件名和 `ac_status`）。
5. ArkTS 用 `ohos-typescript` + Node 执行，与真机 ArkTS 运行时存在差异（语言语义一致，
   但无 ArkUI 组件能力）——本题库只考纯函数/类，够用。
