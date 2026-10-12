> 历史记录：本文保留当时的状态和结论，当前状态统一见 [当前状态](D:/MCIBench-main/local/docs/当前状态.md)。修复实施仍在进行，不能用本文的历史通过数验收新版本。

# 最终版本状态表（**自动生成，不要手改**）

> 本表由 `python -m local.tools.gen_status_table --write` 生成。
> 手写数字**必然漂移**（用户第 6 条：文档写 2665，实际 2622）——
> 所以 `HANDOVER.md` 不写数字，只引用本表；验收脚本用 `--check` 断言它没过期。

<!-- BEGIN GENERATED -->
| 项 | 值 | 来源 |
|---|---|---|
| 仓库 HEAD | `0d7a29e` | git |
| 工作区 | **有未提交改动** | git |
| 镜像 | `sha256:806c29c20527` | docker |
| 语料 | **2622 条** / 100 题 | 遍历 `testcases/*/cases.json` |
| 判题器指纹 | `ade36308a27e5fee` | `validate.fingerprint()` |
| `golden_check.json` | 800 条，`status_full=Accepted` **800** | 逐行解析 |
| 记录里的指纹 | ['ade36308a27e5fee'] | 同上 |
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
<!-- END GENERATED -->
