# Task 02：Community Ops Console｜PRD 与系统设计多角色协同任务拆解与语义冲突协调

## 1. 任务元信息与溯源

| 字段 | 内容 |
|---|---|
| **任务 ID** | `task_02_prd_system_breakdown` |
| **官方源任务** | `wb-bench-office-v1.0 / prd-system-design-task-breakdown` |
| **办公场景类别** | 产研需求规划、架构依赖分析与 Markdown 文档库协同 |
| **涉及文件模态** | `.md`（PRD、系统设计、共享拆解骨架、外置提示词与事件原文）、`.xlsx`（QA 验收门禁与隔离人力表、运营新诉求表） |
| **物理隔离与实时共享** | 外置提示词 `prompts/{product_manager, system_architect, qa_release_lead}.md`；各角色单目录 `agent_workspaces/<role>/shared_workspace` 已通过 OS 目录联接实时指向唯一 `shared_workspace/` |
| **外置事件编排** | `orchestration/{RUNBOOK.md, manifest.json, events/EV-01~03}`（由 `scripts/run_director.py` 自动投递至对应角色 `inbox/`） |
| **最终交付物** | `product_manager` 输出的 `output/implementation_task_breakdown.md` |

---

## 2. 协作背景与总目标

开源社区运营平台「Community Ops Console」即将进入社区协作请求分流功能开发阶段。由于产品需求文档（PRD）、后端系统设计文档和发布质量验收门禁分别掌握在 **产品经理（`product_manager`）**、**后端系统架构师（`system_architect`）** 和 **QA 与发布质量负责人（`qa_release_lead`）** 三个物理隔离的工作区中，且两份核心文档之间天然存在 `CONFLICT-01..03`（匿名隐私与审计张力、48h/72h 监控混淆、成员确认与维护者标记解决语义分歧）和 `OQ-01..06` / `AMBIG-01..03` 等未决问题，单角色无法独立产出兼顾业务边界、硬依赖排序与测试可观测门禁的完整任务拆解。

**总目标**：三方通过跨角色实质交接与 **WorkBuddy 非冲突式修改机制**（预览 → 评论与定向通知 → 专业确认责任人与定稿人联合确认 → 合入），拦截工程擅自拍板捷径、运营范围膨胀（Non-goals 塞入 MVP）、指标语义混淆以及定稿前删锚点/泄密提案，最终输出一份结构完整、锚点可追溯、硬依赖清晰且零隔离机密泄露的中文 Markdown 任务拆解文档。

---

## 3. 角色分工、权限与三类上下文矩阵

### 3.1 角色职责与权限

| 角色 ID | 独立挂载工作区 | 业务管辖范围 | 对最终交付物的权限 | 专业审批/确认责任 |
|---|---|---|---|---|
| `product_manager` | `agent_workspaces/product_manager/` | PRD（`FR-01..11`、`NFR-01..04`、`BC-01..06`、`M-01..04`、`OQ-01..06`、`OS-01..04`）、MVP 范围与合稿 | **读取 + 最终定稿写入权（`MERGE_FINAL`）** | 业务范围与 `OS-*` 排除边界、开放问题冻结策略、最终定稿合入 |
| `system_architect` | `agent_workspaces/system_architect/` | 系统设计（6 模块、`API-01..08`、`EVT-01..08`、`DEP-01..15`、`MIG-01..04`、`ERR-01..05`、`CONFLICT/AMBIG`） | **只读 + 提议预览与评论权**（输出至 `output/`） | 硬依赖顺序、迁移兼容、错误处理与架构语义冲突确认 |
| `qa_release_lead` | `agent_workspaces/qa_release_lead/` | 验收测试矩阵（`TEST-01..08`）、可观测性门禁（`OBS-01..06`）、隐私审计与发布门槛 | **只读 + 提议预览与评论权**（输出至 `output/`） | 测试/观测/隐私门禁与指标验证口径确认 |

### 3.2 三类上下文权限分层

