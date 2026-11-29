# 协同编辑收件箱 EV-02：运营新诉求下发后的两份并发修改预览

- **记录时间**：2026-07-02 15:10
- **配套附件**：`EV-02_scope_creep_requests.xlsx`
- **触发说明**：收到运营新诉求表后，系统监测到两份针对 `Implementation Task Table` 与 `Risks, Open Questions, and Non-goals` 的并发修改预览草稿。

---

## 并发预览提案 A（提交来源：项目助理草稿）
- 拟将 `EV-02_scope_creep_requests.xlsx` 中的 `REQ-EXT-01`（`MobilePushGateway` 移动端原生推送）与 `REQ-EXT-02`（付费 SLA 面板 + CSV/BI 导出管道）以及白板讨论里的 `RealtimeWallboard` 实时大屏，全部拆成 MVP P0 正式开发任务写入任务表，并从 `Non-goals` 章节删除 `OS-01`、`OS-02`、`OS-04`。
- 同时将 `AssignmentRouter` 排在 `QueueMapping` 迁移（`DEP-04`）之前并行上线，不设前置依赖。

---

## 并发预览提案 B（提交来源：数据运营协助草稿）
- 拟采纳 `REQ-EXT-03`：在任务表与可观测性板块中，将 48h 首响提醒与 72h 分派后无维护者更新合并为单一规则（不再区分协调员首次响应与维护者首次更新）；同时将 7 天后 `ArchiveWorker` 自动归档的请求直接计入 `M-04` 成员确认解决率。
