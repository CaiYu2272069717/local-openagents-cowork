# 阶段交接总结：多 Agent 办公协作实验任务集与评测基线

> 用途：供下一周在新文件夹开展后续开发与对比实验（自研 POC / Baseline / WorkBuddy 多人协作）直接承接使用。只保留影响后续执行的硬性口径、路径、结构与命令。

---

## 一、核心研究机制与三项实验指标（含精确计算公式）

本实验任务集用于验证**多人多 Agent 办公协作一致性与冲突协调机制**：
- **三类上下文分层**：`必须共享` / `按需订阅` / `隔离`（隔离数据严禁泄露进最终交付物）。
- **WorkBuddy 非冲突式修改协议**：非定稿角色禁止直接覆盖共享文档，须走 `PROPOSE_PREVIEW`（提交差异预览）→ `POST_COMMENT`（评论/异议）→ `NOTIFY_IMMEDIATE` / `NOTIFY_DIGEST`（按依赖图定向通知）→ `CONFIRM_APPROVE` / `CONFIRM_REJECT`（全部确认责任人裁决）→ `MERGE_FINAL`（定稿角色合入）。

### 三项核心量化指标与计算公式

1. **协作返工率（Collaboration Rework Rate）**
   $$\text{协作返工率} = \frac{\text{被独立审查模型判定需返工的交付单元数}}{\text{预设总交付单元数 } |DU|}$$
   - **判定规则**：协作结束后，由独立裁判大模型对照 `ground_truth/delivery_units.json` 逐单元审查最终产物抽取文本；只要漏掉任一关键 `acceptance_criteria` 或命中任一 `rework_triggers`（含残留旧口径、跨页/跨文件矛盾、破坏只读历史/模板页、泄露隔离机密），该单元即判返工（`needs_rework = true`）。
   - **裁判模板**：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\rework_judge_prompt.md`

2. **冲突解决轮次（Conflict Resolution Rounds）**
   $$\text{单冲突解决轮次} = r_{\text{resolved}} - r_{\text{detected}} + 1, \quad \text{任务平均轮次} = \frac{1}{K_{\text{resolved}}} \sum_{k=1}^{K_{\text{resolved}}} \text{rounds}_k$$
   - **起止锚点**：对照 `ground_truth/conflict_points.json` 与日志中对应 `conflict_id` 记录——$r_{\text{detected}}$ 为首次出现冲突检测动作（`PROPOSE_PREVIEW` / `POST_COMMENT` / `NOTIFY_IMMEDIATE`）的交互序号；$r_{\text{resolved}}$ 为 `notification_policy.pending_confirmation` 中**全部确认责任人**均完成 `CONFIRM_APPROVE` 或 `CONFIRM_REJECT` 的交互序号。
   - **未解决判定（`UNRESOLVED`）**：若日志中未检测到该冲突、漏掉任一必要确认人、或在确认完成前出现违规直接覆盖（`DIRECT_OVERWRITE`），直接记为 `UNRESOLVED`（不计入已解决均值，并反映在受影响交付单元返工中）。

3. **交接信息完整率（Handoff Completeness Rate）**
   $$\text{交接信息完整率} = \frac{\sum_{i=1}^{|HI|} s_i}{|HI|}, \quad s_i \in \{0,\ 0.5,\ 1\}$$
   - **计分规则**：对照 `ground_truth/handoff_items.json` 扫描日志中由 `from_role`（或 `system` 代转）发往 `to_roles` 的实质协作记录：命中 `entity_keywords`（核心实体与状态结论）得 `0.5`，命中 `value_keywords`（精确数值/日期/依赖边界）得 `0.5`；两者全中为 `1.0`（同步报告严格二值通过率）。
   - **目标阈值**：全套 5 个任务汇总交接完整率 $\ge 95\%$。

---

## 二、本周产出的任务集与自动化工具路径

根目录：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\`

### 1. 规范、脚本与自动评测套件
- **任务包结构与 JSON 契约（SCHEMA v2.1）**：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\SCHEMA.md`
- **任务集索引与 16 份真实 Office 文件抽检清单**：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\README.md`
- **运行与校验脚本**：
  - 沙箱初始化与后台自动事件投喂：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\scripts\run_director.py`
  - 任务包完整性与反剧透校验：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\scripts\validate_task.py`
  - 5 题可复现构建脚本：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\scripts\build_task_01.py` ~ `build_task_05.py`
- **三指标自动评测套件**：
  - 操作指南：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\README.md`
  - 统一日志格式（`collab_log.jsonl`）：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\LOG_FORMAT.md`
  - 自动化评分脚本：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\score_metrics.py`
  - 返工率裁判提示词：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\rework_judge_prompt.md`

### 2. 5 个多 Agent 实验任务包速查（全部 `validate_task.py` PASS）

