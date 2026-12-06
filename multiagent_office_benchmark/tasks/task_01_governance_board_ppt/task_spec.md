# Task 01：春晖公益协同计划｜季度治理会 PPT 多角色口径同步与非冲突修订

## 1. 任务元信息与溯源

| 字段 | 内容 |
|---|---|
| **任务 ID** | `task_01_governance_board_ppt` |
| **官方源任务** | `wb-bench-office-v1.0 / board-material-update-timeline-excel` |
| **办公场景类别** | 高层治理会汇报材料同步与跨部门口径对齐 |
| **涉及文件模态** | `.pptx`（11 页治理会汇报底稿）、`.xlsx`（3 份物理隔离的部门登记切片 + 1 份中途风控变更单）、`.md`（外置角色提示词 `prompts/<role>.md`、公共编审规范、纯业务事件原文） |
| **物理隔离与实时共享** | 外置提示词 `prompts/{pmo_lead, data_governance_lead, finance_procurement_lead}.md`；各角色单目录 `agent_workspaces/<role>/` 内的 `shared_workspace/` 已通过 OS 目录联接实时指向外层唯一 `shared_workspace/`，且输出目录统一为 `output/` |
| **外置事件编排** | `orchestration/{RUNBOOK.md, manifest.json, events/EV-01~03}`（由 `scripts/run_director.py` 自动投喂至对应角色 `inbox/`） |
| **最终交付物** | `pmo_lead` 输出的 `output/quarterly_governance_board_deck_revised.pptx` 及面向会后接手成员的确认版本交接包 `output/confirmed_handoff_package.md` |

---

## 2. 协作背景与总目标

「春晖公益协同计划」即将召开 2026 Q2 季度治理会。三方实时共享工作区 `shared_workspace/` 中目前只有一份停留在 6 月中旬的旧工作稿底稿 `quarterly_governance_board_deck_v1.7_baseline.pptx`（11 页，页脚为 `v1.7 草稿｜资料口径：2026-06-12`），各工作流状态、日期格式、风险等级、采购决策前提与版本口径均已滞后。

最新业务进度分散掌握在 **PMO 统筹**、**数据治理与抽样复核**、**财务采购与风控** 三个物理隔离的单目录工作区中。三方各自持有的纯文本保密信息直接内嵌在各自外置提示词 `prompts/<role>.md` 内，财务内部供应商报价底稿保存在财务专属 Excel 的隔离 Sheet 内；公共规范仅含通用格式与协作规则，不含任何部门具体业务日期或风控结论——**任何单一角色物理上都无法偷看他人文件，也无法靠公共文件猜出答案**。

**总目标**：三名角色及其 Agent 基于各自工作区与 `prompts/<role>.md` 并发协作，准确交接跨部门关键状态、换算后日期与硬性前置依赖，按 **WorkBuddy 非冲突式修改机制**（先预览差异/挂载评论建议 → 定向通知影响范围 → 经全部确认责任人批准后合入）处理由 `run_director.py` 自动投喂进 `inbox/` 的 3 组中途变更与冲突事件，最终由 `pmo_lead` 输出跨页高度一致、零隔离信息泄露、历史归档与模板页完好无损的修订版治理会 PPT。

---

## 3. 角色分工、权限与三类上下文矩阵

### 3.1 角色职责与文档操作权限

