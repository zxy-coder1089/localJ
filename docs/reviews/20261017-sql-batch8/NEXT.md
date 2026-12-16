# SQL 第八批（已启动）

## 最新状态：第八批有限范围已验收，完整目标仍未完成

- 最终机器验收 acceptance.json / acceptance.log 已通过，session63928已终态。82个SQL包、984条模型输入+61条额外审查输入，含公开示例1132条；43个原生MySQL门禁。运行证据126/23752组合，不等于全题库正确性证明。
- 最终全量 **414项通过**（regressions-final.log，session16087终态）、定向64项通过；78 SQL/20协议/39其他原生门禁统一重验全部通过（session9965终态），另4个迁移题门禁由真实修复任务通过。不要重启旧验证句柄。
- 服务已恢复，Go PID26544，build **0d8aafef4bcc10eca2979747682ca5393f6567cb3007b50af8174939ef08e952** 与磁盘一致。原Go38164及worker38712已停止。正式25文件和历史7148/70/43再次核对不变。
- 真实修复任务 **cefd3411a21d43fd839f0e4e986cbb24 completed**，终态 repair.json，观察session55291已结束。1934 AC18/18，3374 AC14/14，3451 AC14/14；3436真实WA13/14，保留误接纳.COM/末尾换行反例。q3451保留9条、一次test_inputs调用补3条，旧7条attempts原样保留，metadata完成数量12/无需resume。不要重复提交修复任务。
- 原源码不改复判：1934 AC18/18，3374 WA（公开例已错误全小写），3436 WA13/14，3451 AC14/14。报告 original-sources-rejudged.json；session57981已终态。12份冻结回放一致（71178终态），失效3374与原未完成3451单列排除。
- 最终有限独立审查10题：mismatches=0/unverified=0/missing=[]。边界记录55条，其中44条当前程序全通过、11条退役记录保留5个旧失败；session81963终态。
- 页面中文/英文scope、规则版本和官方来源、3374历史失效提醒已核验；真实页面导出 repair-ui-export.json 与API一致。截图 workbench-final-zh/en.png、historical-advisory-zh/en.png、workbench-catalog-final-zh.png。中文偏好恢复，代理临时页关闭。
- 阶段总结 ../../SQL八批82题进展与官方规则版本化修复-20261017.md。下一步继续剩余16道SQL，再推进算法/DataFrame/Shell与语言组合。原候选续跑前端、通用显式旧契约迁移入口、未覆盖数值/字符/长度范围仍待做。下方“进行中/未创建/尚未接入”等为历史过程记录，不代表当前状态。

- 已再次确认无活动任务，并停止 Go38164 / worker38712 后修改核心源码；**服务当前仍停止，待最终构建恢复**。不要启动旧构建。
- 已新增 lab/sql_review_batch8.py 与 data/reviewed_sql_batch8_references.json：4题独立约束／答案和12份实跑静态参考；sql_answers VERSION为 reviewed-sql-exact-rates-and-official-text-v4。已新增 data/statement_revisions.json，绑定3374/3451的原题面SHA与官方摘录，仅在基线匹配时替换指定规则；metadata未改，描述符与新任务冻结revision及profile，旧源契约需显式迁移。
- 修复工具 tools/repair_sql_batch8.py 已完成三题发布迁移和q3451断点迁移：1934保留12+审查5；3374保留12+审查1，更正3条答案（首次凭据 profile-migration.json）；3436保留12+审查1；3451保留9+审查1，仍需模型补3。最终绑定刷新见 profile-migration-final.json，原3条答案迁移记录保留在包内 reviewed_migration，未重写成零更正。
- 额外修复3374比较契约：题面未要求结果行排序，comparison.unordered_rows=True，新行置换回归确认同值乱序可接受、改错值仍拒绝。此前开始的重验/全量测试已明确停止，日志分别保留 *-before-table-order.*，不能算终态通过；验证进程旧锁已按确实终止的PID核验清理。
- 最终定向 **64项通过**，targeted-final.log。新的完整回归 **session16087** 正在执行，日志 regressions-final.log，预期414项，必须检查实际终态。不要重启这个活进程。
- 最终统一重验 **session9965** 正在执行，final_revalidate.py / final-revalidation.log：78个非迁移SQL包、20协议包、39个非迁移原生门禁；4个迁移题的门禁由迁移和真实修复任务覆盖。最终构建 **session89502** 正在执行，build-final.log；旧build session44424产物f75...已落后源码，不能使用。
- 下一步：检查89502构建完成、current_build_id一致后恢复8090；运行 start_repair.py **一次**，记录新repair_job_id（目前还未创建），让q3451正常补缺3条并执行4题原生门禁。等待9965/16087及修复任务终态，再做原源码复判、冻结回放、独立答案审查、中英文与导出、82题/43原生门禁的机器汇总。当前不应签发最终验收。

