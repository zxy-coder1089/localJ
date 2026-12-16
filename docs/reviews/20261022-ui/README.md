# 结果区域样式更新（2026-10-22）

发布：`results-style-20261022-v1`。线上入口：http://119.29.239.29:9091/lab 。

将原来的大块指标背景、固定宽间距和横排候选卡片，调整为紧凑指标卡、独立矩阵面板及候选验证表格。增加窄屏布局、缺少判定时的中性状态，以及矩阵原生按钮的键盘操作。

源码：

- `local/dashboard/packages/web/src/components/LabResultOverview.vue`
- `local/dashboard/packages/web/src/views/LabView.vue`
- `local/dashboard/packages/web/src/i18n-extra-en.json`

保留原指标及候选 `verdict` 字段；候选表明确标注分离验证的输入数量，不将其与完整语料通过率混为一项。本次未变更后台、判题配置、数据库或历史判定。

验证：`npm run build`（含 Vue/TypeScript 检查）通过；使用已有 q2302 / qwen-plus / Python3 任务检查英文、中文、390px 窄屏及矩阵 Enter 打开逐输入对比。未新增评测或调用模型。`result-overview-en.png` 为发布后的线上截图。

服务器静态目录：`/opt/mcibench-demo/wb/web`。先验证文件摘要、备份并上传新资源，再原子替换 `index.html`，保留旧哈希资源，未重启后台。线上首页、JS/CSS、发布清单及健康接口复核通过。

备份：`/opt/mcibench-demo/wb/ui-backups/before-results-style-20261022-v1`。如需回退，可将其中的 `index.html` 原子恢复到静态目录；旧资源仍在。发布清单为线上 `/ui-release.json`，本次首页 SHA256：`69456fe7b1afc1f0857ca19e93fe630bf6aa62c8dadd328c726031e1454b96b7`。

后续修改请以以上 Vue 源码为准；`toolDemo/workbench/web` 是较旧的独立静态副本，本次未用它覆盖线上内容。