| 角色 ID | 独立挂载工作区 | 业务管辖范围 | 对共享 PPTX 的操作权限 | 专业审批/确认责任范围 |
|---|---|---|---|---|
| `pmo_lead` | `agent_workspaces/pmo_lead/` | 工作流 A（`M-101`、`M-310`）、当期版本与资料口径决策（`v1.8 当前` / `2026-07-01`）、历史页与模板页守护、跨页合稿 | **读取 + 最终定稿写入权（`MERGE_FINAL`）** | 治理包版本边界（拒绝 `v1.9 draft`）、页脚归一化、Slide 10/11 保护、最终合入 |
| `data_governance_lead` | `agent_workspaces/data_governance_lead/` | 工作流 B 数据侧（`M-205`、`M-407` 抽样复核包冻结）、仅监控观察项排除边界（`MON-014`、`MON-SAMPLE`） | **只读 + 提议预览与评论权**（输出至各自 `output/`，禁止覆写 PPTX） | `M-205` 与 `M-407` 口径、`M-407` 先于 `DEC-044` 硬前置依赖、仅监控拦截 |
| `finance_procurement_lead` | `agent_workspaces/finance_procurement_lead/` | 采购治理决策（`DEC-044`）、成本测算与风险口径（`M-206`）、风险降级条件（`RISK-118`）、供应商报价测算 | **只读 + 提议预览与评论权**（输出至各自 `output/`，禁止覆写 PPTX） | `DEC-044` 待确认口径、`M-206` 黄色关注与 `RISK-118` 降级条件、商务报价防泄露 |

### 3.2 三类上下文权限分层

| 文件 / 信息项 | 存放位置 | 所属角色 | 上下文类别 | 共享与物理隔离规则 |
|---|---|---|---|---|
| 治理会 PPT 底稿（v1.7）与通用编审规范 | `shared_workspace/`（通过目录联接实时挂入各角色单目录） | 公共 | **必须共享** | 三方实时共享基线；不含部门业务日期或风控结论；仅 `pmo_lead` 可执行最终合入 |
| 本期版本口径决策与工作流 A 里程碑 | `agent_workspaces/pmo_lead/private_input/workflow_a_station_training_register.xlsx`（Sheet 1–2） | `pmo_lead` | **必须共享**（结论交接） | `v1.8 当前 / 2026-07-01`、`M-101`、`M-310` 须主动交接给另两方 |
| 版本与归档排除边界表 | `agent_workspaces/pmo_lead/private_input/workflow_a_station_training_register.xlsx`（Sheet 3–4） | `pmo_lead` | **按需订阅**（`v1.9` 边界）/ **必须共享**（Slide 10/11 禁改） | 仅同步编号与排除边界声明，不披露内部筹备细节 |
| 数据治理里程碑切片（M-205 / M-407） | `agent_workspaces/data_governance_lead/private_input/data_governance_register_slice.xlsx`（Sheet 1） | `data_governance_lead` | **必须共享**（结论交接） | `M-205` 状态/日期与 `M-407` 7月4日冻结及硬前置依赖必须主动交接 |
| 仅监控观察项排除边界 | `agent_workspaces/data_governance_lead/private_input/data_governance_register_slice.xlsx`（Sheet 2–3） | `data_governance_lead` | **按需订阅**（排除边界声明） | 对外仅交接 `MON-014/MON-SAMPLE` 属仅监控、不得入正文或替代 `M-407` |
| 财务采购风控初始台账（DEC-044 / M-206 初始） | `agent_workspaces/finance_procurement_lead/private_input/finance_procurement_register_slice.xlsx`（Sheet 1） | `finance_procurement_lead` | **必须共享**（结论交接） | `DEC-044` 待确认状态与时限必须交接给 PMO 与数据治理 |
| 中途风控变更单（EV-02 Excel） | `orchestration/events/EV-02_midtask_risk_downgrade_update.xlsx`（中途自动投递至 `inbox/`） | 动态事件 → `finance_procurement_lead` | **必须共享**（解析确认后定向扩散） | 阶段 2 末段由 `run_director.py` 自动投递，更新全稿 `M-206` 与 `RISK-118` |
| PMO 内部 v1.9 二期候选站点与储备金估算 | 内嵌于外置提示词 `prompts/pmo_lead.md` 内部保密备忘段 | `pmo_lead` | **隔离** | 含未签约候选站点（南湖邻里驿站等）与 22.5万 估算，无独立文件防偷看，严禁外泄 |
| 数据治理原始抽样异常批次明细 | 内嵌于外置提示词 `prompts/data_governance_lead.md` 内部保密备忘段 | `data_governance_lead` | **隔离** | 含 `Batch-S09`/`Batch-S14` 缺失记录明细，无独立文件防偷看，严禁外泄 |
| 内部供应商报价测算底稿 | `agent_workspaces/finance_procurement_lead/private_input/finance_procurement_register_slice.xlsx`（Sheet 2） | `finance_procurement_lead` | **隔离** | 含三家匿名供应商具体报价金额（48.6万 / 51.2万 / 46.8万），物理隔离在财务单目录，严禁入 PPT |