下文保留修复前诊断及来源记录；其中“尚未接入”“核心未改”等已被上方状态取代。

- 原任务 `ff364e4ea168450c824fb5eb0c08539d` 已 **failed**，90%，完整原始快照 original.json。8 题完成判定，q3421 为真实 WA；q3374 原生参考公开门禁失败，q3451 仅 9/12 条独立答案一致，二者未签发候选判定。不要重复提交原任务。
- 观察 session 34261、边界检查 37502/35722/5299、数值诊断 19256、拟发布参考 94763 均已终态。不要再等待旧句柄。
- **当前服务仍运行**，Go PID38164 / worker38712，build 8e24a3ab。16:34 检查活动任务为 0（修改前必须再查），正式／lab 核心源码尚未改。第七批72题是最后已验收基线；现磁盘新包尚未构成本批正确性验收。
- before/ 已保存 9 个原始 SQL 包、8 个对应新原生门禁及 q3451 原始 pending（9条输入），不要覆盖这些修复前快照。

### 已确认的问题与可直接复用的证明

1. q1934：旧 Python round(1/8,2)=0.12，精确 half-up 与原生为0.13；旧 Python 和 SQLite 对29/200均为0.14，精确与三种原生表达式为0.15。见 q1934-numeric-profiles.json、q1934-confirmed-findings.json。**不能机械地把 native AVG先截成4位再round**：q1934-native-intermediates.json 已实际证明51/101显示AVG为0.5050，但ROUND(AVG,2)原生为0.50；1/201显示0.0050，原生ROUND为0.00。新独立控制器用精确有理数half-up，新Python参考Decimal、SQLite整数计数、MySQL显式高精度DECIMAL，18条每语言均通过。
2. q3374：本地旧题面缺规则。已从官方 GraphQL只读查询当前题面，核对 questionFrontendId=3374（内部questionId=3711），原响应见 q3374-current-official-statement.json。当前规则：word按空格划分；非英文字母开头的整个词不改；只有“两个以上非空英文字母段用单个连字符连接”才逐段首字母大写；否则仅整个词首字母大写、其余英文字母小写。旧模型两个答案在3条旧生成输入上与当前规则冲突，原始结果保留。新独立核对已写入 audit_manual.py，旧“5条未核实”报告另存 manual-answer-audit-before-official-review.json。Python/SQLite/MySQL拟发布参考14条每语言通过。SQLite/MySQL用JSON拆词而非依赖有长度推断问题的递归CTE；当前拟参考 VARCHAR(1000)/GROUP_CONCAT需要明确最多1000字符每行、总字符预算范围，不能称全题面无限长度支持。
3. q3436：旧Python re.match接纳末尾换行；旧MySQL还接纳大写.COM，合法边界证明见 boundary-checks.json。新参考Python fullmatch、SQLite逐段字符检查、MySQL大小写敏感正则+精确后缀，14条每语言通过。当前官方响应已保存，但并未额外澄清非ASCII/空段；独立已审查范围须明确，不能擅自把模糊范围称为题面禁止。
4. q3451：旧SQLite答案只检前三段，漏掉末段999/01，导致多个合法反例被答案分歧拦截，最终只有9条通过。原pending与rejected证据保留。已查当前官方题面 q3451-current-official-statement.json，新增明确“each octet contains 1..3 digits”；旧输入族 a.b.c.d、空段、0001不是当前规则允许的生成输入，应显式迁移，不能再按旧模糊题面签发判定。9条已接收输入均在当前范围。新Python/SQLite/MySQL参考遍历所有段，11条每语言通过。

拟发布参考代码及门禁：**prepare_reviewed_references.py / proposed-reviewed-reference-gates.json / .log**。12份参考、171次输入执行全部通过，**尚未接入生产，也未发布新语料**。代码为按题面独立编写；社区页面只作线索，来源／版本哈希／许可证与未复用代码的记录在 reference-provenance.json。

### 下一步（未执行）

