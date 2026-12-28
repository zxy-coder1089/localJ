# 新增 229 题判题入口

在仓库根目录使用 Python 3.12 和 Git 执行以下命令。校验无需题库或 Docker。

```sh
python tools/expansion/judge_delta.py --check
```

[manifest.json](manifest.json) 将题号分给 9 套判题程序。脚本在临时目录复制指定的基线源码，按 parent 顺序应用适配器和差异文件，再校验按 LF 规范化的 SHA-256 和 Python 语法。基线文件变更会使校验失败，复核历史结果时请使用本版本的完整代码。默认判题入口保持原有行为。

## 单份生成代码

```sh
python tools/expansion/judge_delta.py --qid 9 --lang python3 --file submission.py --bank /path/to/inputs
```

- 输入为已抽取并完成接口适配的 UTF-8 代码。语言键见 `plan.json` 的 `labels`。
- 授权数据目录需包含 `plan.json`、`reference-index.json`、`bank/local/testcases/<qid>/cases.json` 和 `bank/MCIBench-test/metadata/templates/snippets/<qid>/<语言标签>.json`。脚本逐题核对用例和十份模板的摘要。仓库不附带该数据包。
- 执行需要本地 Docker 镜像 `local-judge:2`。单次最多使用前 100 个用例，运行超时参数为 5 秒，容器内存上限 3072 MiB。C/C++ 通过时还需 ASan 确认。
- 输出 JSON。退出码 0 表示获得有效判定，是否通过测试请读 `ac_status`。参数不完整或判定未完成返回 2，校验异常等返回非零。整个过程不请求模型。
