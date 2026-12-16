# 2026-10-17 SQL 原生路径与第五批交接（阶段进展，完整目标未完成）

完整目标仍未完成：全部 2944 题选模型后生成／从真实生成源码翻译，再独立本地判定。不要以入口覆盖、公开格式完整或少量运行样本宣布完成。不改正式 judge.py 及 25 文件闭包；历史 7148 / FP70 / FN43 未变。

当前已完成的重要事实：

- 原生 MySQL 8.0.36 路径已实现，保留 SQLite 和八语言。镜像必须用完全限定平台引用 `docker.io/library/mysql@sha256:65ce0889751900d2dd5fc5aa5a5fb59073d401fc43df2eae6bd6afb18e7626dd`；本机 Docker 对短名有“image ls 可见但 inspect 失败”的故障。镜像是官方同一内容，从 ECR 补齐原镜像源 403 的两层后获得官方引用。不要重新拉取已存在镜像。
- PyMySQL 1.1.2 官方 wheel 与 MIT 许可证已固定。客户端通过 Docker exec 字节桥连接无网络、只读根目录、非 root 的临时 MySQL 容器；SQL 使用受限账号，没有宿主文件／端口／答案注入。
- 旧 q601 SQLite RE 的原源码不改，在 MySQL 下 13/13 通过。新生成的另一个 q601 源码确有错误，只输出官方示例 id 5、6，漏了 7、8；真实模型任务仍保持 WA，不能混淆两份源码。
- 2 个新 MySQL 生成目标及两种 MySQL→Python 翻译入口已完成。翻译目标均 AC，但保持率为 0：q601 模型改了算法，q177 源函数本身存在 MySQL 语法错误。不能把目标 AC 当作等价翻译。
- 第五批原任务 `e58048dbf8824df8b5d95ae90ed2d887` 为 failed，原始完整快照 `1.json` 保留。题号 1179/1193/1204/1211/1251/1280/1321/1327/1341/1378。7 份 AC；q1341 原 RE 已证明执行器误拒；q1179/q1211 原先被参考门禁拦截，不曾签发候选结论。
- q1179 题面明确 13 列、Apr–Dec 为 NULL；旧 parser 把省略号当真实输出列。已按可定位文字展开，增加独立月度 pivot 控制器。原候选代码不改通过新 13 条语料。
- q1211 旧 Python/SQLite 答案在 0.475→0.47、1.005→1.00 两处共犯浮点错误。旧包已归档撤回。用整数控制器、独立 Decimal 实现、真实 MySQL 45 组输入核对，明确 INT 除法 scale4、AVG scale8、percentage scale5、最终正数 half-up 两位的版本化 profile。保留原 12 条模型输入、重新算两处答案并通过完整门禁发布；新 cases SHA `cbb6b3913b198974592366bbc2cdd715d40dd804b8c7d88f97419a269b09f442`。范围：最多 2000 行；无大小写分组冲突的 ASCII 名称／null；其他合法 collation 家族仍待核实。
- q1341 合法括号 SELECT UNION 被 `command()` 误拒。已修复浅层命令识别；同一份原代码 13/13 AC。旧执行证据按 qid + corpus + source + executor SHA 精确标为失效，不改原始结果。
- q607 公开 MDY 日期已按声明 DATE 和该题明确示例转换，不改冻结 JSON／普通 TEXT。当前真实 MySQL 建表和装载审计为 98 题、103 条公开输入全部通过；SELECT 1 是结构／传输夹具，不是功能正确性证据。
- 两个缺口修复任务 `37950090dbbf4361a71f8b7757cb2427` 已 completed，q1179/q1211 新候选均 AC；快照 `repair.json`。两个原候选均另有不改源码复判证据（各自 fix 子目录）。
- 50 个旧 SQL 包已重新校验（含注释迁移），q1211 修复包及 q1179 新包已发布；当前通用独立语料包 52。11 个已有 MySQL 参考门禁及 20 个协议包重新通过。15 题审计范围不扩张、不冒充已审查错误程序检出率。
- 表格行为语义键 v2 已完成，保持表格列名大小写、q177 标量展示标题、整数与精确整数浮点数的既有比较规则；字符串／bool／null／dtype、真实算法差异和编译错误仍区分。真实 q1211 MySQL→Python 两候选各 13/13，四个探测输入保持率均 1.0，原始值八处仅数值表示不同。历史指标不追写。
- 新增已知错误历史源契约防护：q180 TEXT 整数混用、q1179 省略号不能为新翻译任务签发判定，保留原源码、译文与契约，标记 `source_contract_requires_review`。尚未实现有证据的契约迁移；q42／旧 DataFrame 冻结格式继续保留。57 项相关回归通过，最终完整 379 项回归通过；`regressions-source-review-final.log`、构建和机器汇总通过，`verify_progress.py` 已签发 `acceptance.json`。
- 最终构建 `e5f6fc231746443ee7b30d9964fb9e4c39f4bb70eda931ab524afad3ca230f3b`，服务已恢复，8090，Go PID 39860。不要依旧 session 69752 启动另一份服务。
- 最后机器核对 API：52 个通用包、20 协议、15 审计；正式 25 文件闭包不变，7148/70/43 不变，暂无活动 lab 任务。旧第五批 API 视图 SHA 为 `1c2001e6f5e98afd4f381a520c6808a89b64a33787cab3c995d8abbb28388e3f`，API 原样保留；该值包含两处只读派生建议，不能称为 raw 指纹。数据库存储结果 SHA 为 `256e89571d1cc3c3e711b584bb8edbd77e388cd46687d84788f779595269ea8f`，等于原快照去除两处只读派生字段后的结果。新旧结果均未追写。

