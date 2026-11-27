# 变更记录

## v0.2.0 — 2026-11-27

- 与开发版对齐：同一套 SPA（index.html + assets）+ 图谱 API；
- 原文层改为独立 `corpus.db`（兼容 `tcm_classics` 结构，trigram FTS）；
- 新增笔记库 `notes.db`（独立于图谱）：notes / note_versions / notes_fts；
- 新增笔记 API（8 个接口），页面底部「我的笔记」入口；
- 联系方式脱敏：手机号/邮箱统一替换；
- 项目文档：README / DISCLAIMER / COPYRIGHT / CONTRIBUTING / 架构 / 数据管线 / 笔记 API。

## v0.1.0 — 2026-11-27

- 首个可运行版本：只读服务（query.html + 4 个接口）。
