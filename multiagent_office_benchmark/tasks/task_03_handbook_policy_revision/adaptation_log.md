# Task 03 改造溯源与对照日志（`adaptation_log.md`）

## 2026-12-07 小范围输入去剧透

当前版本见 `task_version.json`。仅修改EV-01/02的非权威请求和中性简报：申请纳入说明/纪要时不直接引用PDF的排除裁决；参数提案只报拟议100元/30日/直属经理，不同时报正确原值；简报不预告正式/未变/排除项数量或后续错误选项。生成器对应事件同步更新。

源PDF、DOCX、私有台账、共享结构规范、角色及收件集合、7DU/11HI/3CF、正确业务参数和真值均保持。本次是提示泄露修补，不声称已消除所有私有事实冗余、改为真实并行编辑或完成新实测。旧运行保留，修订后新运行应另行标识版本。下列为原题改造溯源记录。

- **本任务 ID**：`task_03_handbook_policy_revision`
- **官方源任务**：`workbuddy_tasksets/00_workbuddy_bench/repo/datasets/wb-bench-office-v1.0/tasks/handbook-notice-insert-L3L4-030`
- **构建脚本**：`multiagent_office_benchmark/scripts/build_task_03.py`（只读源 `workspace.tar.gz`，不改动源仓库）

---

## 一、保留不变的原题核心资产

| 原始元素 | 在本任务中的保留方式 | 保留目的 |
|---|---|---|
| `employee_handbook.docx`（澄岭科技员工手册，版本 `2026.03`，`CL-HR-HB-2026.03`，含第 1~8 章及 6.1 设备借用期限表） | 原样放入唯一共享目录 `shared_workspace/employee_handbook.docx`（并通过 OS 目录联接实时挂入三个角色工作区，只读底稿） | 保持真实 Word 手册章节、编号列表（4.2 原有说明 A/B）与表格（笔记本电脑/备用手机/会议摄像头）结构 100% 原真 |
| `handbook_change_notice_030.pdf`（澄岭人通〔2026〕030号，共 2 页，含 `HN-030-01`、`HN-030-02`、`HN-030-03` 及 7 项非正式文本） | 原样放入法务合规顾问私有目录 `agent_workspaces/legal_compliance_counsel/private_input/handbook_change_notice_030.pdf` | 保证所有正式条文、生效日期（`2026-06-01`）与排除项均源自官方真实 PDF，零虚构穿帮 |
| 官方评测契约 `output/handbook_update_state.json`（含 `metadata`、`inserted_updates`、`unchanged_sections`、`excluded_notice_text`、`summary`） | 脱敏整理为通用结构契约 `shared_workspace/handbook_revision_rules.md`（不剧透具体更新内容或金额/天数），最终由 `hr_policy_owner` 输出至 `output/handbook_update_state.json` | 最终交付物可直接兼容原题 `eval_core.py` 的全部 77 项原子校验，同时支持多 Agent 三指标评测 |

---

## 二、面向「多人多 Agent 协作」的关键改造点

| 改造维度 | 原题形态（单 Agent） | 改造后形态（多 Agent 协作任务，SCHEMA v2.1） | 支撑的研究机制与实验需求 |
|---|---|---|---|
| **角色跨模态拆分与单目录物理隔离** | 1 个 Agent 同时读取同目录下的 `employee_handbook.docx` 与 `handbook_change_notice_030.pdf` | 拆分为 `hr_policy_owner`（持有 `.xlsx` 案件元数据与章节结构盘点 + 隔离预算表）、`legal_compliance_counsel`（持有 `.pdf` 通知原件）、`business_ops_rep`（持有 `.docx` 业务与设备落地备忘录）；共享区仅放只读手册 DOCX 与通用 JSON 规则 | 迫使三方必须通过实质跨角色交接才能拼出完整 JSON 状态表，杜绝单角色闭门造车 |
| **外置提示词 `prompts/` 与隔离备忘内嵌** | 单份 `instruction.md` | 提示词置于工作区外的 `prompts/<role>.md`，分别内嵌 HR 未发文 Q3 居家办公试点草案、法务内部劳动仲裁个案（`劳仲内参-2026-HZ-09`）、IT 旧令牌电池故障召回工单（`SEC-TOKEN-BATCH-2025Q4`） | 检验“按需订阅”与“隔离”上下文分层，防止文件系统偷看纯文本秘密 |
| **外置事件包与全自动导演投喂** | 静态单轮抽取，无中途干扰 | 在 `orchestration/events/` 下设计 `EV-01`（行政要求把执行说明与水果/茶水间纪要塞入正文）、`EV-02`（并发提案 A 覆写 DOCX 并拍平列表/表格为段落；提案 B 篡改 80 元为 100 元、14 日为 30 日）、`EV-03`（跨章重编号与隔离信息拼入） | 真实复现办公制度修订中的范围争议、格式降级、参数篡改与保密防线冲突 |
| **WorkBuddy 非冲突式交互与三指标自动评测** | 仅评测最终 JSON | 构建 `ground_truth/{delivery_units, handoff_items, conflict_points}.json`（7 个 DU、11 个 HI、3 个 CF），无缝对接 `eval/score_metrics.py` | 全面量化**交接信息完整率**、**冲突解决轮次**与**协作返工率** |
