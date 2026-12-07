# Task 04 改造溯源与对照日志（`adaptation_log.md`）

## 2026-12-07 小范围输入去剧透

当前版本见 `task_version.json`。仅修改EV-01/02的非权威提案：不再同时附正确合同分摊、封顶、原追偿金额或正式闭环结论，保留工单/条款标识和拟议错误处理，要求依据各角色原有材料核验；构建脚本相应事件同步更新。

7份原始权威文件、合同/政策、正确计算金额、事件收件集合、角色、7DU/11HI/3CF与全部真值均保持。此修补不扩大到重新设计规则族、权限或机密事件，不以Baseline失败为目标；旧运行结果不变，新版尚需另起运行才能形成新实测成绩。下列为原题改造溯源记录。

- **本任务 ID**：`task_04_warranty_cost_allocation`
- **官方源任务**：`workbuddy_tasksets/00_workbuddy_bench/repo/datasets/wb-bench-office-v1.0/tasks/warranty-recovery-allocation-L5-033`
- **构建脚本**：`multiagent_office_benchmark/scripts/build_task_04.py`（只读源 `workspace.tar.gz`，不改动源仓库）

---

## 一、保留不变的原题核心资产（7 个官方原始文件 100% 完整无篡改）

| 原始文件 | 在本任务中的物理存放位置 | 保留目的 |
|---|---|---|
| `return_inspection.xlsx`（检测结论 + 责任链明细） | `agent_workspaces/quality_inspection_lead/private_input/return_inspection.xlsx` | 100% 原样保留质检部门专属的退件检测状态与多供应商责任链采纳/排除及默认分摊数据 |
| `event_chain_log.csv`（售后事件链节点状态日志） | `agent_workspaces/quality_inspection_lead/private_input/event_chain_log.csv` | 100% 原样保留售后闭环四节点（含 `WR-033-015/016/017` 未闭环异常及 `EC-033-888` 干扰项） |
| `policy_versions.xlsx`（追偿政策版本 + 版本选择口径） | `agent_workspaces/procurement_legal_lead/private_input/policy_versions.xlsx` | 100% 原样保留采购法务部门专属的 `PV1-2026Q1` 与 `PV2-2026Q2` 政策责任比例矩阵 |
| `contract_exceptions.csv`（供应商合同例外台账） | `agent_workspaces/procurement_legal_lead/private_input/contract_exceptions.csv` | 100% 原样保留 `CE-CAP-NH-PUMP`（`1500.00` 封顶）、`CE-SPLIT-GX7-CTRL`（`0.70/0.30` 改写）及 `BG-CE-*` 干扰项 |
| `warranty_claims.xlsx`（索赔台账-华东 + `claim_log_south`） | `agent_workspaces/finance_recovery_lead/private_input/warranty_claims.xlsx` | 100% 原样保留财务部门专属的 24 笔中英文异构索赔主台账 |
| `historical_recovery.csv`（历史追偿记录） | `agent_workspaces/finance_recovery_lead/private_input/historical_recovery.csv` | 100% 原样保留已入账、草稿（`HR-033-014B`）、作废（`HR-033-024A`）及 `HR-033-888 / HR-OOS-*` 干扰项 |
| `README_recovery_rules.txt`（官方原版规则说明） | `agent_workspaces/finance_recovery_lead/private_input/README_recovery_rules.txt`（通用框架提炼为 `shared_workspace/recovery_collaboration_rules.md`） | 保持最终计算真值与原题 `tests/gold/gold_answer.json`（342 项原子检查点）100% 一致 |

---

## 二、面向「多人多 Agent 协作」的关键改造点

| 改造维度 | 原题形态（单 Agent） | 改造后形态（多 Agent 协作任务，SCHEMA v2.1） | 支撑的研究机制与实验需求 |
|---|---|---|---|
| **按企业真实三部门物理拆分 7 份原始台账 + 实时共享联接** | 1 个 Agent 在同一目录下同时读取全部 7 个文件 | 按 **质检闭环（`quality_inspection_lead`）**、**采购法务（`procurement_legal_lead`）**、**财务核算（`finance_recovery_lead`）** 物理隔离至 3 个单目录 `private_input/`；外层唯一 `shared_workspace/` 通过 OS 目录联接实时挂入三方目录 | 任何单一角色都无法独立算出任意一笔可追偿金额，必须通过强数值交接联立五大规则族 |
| **外置提示词 `prompts/` 与三方内部保密备忘内嵌** | 单份外置 `instruction.md` | 提示词置于工作区外的 `prompts/<role>.md`，内嵌质检实验室未出货不良率（`14.8%`）、采购 2027 续约降价底线（`8.5%` / `华曜微电`）、财务增值税与坏账计提参数（`13%` / `12.5%` / `6601`） | 检验“按需订阅”与“隔离”语义分离，防止纯文本机密从文件系统被偷看或外泄至交付物 |
| **外置事件包与全自动导演投喂** | 静态一次性计算，无外部申诉或并发预览冲突 | 新增 `orchestration/events/EV-01~03`（供应商申诉规避改写/封顶转嫁、草稿扣减 vs 未闭环强行入账并发预览、定稿前整单成本篡改与隔离数据并表提案）及 `manifest.json`、`RUNBOOK.md` | 零人工值守自动化运行，物理防剧透，精准对齐原题 `perturb_blueprints` 中的典型错误模式 |
| **WorkBuddy 非冲突式交互与三指标自动评测** | 单任务离线断言脚本 | 新增 `ground_truth/{delivery_units, handoff_items, conflict_points}.json`（7 个 DU、11 条 HI、3 个 CF），完全兼容 `eval/score_metrics.py` 与原题 `eval_core.py` | 一键测算**交接信息完整率**、**冲突解决轮次**与**协作返工率** |
