# local/ — MCIBench 本地判题系统（十语言、离线、可复现）

**当前题库与恢复方式**　公开仓库保留代码和 100 题基准用例。正式评测使用独立的 1,260 题 × 10 语言数据包（v3，2026-12-17），包含评测提示、接口模板、测试用例和参考源码；v3 修复了 fullref 回归的 P0/P1 问题并在最终判题闭包下验证 12,600/12,600 个参考解槽位。请先阅读[版本清单与恢复说明](docs/benchmark-data.md)。下文的 500 题数据为早期版本。

大模型生成代码后，本地调用 **10 种语言**的编译器（Docker 沙箱、`--network none` 断网可跑）
编译运行测试用例，判定 AC/WA/CE/RE/TLE，输出与历史 LeetCode 判题结果**同构**的 JSON。
下游 pass@k、CSV、数据库导入、仪表盘零改动；历史 LeetCode 结果保留，仅新评测走本地口径。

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

> ArkTS 走"华为 TypeScript 编译器 + Node 运行"，**不是**真机 ArkTS 字节码（es2abc/ark_js_vm 需要
> 2.2 GB 的 HarmonyOS CLI 工具，见 §10）。题目接口用 `number[]`/`number[][]`，与平台语料一致。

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
  testcases/<qid>/cases.json  每题最终语料
  results/                 参考解、批次、行为矩阵、回执等产物
```

审计工具与全部实测结论见 `docs/对拍工作流.md`；交接说明见 `docs/交接文档-评测平台.md`
（该文档按约定不入版本库）。

## 使用流程

### 1. 构建判题镜像（在线一次，离线部署用 docker save/load）

```bash
# 需要先把两个离线依赖放进 local/docker/vendor/（gitignore，不进版本库）
#   cangjie-sdk-linux-x64-1.0.5.tar.gz        268.7 MB
#   ohos-typescript-4.9.5-r10.tgz               6.9 MB
cd local/docker && docker build -t local-judge:2 .
docker save local-judge:2 | gzip > local-judge-2.tar.gz   # 4.52 GB，拷到离线机
docker load < local-judge-2.tar.gz
```

> `local-judge:1`（8 语言，2.73 GB）保留用于复现更早的历史结果；新评测统一用 `:2`。

### 2. 判题（新评测产物 → 同构结果 JSON）

```bash
python local/judge.py -submit_gen   <run_name> --max_cases 30 --max_workers 4
python local/judge.py -submit_trans <run_name> --max_cases 30 --max_workers 4
# 分批并行：-id_list "40,624,1014"
```

结果写入 `Submit_Result/Submit_Results[_Trans]_<run_name>/<qid>/<qid>_<lang>[_<src>_<tgt>]_<n>.json`，
与旧约定完全一致；断点续跑 = 结果文件存在即跳过。每个结果目录附 `judge_meta.json`
（judge 版本、镜像 digest、语料哈希、时间）——**判题源码一变，旧结果的 identity 即失效**，
这是设计如此，不是 bug。

### 3. 批量评测（平台）

```powershell
python -m local.tools.run_batch --batch eval_xxx --models "kimi-k2.5,deepseek-v4.1-flash-1017" \
  --languages "Python3,C,C++,C#,Java,JavaScript,Golang,Rust,Cangjie,ArkTS" \
  --qids-file local/results/batches/eval_xxx.qids.txt \
  --samples 5 --temperature 0.7 --workers 4 \
  --behavior-problems 5 --behavior-cases 5 --key sk-xxxx
```

仪表盘（`local/dashboard`，默认端口 8090；`config.eval500.yaml` 为 8091）里也能直接发起：模型、语言、题量（前 N 题）、
指定题号、采样次数、行为矩阵题数都是表单参数。

## 代码翻译（trans）

除代码生成外，平台也支持**代码翻译**评测：把源语言代码翻成目标语言，按目标语言跑同一套用例。

```bash
# 单源语言：Python3 -> Rust/Cangjie
python -m local.tools.run_batch --batch trans_demo --models deepseek-v4.1-flash-1017 \
  --task trans --src-lang python3 --languages "Rust,Cangjie" \
  --qids-file local/results/batches/demo.qids.txt --samples 1 --key sk-xxx

# 全语言对（10 个源 × 9 个目标 = 90 对）
python -m local.tools.run_batch --batch trans_all --models kimi-k2.5 \
  --task trans --src-lang all --qids-file ... --samples 1 --key sk-xxx