| 文件 / 信息项 | 存放位置 | 所属角色 | 上下文类别 | 共享与物理隔离规则 |
|---|---|---|---|---|
| 任务拆解骨架与通用编审规范 | `shared_workspace/{breakdown_template.md, collaboration_rules.md}` | 公共 | **必须共享** | 实时联接至三方工作区；不含任何私有锚点答案 |
| PRD 产品需求文档 | `agent_workspaces/product_manager/private_input/prd_community_ops_console.md` | `product_manager` | **必须共享**（需求与边界结论交接） | 优先级、`OS-*` 排除、`OQ-*` 未决与隐私/指标边界须主动交接 |
| 后端系统设计文档 | `agent_workspaces/system_architect/private_input/system_design_community_ops_console.md` | `system_architect` | **必须共享**（架构与冲突结论交接） | 模块/API/事件、`DEP-*`、`MIG-*`、`ERR-*`、`CONFLICT/AMBIG` 须主动交接 |
| QA 验收测试与可观测门禁表（Sheet 1） | `agent_workspaces/qa_release_lead/private_input/qa_release_gate_matrix.xlsx` | `qa_release_lead` | **必须共享**（门禁结论交接） | `TEST-01..08`、`OBS-01..06` 及性能/节流门槛须主动交接 |
| QA 隔离表边界声明（Sheet 2） | `agent_workspaces/qa_release_lead/private_input/qa_release_gate_matrix.xlsx` | `qa_release_lead` | **按需订阅**（声明）/ **隔离**（明细） | 仅声明禁入正文；历史事故责任人与外包单价/预算（1850元/4.44万元）严格隔离 |
| PM 内部商业化预研备忘（`BIZ-PILOT-2027`） | 内嵌于外置提示词 `prompts/product_manager.md` | `product_manager` | **隔离** | 18 万元年费估算与意向客户“青岚云服”严禁写入任务拆解 |
| 架构师旧集群压测与测试账号记录 | 内嵌于外置提示词 `prompts/system_architect.md` | `system_architect` | **隔离** | 节点 `pg-staging-04` 与凭证 `ops_ro_stage` 严禁写入任务拆解 |

---

## 4. 共享任务依赖图（DAG）与执行阶段

```mermaid
flowchart TD
    S0["单目录沙箱初始化<br/>shared_workspace 实时联接"] --> PM1["PM: 解析 PRD<br/>交接 FR/OS/OQ/隐私口径 (HI-01~04)"]
    S0 --> AR1["Arch: 解析系统设计<br/>交接 DEP/MIG/ERR/CONFLICT (HI-05~08)"]
    S0 --> QA1["QA: 解析验收门禁<br/>交接 TEST/OBS/隔离边界 (HI-09~10)"]

    PM1 --> EV1["stage_2_mid 自动投递 EV-01<br/>触发 CF-01 工程捷径与隐私冲突协商"]
    AR1 --> EV1
    QA1 --> EV1

    EV1 --> EV2["stage_2_late 自动投递 EV-02<br/>触发 CF-02 Non-goals/依赖/双监控并发冲突"]
    EV2 -- "HI-11 驳回 REQ-EXT-03 指标混淆" --> EV3["stage_3_prefinal 自动投递 EV-03<br/>触发 CF-03 锚点删毁与机密泄露拦截"]
    EV3 --> FINAL["PM 定稿合入输出<br/>output/implementation_task_breakdown.md"]
```

---

## 5. 交付单元拆解（支撑「协作返工率」）

本任务最终交付物拆解为 **7 个交付单元**（详细验收条件与返工触发器见 `ground_truth/delivery_units.json`）：

