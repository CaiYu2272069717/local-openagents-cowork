# 最终 5 个实验源任务入选理由与场景覆盖矩阵

基于对 `wb-bench-office-v1.0` 全部 50 道官方办公任务的分类梳理（详见 `wb_office_50_catalog.md`），我们先排除了 26 道不适合通用多人协作办公场景的题目（16 道金融投研/量化计算、4 道代码库/SDK 源码探索、6 道单文件机械拆分/提取），从剩余 **24 道高潜力办公协作候选** 中，遵循**路线 1（多模态代表性覆盖）**与**方案 B（高细粒度规范 + 真实改造 Office 多角色文件包）**，拍板选定以下 **5 个源任务**作为本课题实验任务集底座。

---

## 一、最终入选 5 题总览与课题映射

| 任务编号 | 任务目录名 | 官方源任务 ID（`wb-bench-office-v1.0`） | 办公场景类别 | 核心文件模态 | 拟拆分角色（≥3） | 核心检验的研究机制与指标侧重 |
|---|---|---|---|---|---|---|
| **Task 01（标杆）** | `task_01_governance_board_ppt` | `board-material-update-timeline-excel` | 高层治理会汇报材料同步 | `.pptx`, `.xlsx`, `.md` | PMO 统筹 / 数据治理 / 财务采购风控 | 跨页 PPT 口径一致、前置依赖冲突、非冲突式预览/评论修订、历史页/私有底稿隔离 |
| **Task 02** | `task_02_prd_system_breakdown` | `prd-system-design-task-breakdown` | 产研需求与架构任务拆解 | `.md`, `.xlsx` | 产品经理 / 后端架构师 / QA 测试负责人 | PRD 与系统设计语义级冲突检测（`CONFLICT/OQ/AMBIG`）、未决项升级确认、文档库 Markdown 协同 |
| **Task 03** | `task_03_handbook_policy_revision` | `handbook-notice-insert-L3L4-030` | 企业制度手册受控修订 | `.docx`, `.pdf`, `.md` | HR 制度负责人 / 法务合规 / 业务部门代表 | 正式制度条文审批权边界、禁止盲目覆写 Word 原稿、多方条款修订协商合并 |
| **Task 04** | `task_04_warranty_cost_allocation` | `warranty-recovery-allocation-L5-033` | 跨部门售后索赔与追偿核算 | `.xlsx`, `.csv`, `.txt` | 质量检测工程师 / 采购法务 / 财务核算专员 | 强数据隔离（合同例外与历史追偿分属不同部门）、上下游预算/追偿金额精准交接 |
| **Task 05** | `task_05_ops_handoff_migration` | `cross-week-dashboard-migration` | 跨周期运营看板迁移与值班交接 | `.html`, `.md`, `.txt`, `.csv` | 上周离任运营 / 本周接任运营 / 排班运维协调员 | 跨周断点交接信息完整率、基于过期快照继续工作引发的下游返工防控 |

---

## 二、逐题入选与淘汰同类备选的理由

### 1. Task 01（标杆）：`board-material-update-timeline-excel`
- **为什么入选**：直接呼应任务要求中“PPT 汇报 + 表格口径同步”的经典办公范式；源材料极度凝练（1 份 11 页结构化 PPTX + 1 份 6-Sheet 登记簿 XLSX），但业务逻辑密度极高——天然包含工作流 A/B 跨组协作、硬性前置依赖（`M-407` 抽样复核包冻结先于 `DEC-044` 采购口径审定）、风险降级条件（`RISK-118`）、版本边界（`v1.8 当前` vs `v1.9 draft`）和防误改禁区（历史归档页、模板页、仅监控观察项）。
- **为何优于同类备选**：相比 `html-report-quadrant-ppt`（侧重单页视觉四象限排版）与 `xmind-screenshot-template-ppt`（侧重思维导图视觉还原），本题的结构化页面与业务依赖更清晰，更利于作为第 1 个标杆建立“交付单元 + 必交接项 + 冲突剧本”范式。

