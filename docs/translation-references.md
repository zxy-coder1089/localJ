# 模型评测中的代码翻译

新翻译批次使用 `verified_reference`。同一批次里，每个题号和源语言只有一份通过验证的输入。所有模型、目标语言和采样序号共用它。采样次数只决定生成几份译文。

## 从选题到翻译

1. 采用 `common.py` 的参考解编号，通常为第 1 份。第 47 题 C++ 和第 2555 题 Java 用第 2 份。
2. 先读 `MCIBench-test/solutions/reference/<题号>/<题号>_<语言>_ans<编号>.txt`。文件不存在时，只从 `MCIBench-test/dashboard/packages/server/data/mcibench.db` 的 `references` 表读取相同题号、语言和编号的记录。若有多条，取最小的 id。文件为空、损坏或判题未通过时，直接跳过该组合。禁止从模型生成历史选码或临时生成源码。
3. 源码统一为 UTF-8 和 LF 换行。对已校验语料使用本地 Docker 判题器，沿用翻译判题的前 30 个用例上限和 5 秒运行预算。仅接收执行完整、有效用例非空且全部通过的 Accepted 结果，检查输出协议、执行监督记录和 C/C++ 的 ASan 确认。判题环境错误单独记录。
4. 全部参考源码验证结束后才开始请求译文。所有模型跳过相同的不可用组合，其他源语言仍可参加。若无可用源码，批次标为失败，保留跳过清单，模型调用数为零。

## 查看和复查

- 在模型评测进度和批次指标中展开跳过清单，可查看题号、源语言和原因。单题对照显示参考来源和 SHA-256。
- `local/results/trans/<批次>/references/manifest.json` 记录判题器、镜像、来源、快照、源码哈希、测试语料哈希、接口模板和判题结果。对同目录快照运行 `sha256sum` 可核对实际输入。译文判题文件中的 `reference_sha256` 应与它一致。
- 状态中的 `slots_expected` 是每个模型计划的译文数，`slots_eligible` 是参考验证后可翻译的数量。`missing_source` 单列被跳过的译文数。`failed` 只计可翻译范围内生成或判题未完成的数量。
- 每个语言对只统计采样齐全且有有效判题结果的题目。先按题计算通过比例，再取平均得到 pass@1。模型出现调用失败时，各自有效题数仍可能不同，比较时需同时查看样本量。
- 历史翻译批次保留原始数据。未标记 `verified_reference` 的批次按历史口径展示，源程序可能因模型或采样而异。历史判定一致率包括两边都未通过的情况，不能据此推断逐用例输出一致。新批次参考源码已通过，判定一致率与译文通过率重合，因此只展示译文指标。

## 接口和离线验证

`POST /api/v1/eval/start` 的翻译任务可省略 `source_mode` 或指定 `verified_reference`。旧的 `existing`、`generate` 请求会被拒绝。命令行 `local.tools.run_batch --task trans` 使用同一规则。正式翻译仍需要服务器配置 `eval.api_key` 或环境变量 `MCIBENCH_API_KEY`。

在包含 `local` 的目录执行 `python -B -m unittest local.tests.test_translation_references`。测试用临时数据和模拟模型响应，不访问模型服务。