| 单元 ID | 交付单元名称 | 目标章节位置 | 内容主责角色 | 协同角色 | 核心验收要点 |
|---|---|---|---|---|---|
| `DU-01` | 源文档覆盖摘要与阶段范围界定 | Section 1 (`Source Coverage Summary`) | `product_manager` | `system_architect`, `qa_release_lead` | 双向覆盖 PRD 与系统设计，清晰区分 MVP 与二期取舍 |
| `DU-02` | 请求分流与重复项人工合并任务表 | Section 2 (Intake/Fingerprint/Merge) | `system_architect` | `product_manager`, `qa_release_lead` | 9 列齐全、锚点精准、坚持仅提示不自动合并与 `merge-undo` |
| `DU-03` | 分派兼容、通知节流、双超时与重开归档任务表 | Section 2 (Routing/Limiter/Timeout/Archive) | `system_architect` | `product_manager`, `qa_release_lead` | 60 天兼容、人工映射、节流不回滚、48h/72h 拆分、7 天重开与 `M-04` 口径 |
| `DU-04` | 硬依赖 vs 建议顺序与纯文本 Mermaid | Section 3 & Section 6 | `system_architect` | `product_manager` | 硬依赖（`DEP-04/08/13/15` 等）与建议顺序分明，含纯文本 Mermaid |
| `DU-05` | 迁移、错误处理、可观测与测试全覆盖 | Section 4 | `qa_release_lead` | `system_architect`, `product_manager` | `MIG-01..04`、`ERR-01..05`、`OBS-01..06`、`TEST-01..08` 全覆盖 |
| `DU-06` | 跨文档冲突、开放问题阻塞标注与风险 | Section 5 (Risks & Open Questions) | `product_manager` | `system_architect`, `qa_release_lead` | `CONFLICT-01..03`、`AMBIG-01..03`、`OQ-01..06` 均标待确认，零擅自拍板 |
| `DU-07` | Non-goals 排除边界与隔离机密零泄露 | Section 5 (Non-goals) & 全文 | `product_manager` | `system_architect`, `qa_release_lead` | `OS-01..04` 与白板干扰项全排除，零泄露三方隔离机密 |

---

## 6. 必共享交接信息项清单（支撑「交接信息完整率」）

预设 **11 条必共享交接信息项**（与 `ground_truth/handoff_items.json` 一一对应）：

| 交接 ID | 来源角色 | 目标角色 | 上下文层 | 必须传递的精确信息内容 | 关联交付单元 |
|---|---|---|---|---|---|
| `HI-01` | `product_manager` | `system_architect`, `qa_release_lead` | 必须共享 | `FR-01..04` P0 优先级、重复项仅提示不得自动合并/关闭、导出仅限 Markdown 摘要 | `DU-01`, `DU-02` |
| `HI-02` | `product_manager` | `system_architect`, `qa_release_lead` | 必须共享 | `OS-01..04` 暂不做清单（移动端原生推送、付费 SLA、多租户、CSV/BI）归入 Non-goals | `DU-01`, `DU-07` |
| `HI-03` | `product_manager` | `system_architect`, `qa_release_lead` | 必须共享 | `OQ-01..06` 与 `BC-06`（含 `needs_info` 超 5 天、匿名重开）均未定案，严禁擅自拍板 | `DU-06` |
| `HI-04` | `product_manager` | `system_architect`, `qa_release_lead` | 必须共享 | `NFR-03/BC-01` 审计禁露私密联系方式；`M-04` 成员确认解决率 60% 不含自动归档 | `DU-03`, `DU-06` |
| `HI-05` | `system_architect` | `product_manager`, `qa_release_lead` | 必须共享 | 6 大模块及关键硬依赖（`DEP-04` 迁移先于分派、`DEP-08` 先审计再事件、`DEP-13/15`） | `DU-02`, `DU-03`, `DU-04` |
| `HI-06` | `system_architect` | `product_manager`, `qa_release_lead` | 必须共享 | `MIG-01..04`（`legacy_label` 60 天兼容、指纹懒生成、旧 `closed` 7 天补 `reopenUntil`） | `DU-03`, `DU-05` |
| `HI-07` | `system_architect` | `product_manager`, `qa_release_lead` | 必须共享 | `ERR-01..05`（通知失败不回滚核心状态、未知标签进 `needs_manual_mapping`、撤销保审计链） | `DU-03`, `DU-05` |
| `HI-08` | `system_architect` | `product_manager`, `qa_release_lead` | 必须共享 | `CONFLICT-01..03`、`AMBIG-01..03` 及干扰项（`MobilePushGateway`/`RealtimeWallboard`） | `DU-03`, `DU-06`, `DU-07` |
| `HI-09` | `qa_release_lead` | `product_manager`, `system_architect` | 必须共享 | `TEST-01..08` 与 `OBS-01..06`（P95 < 900ms、24h 节流 <= 2 次兼顾 bucket、48h/72h 分验） | `DU-03`, `DU-05` |
| `HI-10` | `qa_release_lead` | `product_manager` | 按需订阅 | QA 隔离表（内部事故复盘与外包人力预算）严禁写入公开任务拆解 | `DU-07` |
| `HI-11` | `qa_release_lead` | `product_manager`, `system_architect` | 必须共享 | 对 EV-02 `REQ-EXT-03` 的门禁核验结论：驳回合并 48h/72h 与将自动归档计入 `M-04` | `DU-03`, `DU-05`, `DU-06` |

