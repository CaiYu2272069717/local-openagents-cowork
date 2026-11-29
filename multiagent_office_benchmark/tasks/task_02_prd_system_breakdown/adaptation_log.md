# Task 02 改造溯源与对照日志（`adaptation_log.md`）

- **本任务 ID**：`task_02_prd_system_breakdown`
- **官方源任务**：`workbuddy_tasksets/00_workbuddy_bench/repo/datasets/wb-bench-office-v1.0/tasks/prd-system-design-task-breakdown`
- **构建脚本**：`multiagent_office_benchmark/scripts/build_task_02.py`（只读源 `workspace.tar.gz`，不改动源仓库）

## 一、保留不变的原题核心资产
- 100% 保留官方源文档 `prd_community_ops_console.md` 与 `system_design_community_ops_console.md` 的全部真实业务需求、模块、API、事件、数据对象、状态流、依赖边、迁移/错误/可观测/测试/冲突/歧义/排除项锚点（`FR-*`、`NFR-*`、`BC-*`、`M-*`、`RISK-*`、`OQ-*`、`OS-*`、`DEP-*`、`MIG-*`、`OBS-*`、`ERR-*`、`TEST-*`、`CONFLICT-*`、`AMBIG-*`）。
- 保留最终交付物形式 `output/implementation_task_breakdown.md` 及其 6 大核心章节、9 列任务表和纯文本 Mermaid 要求。

## 二、面向「多人多 Agent 协作」的关键改造点
1. **双文档物理拆分为三角色**：`product_manager` 持有 PRD，`system_architect` 持有系统设计，新增 `qa_release_lead` 持有基于源文档真实 `TEST-*`/`OBS-*`/`NFR-*` 整理的真实 `.xlsx` 验收门禁表（外加隔离 Sheet）；三方共享唯一实时联接的 `shared_workspace/`（骨架模板 + 反剧透通用规范）。
2. **三类上下文与保密边界**：在各自外置提示词 `prompts/<role>.md` 中内嵌纯文本商业化预研/压测凭证隔离备忘，在 QA Excel 中设置隔离 Sheet，形成完整隔离防线。
3. **动态语义冲突与自动评测**：外置 `orchestration/events/EV-01..03` 紧扣原文档自带的 `CONFLICT-01..03`、`OQ-01..02`、`OS-01..04` 与 `DEP-04` 设计 3 组冲突，并配套 `DU-01..07`、`HI-01..11`、`CF-01..03` 对接 `eval/score_metrics.py`。