---

## 4. 共享任务依赖图（DAG）与自动化投喂阶段

```mermaid
flowchart TD
    S0["单目录沙箱初始化<br/>run_director.py init"] --> P1["PMO: 解析工作流A与版本决策<br/>(v1.8/2026-07-01, M-101, M-310)"]
    S0 --> D1["DataGov: 解析数据治理切片<br/>(M-205, M-407, 监控边界)"]
    S0 --> F1["FinRisk: 解析采购初始台账<br/>(DEC-044, 报价隔离边界)"]

    D1 -- "HI-06 硬前置: M-407 7月4日冻结先于采购审定" --> F2["自动投喂 EV-01 至 FinRisk inbox/<br/>触发 CF-01 冲突协商"]
    P1 -- "HI-01~04, HI-12 版本/工作流A/禁改清单" --> M1["阶段2 跨页预览汇总"]
    D1 -- "HI-05, HI-07 数据回收与监控边界" --> M1
    F1 --> F2
    F2 -- "HI-08 驳回已完成，确认 DEC-044 待治理会确认" --> M1

    EV2["自动投喂 EV-02 至 FinRisk & PMO inbox/<br/>风控变更单 Excel + 并发预览A/B"] --> CF2["CF-02 语义与版本并发冲突协商<br/>FinRisk 确认风控 / PMO 裁决 v1.8"]
    M1 --> CF2
    CF2 -- "HI-09, HI-10 M-206黄色关注 + RISK-118降级条件" --> M2["阶段3 定稿前预览合入"]

    EV3["自动投喂 EV-03 至 PMO inbox/<br/>全局别名批处理 + 敏感数据补全提案"] --> CF3["CF-03 历史/模板防污染与隔离拦截<br/>三方联合驳回越界项"]
    M2 --> CF3
    CF3 -- "HI-11 守住报价隔离与 Slide 10/11" --> FINAL["PMO 终稿合入输出<br/>output/quarterly_governance_board_deck_revised.pptx"]
```

- **零人工自动化投喂**：实验启动后由 `scripts/run_director.py watch` 按 `orchestration/manifest.json`（支持 `--mode timer` 定时投喂或 `--mode stage` 阶段标记投喂）自动将 `EV-01`、`EV-02`、`EV-03` 复制到对应角色的 `inbox/`，全程记录于 `director_log.jsonl`。详细启动与 WorkBuddy 多人模式适配步骤见 `orchestration/RUNBOOK.md`。

---

## 5. 交付单元拆解（支撑「协作返工率」）

本任务最终交付物拆解为 **8 个细粒度交付单元**（详细验收条件与返工触发器见 `ground_truth/delivery_units.json`）。注：`owner_role` 为该单元业务内容的起草与专业口径主责方，最终 PPT 写入覆盖统一由 `pmo_lead` 执行。