主要当前证据：

- `reviewed-controllers-qa.json`：q1179 三语言各 4 条；q1211 Python/MySQL 各 45 条；q607 实际查询通过。
- `public-schemas-final.json`、`runtime-final.json`：最终 source 下的 98/103 schema 审计和 10 项运行契约检查均通过。
- `sql-revalidation-final.json`、`native-revalidation-final.json`、`protocol-revalidation-final.json`。
- `1179-fix/original-source-rejudged.json`、`1211-fix/original-source-rejudged.json`、`1341-fix/original-source-rejudged.json`。
- `../20261017-mysql/` 保存原生阶段模型任务、两种翻译、旧阶段回归／构建和 UI 截图。
- `current-replay-final.json` 13 份、`behavior-replay-final.json` 2 份、`legacy-replay-final.json` 19 份回放失败 0；未完成／已失效组显式列出。
- `runtime-coverage.json` 精确合并为 96/23752 个已检查运行组合，源探测／仅参考门禁的 q177 MySQL 不计作完整目标候选。
- 阶段总结：`../../原生MySQL与52题SQL阶段总结-20261017.md`。`verify_progress.py` 只读核验 live API、包新鲜度、指纹、回放报告和最新测试日志。

仍需收尾／继续推进：

1. 实现带迁移证据的旧源码契约升级，保留源码与旧新格式、记录实际验证；当前防护只拒绝已知错误契约，不能冒充迁移完成。
2. 若再改 Python 源码，先检查并等待活动任务完成、停服务，再编辑／构建／启动，遵守 source_guard。
3. 最新中英文 UI／API／导出已核验，临时 mysqlTab 已关闭、偏好已恢复中文；首次无存储仍默认英文。恢复后截图为 `workbench-restored-zh.png`。
4. 当前尚无正式“保留原冻结候选直接续跑／复判”入口；复制重试保留语料断点但重新生成目标候选。本次三个原候选复判是独立验收命令，不冒充前端已有此功能。
5. 后续继续余下 SQL，每批 10 题，再算法／DataFrame／Shell 与语言组合。第六批拟核验 1393/1407/1484/1517/1527/1581/1587/1633/1661/1667，尚未提交。未审查约束、未知 collation、精度／宽度推断、完整 pandas 和任意回调限制仍保留。

不要宣布全目标完成，亦无真实阻塞。进度来自真实运行和修复，不以模型全 AC 或 LC 一致率代替验收。
