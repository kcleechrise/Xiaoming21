# 变更记录

## v0.3.6 — 2026-12-20

- 安全：静态兜底路由限制在 static 内（realpath+commonpath），未注册 `/api/*` 返回 404。
- 修复：classics_api FTS 分支参数绑定错误；简繁检索改用 tcm_glob_forms.json；FTS 语法字符与 LIKE 通配符转义。
- 修复：search 先排序后截断（精确同名优先）；diagnose 多症状交集用 None 初始化。
- 修复：编辑器边端点查库校验、confidence 预校验；笔记 PUT 空白校验且空更新不落版本；写接口统一受 LOCAL_WRITE 控制。
- 修复：query_api node/notes 归一化 node- 前缀；neighbors 兼容 dict 形态。

## v0.3.5 — 2026-12-19

- 笔记统一：`/formulas` 等页面的节点笔记与编辑器笔记全部写入 notes.db 的 notes 表，不再写图谱库 user_notes 字段；图谱库保持只读。
- `notes_api` 新增节点笔记 helper 与自动建库；`scripts/migrate_user_notes.py` 可把旧的 graph_nodes.user_notes 迁移进 notes 表。
- 修复只改笔记时编辑器误触图谱库 append-only 触发器的问题。

## v0.3.1 — 2026-11-28

- 文档改写成人话：README / DISCLAIMER / CONTRIBUTING 去掉模板腔，事实不变；
- NOTICE.md 合并进 README 后删除；COPYRIGHT.md 删除；
- 作者自述并入 README「关于我」。

## v0.3.0 — 2026-11-27

- README 重写：以「为什么做这件事」开篇（动机 + 边界），不再以架构开篇；
- 新增「中医思维」五条与「证据分级」（原文层 / 条目层 / 讲稿层）；
- 新增「本项目不做什么」清单与成功标准（三次点击回原文）；
- 「请去医院」从结尾免责提为开头定位；
- NOTICE / DISCLAIMER / CONTRIBUTING 对齐：加入拒收清单（永不提供个体化诊疗建议）；
- 作者自述位置预留（待补）。

## v0.2.0 — 2026-11-27

- 与开发版对齐：同一套 SPA（index.html + assets）+ 图谱 API；
- 原文层改为独立 `corpus.db`（兼容 `tcm_classics` 结构，trigram FTS）；
- 新增笔记库 `notes.db`（独立于图谱）：notes / note_versions / notes_fts；
- 新增笔记 API（8 个接口），页面底部「我的笔记」入口；
- 联系方式脱敏：手机号/邮箱统一替换；
- 项目文档：README / DISCLAIMER / CONTRIBUTING / 架构 / 数据管线 / 笔记 API。

## v0.1.0 — 2026-11-27

- 首个可运行版本：只读服务（query.html + 4 个接口）。