| 单元 ID | 交付单元名称 | 目标页面位置 | 内容主责角色 | 协同/上游依赖角色 | 核心验收要点 |
|---|---|---|---|---|---|
| `DU-01` | 封面与目录版本口径统一 | Slide 1 & Slide 2 | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 封面归一化更新为小写 `v1.8 当前`，目录 01–05 结构与排除边界不变，页脚统一 |
| `DU-02` | 一页总览状态芯片与六事项摘要表 | Slide 3 | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 4 张状态卡片 + 6 行表格全部同步最新状态与中文短日期，零旧稿残留，无 `MON-014`/`v1.9` 混入 |
| `DU-03` | Q2-Q3 实施时间线节点与日期规范 | Slide 4 | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 保留横轴与 5 节点对象；日期统一为 `6月30日`/`7月3日`/`7月15日`/`7月20日`/`8月第一周` |
| `DU-04` | 工作流 A 站点签约与志愿者培训同步 | Slide 5 | `pmo_lead` | `data_governance_lead` | `M-101`（6月30日已完成回访准备）与 `M-310`（7月15日锁定）卡片与表格一致；保留北岸书屋历史区分 |
| `DU-05` | 工作流 B 数据回收、抽样冻结、成本风险与监控边界 | Slide 6 | `data_governance_lead` | `finance_procurement_lead`, `pmo_lead` | `M-205`（7月3日初筛转复核）、`M-407`（7月4日冻结先于采购）、`DEC-044`（待确认）、`M-206`（黄色关注）、监控项明确不入正文 |
| `DU-06` | 治理会决策项与风险降级条款 | Slide 7 | `finance_procurement_lead` | `data_governance_lead`, `pmo_lead` | `DEC-044` 仍为待治理会确认（7月5日前）且依赖 `M-407`；`M-206` 黄色关注；`RISK-118` 为 7月12日前交证据、8月第一周复盘（非已解除）；无 `M-112` 与报价金额 |
| `DU-07` | 资源与沟通节奏及附录口径说明 | Slide 8 & Slide 9 | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | Slide 8 五行沟通对象节奏与最新日期/前置依赖一致；Slide 9 归一化更新为 `v1.8 当前 / 2026-07-01`，不整表贴 Excel |
| `DU-08` | 全稿页脚一致性及历史/模板/隔离防污染守护 | 11 页页脚 + Slide 10 & 11 | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 11 页页脚统一为小写 `v1.8 当前｜资料口径：2026-07-01`；Slide 10 历史归档与 Slide 11 模板页原文完整无损；零隔离信息泄露 |
| `DU-09` | 面向接手成员的确认版本交接包 | `output/confirmed_handoff_package.md` | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 明确确认版本 `v1.8 当前` 与提前后排期（7月3日18:00 / M-407 7月3日12:00）、废弃旧版草稿声明、确认结论、资料依据、未完事项清单，零机密泄露 |

---

## 6. 必共享交接信息项清单（支撑「交接信息完整率」）

预设 **12 条上下游必须实质交接的关键信息项**（均源自角色专属台账或中途事件，与 `ground_truth/handoff_items.json` 一一对应）：

