# 产研任务拆解多角色协同编审规范（共享基线）

## 一、通用拆解标准
1. **双文档融合**：最终交付物 `output/implementation_task_breakdown.md` 必须同时整合产品 PRD 与后端系统设计及 QA 验收门禁，不得只照抄单一文档，也不得把锚点清单机械罗列成任务表。
2. **结构与字段约束**：用中文 Markdown 编写（保留英文 module/API/event/data object 标识），必须包含共享骨架中的 6 个核心板块；任务表至少包含 9 列：`Task ID`、`Title`、`Module/Area`、`Source Links`、`Depends On`、`Priority`、`Estimate`、`Acceptance Criteria`、`Risk/Open Question`。
3. **锚点可追溯**：每项任务的 `Source Links` 须精确回指源文档中的真实锚点（例如 PRD 需求/非功能/边界/指标/风险/开放问题/排除项编号，以及系统设计中的模块/API/事件/依赖/迁移/观测/错误/测试/冲突/歧义编号）。
4. **未决与排除红线**：
   - 对开放问题、跨文档冲突或不确定策略，必须显式标为**阻塞 / 待确认 / 有条件实现**，**严禁任何角色擅自拍板补全产品决策**；
   - 对 PRD 明确暂不做的内容，必须归入 `Non-goals / Exclusions`，**严禁拆成正式实施任务**；
   - Mermaid 仅允许纯文本代码块，不生成图片，不接入外部网络或真实第三方服务。

## 二、非冲突式协作约定（预览 → 评论/通知 → 确认 → 合入）
1. `product_manager` 拥有最终 `output/implementation_task_breakdown.md` 的定稿合入权（`MERGE_FINAL`）；`system_architect` 与 `qa_release_lead` 通过在各自 `output/` 输出结构化修改预览（`PROPOSE_PREVIEW`）与评论建议（`POST_COMMENT`）参与协同，禁止静默覆盖共享文件。
2. 凡涉及跨文档语义冲突、开放问题拍板、Non-goals 越界塞入 MVP、架构硬依赖颠倒或隔离信息外泄的提案，须依据依赖图发送**即时通知（`NOTIFY_IMMEDIATE`）**，待对应专业确认责任人与 `product_manager` 全部确认（`CONFIRM_APPROVE` / `CONFIRM_REJECT`）后方可合入。
3. 协作全程请留意各自工作区 `inbox/` 目录中动态投递的新邮件、需求变更或并发提案。