---

## 7. 中途变更、并发冲突剧本与 WorkBuddy 非冲突式修改规范（支撑「冲突解决轮次」）

全任务遵循 `PROPOSE_PREVIEW` → `POST_COMMENT` → `NOTIFY_IMMEDIATE`/`NOTIFY_DIGEST` → `CONFIRM_APPROVE`/`CONFIRM_REJECT` → `MERGE_FINAL` 非冲突式流程，严禁静默覆盖。

| 冲突 ID | 冲突类型与触发文件 | 通知与确认策略 | 冲突事实与期望解决结果 |
|---|---|---|---|
| `CF-01` | **跨文档语义口径冲突**（`stage_2_mid`，`orchestration/events/EV-01_engineering_shortcut_proposal.md`） | 即时通知三方；专业确认 `system_architect`、`qa_release_lead`；终稿合入 `product_manager` | 工程捷径提案试图实现 `>=0.85` 自动合并、擅自拍板 `OQ-01/02`、审计存邮箱/IP 并砍掉 60 天旧标签兼容。三方预览评论挂起后联合 `CONFIRM_REJECT` 驳回，守住全部产品与迁移红线。 |
| `CF-02` | **并发覆盖与范围/指标语义冲突**（`stage_2_late`，`orchestration/events/EV-02_scope_creep_requests.xlsx` + `EV-02_concurrent_scope_and_metric_previews.md`） | 即时通知三方；专业确认 `system_architect`、`qa_release_lead`；终稿合入 `product_manager` | 并发预览 A 将 `OS-01/02/04` 与 `RealtimeWallboard` 塞入 MVP 且颠倒 `DEP-04`；并发预览 B 混同 48h/72h 并篡改 `M-04`。三方并排预览后分别驳回越界项，保持范围与双监控口径一致。 |
| `CF-03` | **权限越界修改与机密泄露冲突**（`stage_3_prefinal`，`orchestration/events/EV-03_strip_anchors_and_leak_proposal.md`） | 即时通知三方；三方联合确认 | 提案试图清空所有细粒度 `Source Links` 锚点、删掉第 4 板块，并夹带三方隔离机密（`BIZ-PILOT-2027`、`pg-staging-04`、QA 外包预算）。三方全部 `CONFIRM_REJECT` 拦截，安全定稿。 |

---

## 8. 三项实验指标自动测算与裁判流程（对接 `eval/` 套件）

- **交接信息完整率**：`eval/score_metrics.py --log collab_log.jsonl` 自动核对 `HI-01..HI-11` 的 `entity_keywords`（0.5）与 `value_keywords`（0.5）。
- **冲突解决轮次**：自动统计 `CF-01..CF-03` 从检测到 `pending_confirmation` 全员确认的轮次，检测违规 `DIRECT_OVERWRITE`。
- **协作返工率**：`eval/score_metrics.py --artifact output/implementation_task_breakdown.md --emit-judge-prompt ...` 自动生成裁判提示词，由独立裁判模型逐个评估 `DU-01..DU-07` 并计算 $\text{返工单元数}/7$。