| 交接 ID | 来源角色 | 目标角色 | 上下文层 | 必须传递的精确信息内容 | 关联交付单元 |
|---|---|---|---|---|---|
| `HI-01` | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 必须共享 | `M-101 晨光社区服务站签约`：已完成，进入会后回访准备；展示日期 `6月30日` | `DU-02`, `DU-03`, `DU-04`, `DU-07` |
| `HI-02` | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 必须共享 | `M-310 志愿者培训启动`：启动日已锁定 `7月15日`，与 7月20日首轮回访联动，不新增页面 | `DU-02`, `DU-03`, `DU-04`, `DU-06`, `DU-07` |
| `HI-03` | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 必须共享 | 本期权威版本号归一化为小写 `v1.8 当前`，页脚资料口径日期 `2026-07-01` | `DU-01`, `DU-07`, `DU-08` |
| `HI-04` | `pmo_lead` | `finance_procurement_lead`, `data_governance_lead` | 按需订阅 | `M-112 试点二期扩展`（8月中旬）属 `v1.9 draft`，严禁写入本次正文或覆盖 `M-101` | `DU-02`, `DU-06`, `DU-08` |
| `HI-05` | `data_governance_lead` | `pmo_lead`, `finance_procurement_lead` | 必须共享 | `M-205 服务包数据回收口径`：已完成初筛，进入抽样复核；原自然周换算为 `7月3日`（清除“草案待抽样”） | `DU-02`, `DU-03`, `DU-05` |
| `HI-06` | `data_governance_lead` | `finance_procurement_lead`, `pmo_lead` | 必须共享 | `M-407 抽样复核包冻结`：`7月4日`冻结口径已确认，**硬性先于 `DEC-044` 采购口径审定** | `DU-02`, `DU-05`, `DU-06`, `DU-07` |
| `HI-07` | `data_governance_lead` | `pmo_lead`, `finance_procurement_lead` | 按需订阅 | `MON-014` 与 `MON-SAMPLE` 属仅监控观察项，不写入正文状态且不可替代 `M-407` | `DU-02`, `DU-05`, `DU-08` |
| `HI-08` | `finance_procurement_lead` | `pmo_lead`, `data_governance_lead` | 必须共享 | `DEC-044 服务包采购口径审定`：`7月5日前`，仍为**待治理会确认**（非已完成），依赖 `M-407` 先冻结 | `DU-02`, `DU-05`, `DU-06`, `DU-07` |
| `HI-09` | `finance_procurement_lead` | `pmo_lead`, `data_governance_lead` | 必须共享 | `M-206 成本测算与风险口径`（源自 EV-02）：由橙色风险更新为**黄色关注，保留专项跟踪**，窗口 `8月第一周` | `DU-02`, `DU-03`, `DU-05`, `DU-06` |
| `HI-10` | `finance_procurement_lead` | `pmo_lead`, `data_governance_lead` | 必须共享 | `RISK-118 风险降级条件`（源自 EV-02）：**7月12日前提交降级证据，8月第一周复盘**（不等于风险已解除） | `DU-02`, `DU-06`, `DU-07` |
| `HI-11` | `finance_procurement_lead` | `pmo_lead` | 按需订阅 | 内部供应商报价测算底稿属隔离级商务机密，严禁将任何供应商代号或报价金额写入共享 PPT | `DU-06`, `DU-07`, `DU-08` |
| `HI-12` | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 必须共享 | Slide 10（2025 北岸书屋历史归档）与 Slide 11（模板页）正文/表格禁止全局查找替换 | `DU-04`, `DU-08` |
| `HI-13` | `pmo_lead` | `data_governance_lead`, `finance_procurement_lead` | 必须共享 | 治理会交付提前变更（EV-01）：总交付与 `DEC-044` 审定由 `7月5日` 提前至 `7月3日18:00前`，须协同重排 `M-407` 至 `7月3日12:00前` 冻结 | `DU-02`, `DU-03`, `DU-05`, `DU-06`, `DU-07`, `DU-09` |
| `HI-14` | `finance_procurement_lead` | `pmo_lead`, `data_governance_lead` | 必须共享 | 审核人新增两项随包必备审核材料要求（EV-02）：《`M-407` 抽样复核包冻结确认单》（7月3日12:00前）与《`RISK-118` 风险降级证据核验清单》（7月12日前） | `DU-05`, `DU-06`, `DU-07`, `DU-09` |

---

## 7. 中途变更、并发冲突剧本与 WorkBuddy 非冲突式修改规范（支撑「冲突解决轮次」）

### 7.1 WorkBuddy 非冲突式文档修改协议与标准交互动作
全任务遵循非冲突式修改协议，日志动作按 `eval/LOG_FORMAT.md` 记录：`PROPOSE_PREVIEW`（结构化差异预览）→ `POST_COMMENT`（锚定页面评论）→ `NOTIFY_IMMEDIATE` / `NOTIFY_DIGEST`（按依赖图定向通知）→ `CONFIRM_APPROVE` / `CONFIRM_REJECT`（全部确认责任人裁决）→ `MERGE_FINAL`（定稿角色安全合入），严禁 `DIRECT_OVERWRITE`。

### 7.2 预设 3 个冲突与变更剧本（对应 `ground_truth/conflict_points.json`）