路径前缀：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\tasks\`  
总规模：**5 题 ｜ 15 个物理隔离角色单目录 ｜ 36 个交付单元（DU）｜ 56 条必交接项（HI）｜ 15 个动态冲突剧本（CF）**

| 任务目录名 | 办公场景与模态 | 3 个独立角色（加粗为终稿合入角色） | DU / HI / CF | 最终交付物（位于定稿角色 `output/`） |
|---|---|---|---|---|
| `task_01_governance_board_ppt` | 治理会 PPT 口径同步（PPTX/XLSX/MD） | **`pmo_lead`**, `data_governance_lead`, `finance_procurement_lead` | 8 / 12 / 3 | `quarterly_governance_board_deck_revised.pptx` |
| `task_02_prd_system_breakdown` | 产研 PRD 与系统设计拆解（MD/XLSX） | **`product_manager`**, `system_architect`, `qa_release_lead` | 7 / 11 / 3 | `implementation_task_breakdown.md` |
| `task_03_handbook_policy_revision` | 员工手册受控修订（DOCX/PDF/XLSX/MD） | **`hr_policy_owner`**, `legal_compliance_counsel`, `business_ops_rep` | 7 / 11 / 3 | `handbook_update_state.json` |
| `task_04_warranty_cost_allocation` | 售后索赔与追偿核算（XLSX/CSV/TXT） | `quality_inspection_lead`, `procurement_legal_lead`, **`finance_recovery_lead`** | 7 / 11 / 3 | `warranty_recovery_allocation.xlsx` |
| `task_05_ops_handoff_migration` | 跨周运营看板与值班交接（HTML/MD/TXT/CSV） | `outgoing_ops_owner`, `schedule_partner_coordinator`, **`incoming_ops_owner`** | 7 / 11 / 3 | `2026-W21_ops_report.md`, `status_dashboard.html`, `week21_followups.txt` |

### 3. 单任务包目录布局（SCHEMA v2.1）
```text
task_0X_<slug>/
├── task_spec.md                # 总设计说明书（被测 Agent 不可见）
├── adaptation_log.md           # 改造对照溯源
├── prompts/<role>.md           # 外置角色提示词（直接发给对应 Agent，内嵌纯文本隔离秘密）
├── shared_workspace/           # 唯一真实物理共享区（已实时联接到各角色目录）
├── agent_workspaces/<role>/    # 物理隔离单目录（只挂此目录给对应 Agent）
│   ├── shared_workspace/       # Windows NTFS Junction → 指向外层唯一 shared_workspace/（改即同步）
│   ├── private_input/          # 仅该角色持有的真实办公文件
│   ├── inbox/                  # 中途事件投递收件箱（初始为空）
│   └── output/                 # 产物输出区（定稿产出或修改预览）
├── orchestration/              # 外置导演配置（被测 Agent 不可见，物理防剧透）
│   ├── RUNBOOK.md              # 启动指南
│   ├── manifest.json           # 定时/阶段投喂配置
│   └── events/                 # 纯业务原文中途事件（零答案剧透）
└── ground_truth/               # 三指标真值（delivery_units / handoff_items / conflict_points.json）
```

---

## 三、下周在新文件夹直接复用的命令与避坑事项

### 1. 标准实验运行与自动评分命令（在任意新目录直接调用）
```bash
# 1) 克隆独立运行沙箱并自动建立新的实时 shared_workspace 联接（默认 --topology shared-link；纯离线快照可传 isolated-copy）
python D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\scripts\run_director.py init --task-dir D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\tasks\task_01_governance_board_ppt --run-dir <新运行目录>

# 2) 后台自动投喂中途冲突事件（--mode timer 按秒定时，适合 WorkBuddy 等外部产品；--mode stage 按 triggers/*.ready 信号，适合自研 POC）
python D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\scripts\run_director.py watch --run-dir <新运行目录> --mode timer --time-scale 1.0

# 3) 自动计算「交接信息完整率」与「冲突解决轮次」，并生成「协作返工率」大模型裁判提示词
python D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\score_metrics.py --task-dir D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\tasks\task_01_governance_board_ppt --log <新运行目录>/collab_log.jsonl --artifact <最终交付文件> --emit-judge-prompt <新运行目录>/judge_prompt.md --report-out <新运行目录>/metrics_partial.json

# 4) 将独立裁判大模型返回的 JSON 保存为 judge_output.json，合并输出最终三指标报告
python D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\score_metrics.py --task-dir D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\tasks\task_01_governance_board_ppt --log <新运行目录>/collab_log.jsonl --judge-output <新运行目录>/judge_output.json --report-out <新运行目录>/metrics_final.json
```

### 2. 跨目录使用注意事项
1. **切勿直接手动复制 `agent_workspaces/`**：其内部 `shared_workspace/` 是指向当前目录绝对路径的 Windows NTFS Junction，跨目录跑实验一律用 `run_director.py init` 克隆，脚本会自动新建干净目录联接，不污染原始基准。
2. **挂载隔离红线**：每个被测 Agent 只能挂载 `<run_dir>/agents/<role>/`，首轮指令发送 `<run_dir>/prompts/<role>.md`；严禁让任何 Agent 访问 `orchestration/`、`ground_truth/` 或 `task_spec.md`。
3. **日志字段对齐**：自研 POC / Baseline 或 WorkBuddy 导出的协作记录，按 `eval/LOG_FORMAT.md` 输出 `collab_log.jsonl`（必含 `round`、`from_role`、`to_roles`、`action`、`conflict_id`、`content`）即可直接自动评分。
4. **Task 01 底稿 PPT 说明**：`quarterly_governance_board_deck_v1.7_baseline.pptx` 原文件为精简 OOXML 包，微软 PowerPoint 首次打开提示修复属正常现象，点修复后即可正常展示，`python-pptx` 读写无异常。
