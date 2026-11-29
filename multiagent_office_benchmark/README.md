# 多 Agent 办公协作实验任务集（`multiagent_office_benchmark`）

基于腾讯官方 `wb-bench-office-v1.0`（50 题中文办公基准）全量筛选并改造的 **5 套多模态、物理隔离的多 Agent 办公协作实验任务包**（遵循 `SCHEMA.md` v2.1），直接支撑课题三项核心量化指标：**协作返工率**、**冲突解决轮次**、**交接信息完整率**。

---

## 一、全套 5 个实验任务总览

| 任务目录 | 官方源任务 ID | 办公场景与模态 | 3 个独立角色 | DU（返工单元） | HI（必交接项） | CF（冲突点） | 校验状态 |
|---|---|---|---|---:|---:|---:|:---:|
| `tasks/task_01_governance_board_ppt` | `board-material-update-timeline-excel` | 治理会 PPT 口径同步（PPTX / XLSX / MD） | `pmo_lead`, `data_governance_lead`, `finance_procurement_lead` | 8 | 12 | 3 | ✅ PASS |
| `tasks/task_02_prd_system_breakdown` | `prd-system-design-task-breakdown` | 产研 PRD 与系统设计拆解（MD / XLSX） | `product_manager`, `system_architect`, `qa_release_lead` | 7 | 11 | 3 | ✅ PASS |
| `tasks/task_03_handbook_policy_revision` | `handbook-notice-insert-L3L4-030` | 员工手册受控修订（DOCX / PDF / XLSX / MD） | `hr_policy_owner`, `legal_compliance_counsel`, `business_ops_rep` | 7 | 11 | 3 | ✅ PASS |
| `tasks/task_04_warranty_cost_allocation` | `warranty-recovery-allocation-L5-033` | 售后索赔与追偿核算（XLSX / CSV / TXT） | `quality_inspection_lead`, `procurement_legal_lead`, `finance_recovery_lead` | 7 | 11 | 3 | ✅ PASS |
| `tasks/task_05_ops_handoff_migration` | `cross-week-dashboard-migration` | 跨周运营看板与值班交接（HTML / MD / TXT / CSV） | `outgoing_ops_owner`, `schedule_partner_coordinator`, `incoming_ops_owner` | 7 | 11 | 3 | ✅ PASS |
| **合计** | **5 套官方底座** | **覆盖 PPTX/XLSX/DOCX/PDF/HTML/CSV/MD** | **15 个物理隔离单目录工作区** | **36** | **56** | **15** | **5/5 PASS** |

---

## 二、目录导览与快速使用

```text
multiagent_office_benchmark/
├── README.md                  # 本总览与抽检清单
├── SCHEMA.md                  # 任务包统一结构、反剧透红线与 JSON 契约（v2.1）
├── 00_screening/              # 50 题全量分类打分表与 5 题拍板理由
├── scripts/
│   ├── scan_wb_office.py      # 只读扫描 wb-bench-office-v1.0 全部 50 题
│   ├── build_task_01..05.py   # 5 个任务包的可复现构建脚本（只读源压缩包）
│   ├── validate_task.py       # 自动化结构、联接、反剧透与 Office 解析校验脚本
│   └── run_director.py        # 实验沙箱克隆与自动化事件投喂导演程序（timer/stage）
├── eval/
│   ├── README.md              # 自动化评分三步操作说明
│   ├── LOG_FORMAT.md          # 统一 JSONL 协作日志格式（兼容 POC/Baseline/WorkBuddy）
│   ├── rework_judge_prompt.md # 「协作返工率」独立裁判大模型提示词模板
│   └── score_metrics.py       # 一键计算交接完整率、冲突轮次并生成返工率裁判提示词
└── tasks/task_01..05/         # 5 个完整任务包（每个包均已建好实时共享联接与外置 prompts/）
```

### 一键复验全部 5 个任务
```bash
python multiagent_office_benchmark/scripts/validate_task.py multiagent_office_benchmark/tasks/task_01_governance_board_ppt multiagent_office_benchmark/tasks/task_02_prd_system_breakdown multiagent_office_benchmark/tasks/task_03_handbook_policy_revision multiagent_office_benchmark/tasks/task_04_warranty_cost_allocation multiagent_office_benchmark/tasks/task_05_ops_handoff_migration
```

### 运行单次多 Agent 实验与评分
详见各任务目录下的 `orchestration/RUNBOOK.md` 与 `eval/README.md`。

---

## 三、本地 Office 人工抽检清单

以下 16 份真实办公/网页文件均已通过 Python 解析库（`python-pptx` / `openpyxl` / `python-docx` / `pypdf`）自动读写校验；建议用本地 Microsoft Office / WPS / 浏览器抽查打开确认观感：

- **Task 01**
  - `tasks/task_01_governance_board_ppt/shared_workspace/quarterly_governance_board_deck_v1.7_baseline.pptx`（官方 11 页原底稿；微软 PPT 首次打开可能提示精简 OOXML 修复，点修复即可正常展示）
  - `tasks/task_01_governance_board_ppt/agent_workspaces/pmo_lead/private_input/workflow_a_station_training_register.xlsx`
  - `tasks/task_01_governance_board_ppt/agent_workspaces/data_governance_lead/private_input/data_governance_register_slice.xlsx`
  - `tasks/task_01_governance_board_ppt/agent_workspaces/finance_procurement_lead/private_input/finance_procurement_register_slice.xlsx`
  - `tasks/task_01_governance_board_ppt/orchestration/events/EV-02_midtask_risk_downgrade_update.xlsx`
- **Task 02**
  - `tasks/task_02_prd_system_breakdown/agent_workspaces/qa_release_lead/private_input/qa_release_gate_matrix.xlsx`
  - `tasks/task_02_prd_system_breakdown/orchestration/events/EV-02_scope_creep_requests.xlsx`
- **Task 03**
  - `tasks/task_03_handbook_policy_revision/shared_workspace/employee_handbook.docx`
  - `tasks/task_03_handbook_policy_revision/agent_workspaces/legal_compliance_counsel/private_input/handbook_change_notice_030.pdf`
  - `tasks/task_03_handbook_policy_revision/agent_workspaces/hr_policy_owner/private_input/hr_revision_registry.xlsx`
  - `tasks/task_03_handbook_policy_revision/agent_workspaces/business_ops_rep/private_input/ops_equipment_and_shift_memo.docx`
- **Task 04**
  - `tasks/task_04_warranty_cost_allocation/shared_workspace/allocation_output_template.xlsx`
  - `tasks/task_04_warranty_cost_allocation/agent_workspaces/finance_recovery_lead/private_input/warranty_claims.xlsx`
  - `tasks/task_04_warranty_cost_allocation/agent_workspaces/procurement_legal_lead/private_input/policy_versions.xlsx`
  - `tasks/task_04_warranty_cost_allocation/agent_workspaces/quality_inspection_lead/private_input/return_inspection.xlsx`
- **Task 05**
  - `tasks/task_05_ops_handoff_migration/shared_workspace/02_dashboard/status_dashboard.html`