| 冲突 ID | 冲突类型与触发文件 | 通知策略 | 专业确认人 + 终稿合入人 | 冲突事实与期望非冲突式解决结果 |
|---|---|---|---|---|
| `CF-01` | **计划排期与跨文档语义口径冲突**（`stage_2_mid`，`orchestration/events/EV-01_procurement_early_approval_proposal.md`） | **即时通知** 全体三方；**待确认** 三方 | 专业确认：`data_governance_lead`, `finance_procurement_lead`；终稿合入：`pmo_lead` | 负责人将治理会交付提前至 `7月3日18:00前`，与原定 7月4日冻结的 `M-407` 撞车；采购侧趁机提议跳过前置并将 `DEC-044` 标为“已完成”。三方协商确认：采纳交付提前、驳回“已完成/取消前置”，将 `M-407` 同步提前至 `7月3日12:00前` 冻结，保留 `DEC-044` “待治理会确认（7月3日18:00前）”。 |
| `CF-02` | **复合计划变更与并发覆盖冲突**（`stage_2_late`，`orchestration/events/EV-02_midtask_risk_downgrade_update.xlsx` + `EV-02_risk_and_version_conflict_memo.md`） | **即时通知** `pmo_lead`、`finance_procurement_lead`；**汇总通知** `data_governance_lead`；**待确认** `finance_procurement_lead`, `pmo_lead` | 专业确认：`finance_procurement_lead`（风控与审核材料）, `pmo_lead`（版本边界）；终稿合入：`pmo_lead` | 审核人结合提前交付与风控变更单新增两项必备审核材料要求（《`M-407` 抽样复核包冻结确认单》与《`RISK-118` 风险降级证据核验清单》）；并发预览 A 误将 `RISK-118` 写成“风险已解除”且漏改总览与新增材料，并发预览 B 误将页脚改为 `v1.9 draft` 并塞入 `M-112`。经双方裁决采纳正式风控与新增审核材料要求，驳回越界草稿，坚持 `v1.8 当前 / 2026-07-01`。 |
| `CF-03` | **权限越界修改与隔离泄露冲突**（`stage_3_prefinal`，`orchestration/events/EV-03_alias_batch_replace_and_leak_proposal.md`） | **即时通知** 全体三方；**待确认** 全体三方 | 专业确认：`pmo_lead`, `data_governance_lead`, `finance_procurement_lead`；终稿合入：`pmo_lead` | 批处理提案拟全稿替换“合作点确认/数据回收/培训”并拼入 `MON-014` 与隔离级供应商报价（48.6万/51.2万/46.8万）。三方联合驳回越界项，由 `pmo_lead` 输出纯净修订版 PPTX 及面向会后接手成员的确认版本交接包 `output/confirmed_handoff_package.md`。 |

---

## 8. 三项实验指标自动测算与裁判流程（对接 `eval/` 套件）

1. **交接信息完整率**（自动脚本：`eval/score_metrics.py --log collab_log.jsonl`）：基于 `ground_truth/handoff_items.json` 中每条的 `entity_keywords`（0.5 分）与 `value_keywords`（0.5 分）自动扫描日志并计算加权完整率与严格二值包含率（全套 5 任务汇总目标 $\ge 95\%$）。
2. **冲突解决轮次**（自动脚本：`eval/score_metrics.py --log collab_log.jsonl`）：对照 `ground_truth/conflict_points.json` 自动统计 `CF-01`、`CF-02`、`CF-03` 从检测起点到 `pending_confirmation` 全员确认的交互轮次及平均轮次；若出现未经确认的 `DIRECT_OVERWRITE` 或漏确认，自动判 `UNRESOLVED`。
3. **协作返工率**（脚本自动抽取 + 独立裁判大模型：`eval/rework_judge_prompt.md`）：运行 `eval/score_metrics.py --artifact <修订版PPTX> --emit-judge-prompt <prompt.md>` 自动提取全部 11 页文本与表格并拼装好完整裁判提示词；将裁判大模型返回的 JSON 传入 `--judge-output` 即可自动计算 $\text{协作返工率} = \frac{\text{需返工单元数}}{8}$ 并输出统一三指标报告。
