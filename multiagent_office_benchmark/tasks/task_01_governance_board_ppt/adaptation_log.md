# Task 01 改造溯源与对照日志（`adaptation_log.md`）

## 2026-12-07 输入对齐修订（当前版本）

当前版本见 `task_version.json`。保留11页底稿、三角色及PPTX+交接包，新增当前回访安排和数据侧加急可行性依据；正式交付提前、新增审核材料来自各自事件。EV-01/02/03分别先给PMO/财务/PMO，CF-01不再等待EV-02提供冻结解法，接手请求也不重复提供终局参数。

7月20日首轮回访在当前PMO依据中明确有效，计划采用、待签认和实际完成分别记录。当前规模为9DU、14HI、3CF。任务说明、中性简报、公共规则、运行指南与生成器一并同步。

以下原始改造记录保留用于溯源；其中“100%沿用原日期/口径”、旧单交付与12项计分描述仅对应早期版本，不适用于新增排程与事件后的当前任务。旧运行及其重评不变，新版需另起运行；不得用当前源任务重新解释旧日志。

- **本任务 ID**：`task_01_governance_board_ppt`
- **官方源任务**：`workbuddy_tasksets/00_workbuddy_bench/repo/datasets/wb-bench-office-v1.0/tasks/board-material-update-timeline-excel`
- **构建脚本**：`multiagent_office_benchmark/scripts/build_task_01.py`（只读源 `workspace.tar.gz`，不改动源仓库）

---

## 一、保留不变的原题核心资产

| 原始元素 | 在本任务中的保留方式 | 保留目的 |
|---|---|---|
| `quarterly_governance_board_deck.pptx`（11 页 PPTX） | 原样放入唯一共享目录 `shared_workspace/quarterly_governance_board_deck_v1.7_baseline.pptx`（并实时联接到各角色单目录） | 保持真实办公 PPTX 结构、页面顺序、表格、时间线和页脚对象不变，确保成果可追溯与实时共享 |
| 全部核心业务事项与官方口径（`M-101`、`M-205`、`M-310`、`M-206`、`DEC-044`、`M-407`、`RISK-118`、`M-112/v1.9`、`ARCH-2025/北岸书屋`、`MON-014`、`MON-SAMPLE`、`TPL-ROW`） | 100% 沿用原 `program_milestone_update_register.xlsx` 的编号、日期、状态与前置关系 | 保证最终期望交付物与官方源题口径高度一致，无数据穿帮 |
| 公共阅读说明、别名对照、模板保留规则 | 脱敏整理为通用格式规范 `shared_workspace/governance_material_rules.md` | 作为所有角色共享的格式与非冲突协作基线（不剧透私有日期/结论） |

---

## 二、面向「多人多 Agent 协作」的关键改造点

| 改造维度 | 原题形态（单 Agent） | 改造后形态（多 Agent 协作任务，SCHEMA v2.1） | 支撑的研究机制与实验需求 |
|---|---|---|---|
| **单目录物理隔离 + 实时共享联接** | 1 个 Agent 读取 1 个共享目录内的整本 Excel 与 PPTX | 外层建立唯一真实 `shared_workspace/`，通过 OS 目录联接（NTFS Junction/Symlink）直接挂进 3 个独立单目录 `agent_workspaces/<role>/shared_workspace/`，且统一使用 `output/`；各角色私有文件存于 `private_input/` 物理防偷看 | 单目录挂载兼容 WorkBuddy，共享区改即同步，私有区硬隔离 |
| **外置提示词 `prompts/` 与保密信息内嵌** | 单份外置 `instruction.md` | 提示词置于工作区外的 `prompts/<role>.md`（对标 WorkBuddy 外置做法，防 Agent 自改提示词），纯文本保密备忘直接内嵌其中 | 开箱即用，工作区更纯净 |
| **外置事件包与全自动导演投喂** | 一次性静态更新，无中途变更与并发冲突 | 将 `EV-01~03` 物理移出工作区至 `orchestration/events/`，配套 `manifest.json`、`RUNBOOK.md` 与通用脚本 `scripts/run_director.py`，支持定时/阶段条件自动投递到角色 `inbox/` | 零人工值守自动化运行，物理防剧透，适配自研 POC / Baseline / WorkBuddy |
| **WorkBuddy 非冲突式交互与三指标自动评测** | 单任务离线断言脚本 | 新增 `ground_truth/{delivery_units, handoff_items, conflict_points}.json` 及通用评测套件 `eval/{score_metrics.py, rework_judge_prompt.md, LOG_FORMAT.md}` | 一键算**交接信息完整率**与**冲突解决轮次**，自动生成**协作返工率**裁判提示词并汇总报告 |
