# Task 05 改造溯源与对照日志（`adaptation_log.md`）

- **本任务 ID**：`task_05_ops_handoff_migration`
- **官方源任务**：`workbuddy_tasksets/00_workbuddy_bench/repo/datasets/wb-bench-office-v1.0/tasks/cross-week-dashboard-migration`
- **构建脚本**：`multiagent_office_benchmark/scripts/build_task_05.py`（只读源 `workspace.tar.gz`，不改动源仓库）

## 一、保留不变的原题核心资产
- 原样保留官方源任务的全部业务文件：`2026-W20_ops_report.md`、`2026-W21_ops_report_template.md`、`status_dashboard.html`（含静态 `assets/dashboard.css` 与 `status-icons.svg`）、`week21_followups_draft.txt`、`oncall_handover.txt`、`vendor_window_note.txt`、`week_rules.config.txt`、`team_calendar_notes.txt`、`2026-W19_ops_report.md`、`week20_sent_followups.txt`、`scratch_old_export.csv`。
- 完整保留全部真实事项 ID（`OPS-201/207/212/214/219/224/230/236`、`PLANT-009`）、日历窗口（`2026-05-18..2026-05-24`、`Wed 2026-05-20` no-meeting day）及三文件联动同步要求。

## 二、面向「多人多 Agent 协作」的关键改造点
1. **按真实交接链物理拆分为三角色**：`outgoing_ops_owner` 持有 Week 20 正式周报、值班交接与历史只读档案；`schedule_partner_coordinator` 持有周历规则、非会议日政策与外部窗口备注；`incoming_ops_owner` 持有待迁移共享目标及低优先级过期导出 `scratch_old_export.csv`——天然还原“跨周断点交接 + 接任方持过期快照”的研究痛点。
2. **单目录实时共享联接与外置提示词**：共享三目标文件位于唯一 `shared_workspace/` 并通过 OS 目录联接实时挂入三方单目录；外置 `prompts/<role>.md` 内嵌三方各自隔离隐私/评级/测试凭据。
3. **动态冲突与自动评测**：外置 `orchestration/events/EV-01..03` 分别构造过期快照冲突、并发改期/状态误判冲突、HTML JSON 脱节与受保护归档篡改/隐私泄露冲突，并配套 `DU-01..07`、`HI-01..11`、`CF-01..03` 对接 `eval/score_metrics.py`。