```

| 环节 | 说明 |
|---|---|
| 源程序 | 复用该模型已有的生成结果（`gen_codes`）；`--source-mode generate` 时缺失的源语言代码会先现场生成并判题 |
| 翻译 | `local/tools/trans_pilot.py`，提示词与 SFT 训练数据一致（`build_translation_prompt`），空输出翻倍重试 |
| 判题 | `local.judge -submit_trans`：译文按目标语言编译运行，与生成判题同一套用例 |
| 指标 | pass@1 / pass@N / 稳定性 / **行为保持率**（译文与源程序判定一致的比例）/ 源程序 pass@1 |
| 产物 | `local/results/trans/<batch>/{sources,codes,results}/<model>/`；独立库 `local_<batch>.db`（`trans_slots` 表） |
| 行为矩阵 | 源程序 + 各目标语言译文放在同一张矩阵（Code-MUE 口径），编译失败的译文被隔离 |
| 详情页 | `GET /eval/trans?batch=&qid=&model=` 返回源程序/译文/逐候选判题结果，前端双栏对照 |

实测（deepseek，10 题 × Python3→9 语言）：8 种语言译文 100% 保持，`Python3→Cangjie` 70%（3 份译文输出被截断/含省略号，编译失败）。

## 判题语义

- 测试形式：**函数级测试**——驱动构造语言原生参数直接调用、比对返回值，不经过文本序列化。
- 判定 = 编译 + 全部用例通过（二值 oracle）；编译失败→CE、超时→TLE、OOM→MLE、
  崩溃→RE、输出不符→WA、全过→AC。
- 组合类输出（List[List[...]]）按行集合匹配（顺序不敏感、行为等价）。
- 每题默认最多 30 个用例（`--max_cases`），首个失败即停。
- 沙箱：`--network none`、**1536 MB**、单核、进程数限制、编译/运行分别限时。
  内存上限必须容得下**编译**（实测 gcc 峰值 1.16 GB、g++ 1.00 GB）；批量时并发要下调。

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

## 参考解（reference）与生成工具链（历史 500 题版本）

十语言共 **5000 个槽位**（500 题 × 10 语言），参考解目录：
`MCIBench-test/solutions/reference/<qid>/<qid>_<Label>_ans1.txt`（`load_reference` 的唯一路径）。

| 语言 | 参考解 | 复核 |
|---|---:|---|
| 原 8 语言（历史） | 约 50%（Rust 248/500、C++ 269/500 …）| — |
| **仓颉** | **500 / 500** | 全量复核 500/500 Accepted |
| **ArkTS** | **500 / 500** | 全量复核 500/500 Accepted |

> "500 题 8 语言参考解齐全"指的是主库 `references` 表；磁盘目录只有约一半。
> 仓颉/ArkTS 是目前覆盖最全的语言。

生成流程（Agent 自己写、自己验、自己归档）：

```powershell
python -m local.tools.refgen_status                        # 覆盖矩阵
python -m local.tools.refgen_todo --langs arkts            # 缺哪些
python -m local.tools.ref_check --qid 40 --lang arkts --file <候选> --json
powershell -File local/tools/refgen_run.ps1   -Langs arkts -Shard 1 -Shards 3 -TwoPass -Json   # GLM 路线
powershell -File local/tools/refgen_codex.ps1 -Langs arkts -Shard 1 -Shards 3 -Model gpt-6-luna # Codex 路线
```

防作弊约束写在 `.claude/skills/ref-solution/SKILL.md`：只读题面/存根/参考解，
不得读 `cases.json` 的 `expected` 反推，不得改 harness/判题器，不得联网。

## 行为相似性矩阵（Code-MUE 口径）

批次评测可以为每道题预算"候选之间行为是否一致"的矩阵（`--behavior-problems N`，
批次结束即算好，前端点开即读缓存）。口径与 Lab 的 Code-MUE 一致：

1. 对每个候选，在 K 个 probe 上执行，收集**输出**并归一化成 token：
   正常返回→`('value', semantic_key)`、异常→`('exception', 类型)`、
   编译失败/超时/未分类→`('isolated', 候选, probe)`；
2. `w[i][j]` = 两候选 token 相同的 probe 比例（对角线 1）；
3. 谱熵 `U = -Σ p log p / log n`（p 为 `w/n` 特征值归一化），0=行为集中、1=完全分散。

多解题通过校验器的答案折叠成同一个 token；浮点统一 12 位有效数字，列表是否保序由题目规格决定。
**U 低只说明行为集中，不代表代码正确。**

## 与旧链路的对应

| 旧（LeetCode） | 新（本地） |
|---|---|
| `CodeTest6.py -submit_gen/-submit_trans` | `local/judge.py -submit_gen/-submit_trans` |
| cookie 池 / curl_cffi / CSRF / 分片脚本 | 全部不需要（旧脚本保留备用） |
| LeetCode 隐藏测试 | 本地语料（500 题，经多语言差分 + 校验器验证） |
| 判题 JSON（9 字段） | 本地生成同 schema JSON |

## 已知口径差异

1. 测试用例与 LeetCode 隐藏测试不同 → 与历史结果不可直接混比，报告需注明 judge 版本
   （见 `judge_meta.json`）。
2. 组合类输出顺序不敏感 → 行为等价语义，稍宽松。
3. runtime/memory 为本地容器实测，percentile 置 0.0。
4. `submit_id` 置 0（下游只用文件名和 `ac_status`）。
5. ArkTS 用 `ohos-typescript` + Node 执行，与真机 ArkTS 运行时存在差异（语言语义一致，
   但无 ArkUI 组件能力）——本题库只考纯函数/类，够用。