### 2. Task 02：`prd-system-design-task-breakdown`
- **为什么入选**：直接呼应任务要求中“需求文档 / Markdown 文档库”场景；源材料两份中文 Markdown 文档（`prd_community_ops_console.md`、`system_design_community_ops_console.md`）自带标准化锚点（`FR-*`、`NFR-*`、`DEP-*`、`MIG-*`、`CONFLICT-*`、`OQ-*`、`AMBIG-*`），本身就埋有需求与设计的口径分歧和待确认问题，非常适合构造 PM、架构师、QA 三方语义级冲突检测与确认升级实验。
- **为何优于同类备选**：相比 `release-phase-gate-progression`（偏 CLI 研发运维发布日志），本题面向产研通用的需求拆解与排期协作，办公通用性和可读性更高。

### 3. Task 03：`handbook-notice-insert-L3L4-030`
- **为什么入选**：覆盖 Word（`.docx`）与正式通知 PDF（`.pdf`）双办公核心模态；源题明确要求“不能直接覆盖重写原员工手册，须先识别应入正式修订流程的条款与应排除的非正式文本”，天然贴合 WorkBuddy 的非冲突式文档修改交互（先预览差异/挂载评论建议 → 法务与 HR 确认后合入）。
- **为何优于同类备选**：相比 `effective-sop-reconstruction-L5-034` 和 `effective-control-state-L5-036`（均为纯 MD/CSV 转 JSON 重建），本题补齐了不可或缺的 `.docx` 正式办公文档模态。

### 4. Task 04：`warranty-recovery-allocation-L5-033`
- **为什么入选**：自带 7 个天然分属不同部门的表格与规则文件（`return_inspection.xlsx` 归质检、`contract_exceptions.csv` 与 `policy_versions.xlsx` 归采购法务、`warranty_claims.xlsx` 与 `historical_recovery.csv` 归财务），无须强行虚构即可形成真实的“隔离上下文 + 跨部门数值交接链”，精准验证上下游金额/比例/例外条款的交接完整率。
- **为何优于同类备选**：相比 `procurement-reconcile-L3-015`（仅 2 个 CSV 对账），本题的跨部门规则层次（政策版本、合同例外、事件链日志、历史追偿）丰富得多，能稳定支撑 3 角色并发冲突与多条硬性数值交接。

### 5. Task 05：`cross-week-dashboard-migration`
- **为什么入选**：直击课题研究问题 2 中的“交接与失败恢复时保留完整上下文与未完事项，避免依据过期信息继续工作”。源材料涵盖周报 Markdown、状态看板 HTML、值班交接笔记 `oncall_handover.txt`、已发/草稿跟进清单和周历配置，拆分为交接方、接任方、排班协调员后，能高保真还原跨周交接遗漏和过期快照冲突。
- **为何优于同类备选**：相比 `daily-creation-checkpoint-recovery`（43 个碎片文件，结构较杂）和 `monitoring-weekly-draft-followup`（纯 MD），本题文件数适中（16 个）、模态丰富（含 HTML 状态看板），且交接语义一目了然。

---

## 三、5 题对课题研究维度与文件模态的覆盖检查

| 覆盖维度 | Task 01 | Task 02 | Task 03 | Task 04 | Task 05 |
|---|:---:|:---:|:---:|:---:|:---:|
| **文件模态** | PPTX / XLSX / MD | MD / XLSX | DOCX / PDF / MD | XLSX / CSV / TXT | HTML / MD / TXT / CSV |
| **三类上下文（必须共享/按需订阅/隔离）** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **定向通知（即时/汇总/待确认）** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **语义冲突 & 非冲突式修改（预览/评论/确认）** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **三项指标可量化测算（返工/冲突轮次/交接完整率）** | ✅ | ✅ | ✅ | ✅ | ✅ |
| **最突出侧重维度** | 跨页一致性与前置依赖 | 需求-架构语义冲突 | 制度审批权与禁覆写 | 数据隔离与数值交接 | 断点交接与过期快照 |