1. 再查无活动任务，停 Go服务及其worker，再改核心源码，遵守source_guard。
2. 将四题控制器/上述已实跑静态参考接入独立 lab，扩充 sql_answers.QIDS/MAX_ROWS/版本。q1934 用有理数控制器和三语言参考，q3374 用明确官方词规则；q3436 保留ASCII等范围限制；q3451 输入独立检查每段1..3数字、主键等，不能仅依赖模型validator。
3. 为q3374/q3451加入**lab内版本化官方规则更新**，不改metadata、正式判题器或旧任务。建议 lab/data/statement_revisions.json：绑定原本地题面SHA、旧摘录、新官方摘录、官方题号/slug/url/HTML SHA；description仅在基线匹配时替换指定规则，描述符增加仅这两题的revision证据。数据须纳入来源校验和source_guard。其他题描述符结构不可无故变化。
4. comparison新增q1934数值profile、q3374词规则profile、q3451输入规则profile；pipeline_jobs.review_source_contract 对旧profile要求显式迁移，保留原代码和译文，不把旧源契约直接当新答案依据。
5. 显式迁移 q1934/3374/3436 发布包：保留原模型输入；q3374按新官方依据重算3条答案，记录旧答案和规则引文；换经审查约束程序／静态参考，加合法边界并通过门禁。q3451 从保存的9条合法pending种新绑定断点，保留旧尝试，再由正常模型流程只补3条，不重新生成全部12条。不要绕过每轮3次调用、截断拒绝或门禁。
6. q3374旧cases SHA应加只读失效提醒；历史原始result不追写。原q1934/q3436旧12条答案目前独立核对都一致，不要虚构旧答案更改。
7. 四题改动完成后统一重验全部SQL/20协议/原生门禁，避免每个小补丁都反复作全量重验。先定向测试，再一次最终构建与全量回归。前端中英文说明新scope/revision；真实任务补位、原候选不改源码复判、冻结回放、导出、历史25及7148/70/43保护，最后签发第八批验收。

下方是本批启动时记录，不能再当作活动任务状态。

已创建并启动真实任务 `ff364e4ea168450c824fb5eb0c08539d`，句柄见 jobs.json，请用原 ID 查询，不重复提交。观察超时不代表任务结束；源码修改前须等活动任务终态，再停服务及其 worker，遵守 source_guard。第七批 acceptance.json 已通过，403 项最终完整回归、72/20/33 门禁和历史保护均有落盘证据。

完整目标保留：全部 2944 道题可生成，或从真实生成源码翻译，再独立本地判定；不删八语言、题库、前端、CRUD 和研究指标。不改正式 25 文件或历史 7148 / FP70 / FN43。

本批题号：1907、1934、1965、1978、2356、3220、3374、3421、3436、3451。start_batch.py 已完成首次提交；已有 jobs.json 时仅查询，不重复创建。audit_manual.py 已在候选产生前编写并通过 10 题公开示例校验，后续需实际检查生成包，不能把公开示例复现当作整题正确性证明。

## 已阅读题面的审查重点

- q1907：20000 与 50000 属于中档；缺失类别必须输出 0，全部三类仍需出现。
- q1934：无确认请求也输出 0；两位舍入与原生数值配置必须核对，不能依赖 Python 默认 round。
- q1965：缺失员工信息与表中 NULL 值应分别检查；排序必须按 employee_id 升序。
- q1978：salary 严格小于 30000；manager_id NULL 不是“经理离职”。
- q2356：按每个教师去重科目，不按部门计数；主键是 (subject_id, dept_id)。
- q3220：奇偶指交易金额 amount。公开示例中 id=1 的 amount=150 归入 even_sum，不能按交易编号误读。transaction_id / transactions_id 有题面拼写差异，保留原文依据。
- q3374：保留空格与格式，连字符两侧首字母大写。允许字符中还含反斜线、@、/、^、逗号，其他标点的词界语义需明确核验，不能擅自禁止题面允许的字符来通过门禁。
- q3421：比较同科目的首次和末次成绩，而非最大和最小值；至少两个日期，分数范围 0..100。
- q3436：恰好一个 @、结尾字面 .com、用户名只含字母数字下划线、域名只含字母；空段、大小写、非 ASCII 字母的范围须保留证据，不把默认数据库排序等同 LC。
- q3451：IPv4 越界、前导零、段数，保留单独的 0；按 invalid_count、ip 均降序。题面没有完整限定输入字符集，未核实的非数字／空段族不能悄悄当成非法生成输入抹去。

先保存真实任务终态，再独立检查输入与答案，检查合法边界及原生参考。真实模型错误保留 WA；参考／输入错误先保存证据再显式修复，不改历史结果凑 AC。
