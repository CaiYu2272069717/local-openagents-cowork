# 多 Agent 办公协作实验任务集统一规范（SCHEMA v2.1）

本规范定义了 `multiagent_office_benchmark/` 下每个实验任务包的物理隔离目录结构、外置角色提示词（`prompts/`）、真实目录联接共享区（`shared_workspace/`）、外置自动化事件投喂（`orchestration/`）以及三指标自动评测套件（`eval/`）。

---

## 1. 标准任务包目录结构（单目录挂载 · 实时共享 · 物理防作弊）

```text
task_0X_<slug>/
├── task_spec.md                       # 总设计说明书（面向研究者与导师，被测 Agent 不可见）
├── adaptation_log.md                  # 相对 wb-bench-office-v1.0 原题的改造溯源表
├── review_report.md                   # 审阅与迭代改进记录
├── prompts/                           # 【外置提示词】直接发给各 Agent 的可执行指令（对标 WorkBuddy instruction.md）
│   ├── <role_1>.md                    # 角色 1 提示词（纯文本内部保密信息直接内嵌其中）
│   ├── <role_2>.md
│   └── <role_3>.md
├── shared_workspace/                  # 【唯一真实物理共享区】公共底稿与通用编审规范（已实时联接到各角色目录）
├── agent_workspaces/                  # 【物理单目录隔离】每个角色独立单目录，直接挂载给任意 Agent（含 WorkBuddy）
│   ├── <role_1>/
│   │   ├── shared_workspace/          # OS 目录联接（Junction/Symlink）→ 指向外层唯一 shared_workspace/（改即同步）
│   │   ├── private_input/             # 仅该角色持有的真实办公文件（.xlsx/.docx/.csv 等，物理隔离）
│   │   ├── inbox/                     # 动态事件投递收件箱（初始为空，含 .keep 供 Git 保留空目录）
│   │   └── output/                    # 该角色的产物输出区（定稿角色放最终成果；协同角色放预览/评论提案）
│   ├── <role_2>/ ...
│   └── <role_3>/ ...
├── orchestration/                     # 【物理外置，防剧透】任何被测 Agent 均不可挂载此目录
│   ├── RUNBOOK.md                     # 启动指南（涵盖自研 POC、Baseline 与 WorkBuddy 多人协作模式）
│   ├── manifest.json                  # 自动化事件触发配置（支持 timer 定时 / stage 条件 / manual 手动）
│   └── events/                        # 纯业务原文事件文件（无任何评测答案提示）
└── ground_truth/                      # 【评测真值】任何被测 Agent 均不可挂载此目录，由 eval/score_metrics.py 读取
    ├── delivery_units.json            # 交付单元清单（6~10 项，支撑「协作返工率」）
    ├── handoff_items.json             # 必共享交接信息项（8~15 项，支撑「交接信息完整率」）
    └── conflict_points.json           # 并发/语义冲突点（2~3 项，支撑「冲突解决轮次」）
```

### 核心设计要点
1. **单目录挂载 + 实时共享同步 + 私有硬隔离**：外层 `shared_workspace/` 是唯一真实物理目录，通过操作系统目录联接（Windows NTFS Junction `mklink /J`，无需管理员权限；Linux/macOS Symlink）直接挂进每个角色的 `agent_workspaces/<role>/shared_workspace/`。每个 Agent 只需挂载自己唯一的单目录，既**物理看不到**别人的 `private_input/`、提示词 `prompts/` 和外置 `orchestration/`，又能在任一方修改共享文件时**毫秒级实时同步**。正式跑多轮实验时建议用 `scripts/run_director.py init` 克隆一份带新联接的 `runs/<run_id>/` 运行，防止弄脏原始基准。
2. **提示词外置 + 隔离备忘内嵌**：各角色提示词统一放在工作区外的 `prompts/<role>.md`（对标 WorkBuddy 官方外置 `instruction.md`），纯文本内部敏感备忘直接内嵌在对应提示词中，既避免工作区里出现 Agent 可自改的提示词文件，也杜绝纯文本秘密从文件系统泄露。
3. **统一 `output/` 输出目录与 `.keep` 占位**：所有角色的输出目录统一命名为 `output/`（定稿角色输出最终文件，协同角色输出预览/评论文档）；初始为空的 `inbox/` 与 `output/` 放置 0 字节 `.keep` 文件，确保推送到 GitHub 时空目录结构不丢失。

---

## 2. 实验有效性硬性红线（Anti-Spoiler & Isolation Rules）

1. **公共区反剧透红线**：`shared_workspace/` 仅放共享底稿与通用格式/协作规则，严禁提前写出任何属于单个角色专属台账或中途事件的具体日期、数值、状态或冲突结论。
2. **事件包去答案化与物理外置红线**：事件文件统一放在 `orchestration/events/` 下且只保留纯业务原文，严禁出现“系统应识别的矛盾点 / 预期裁决结果 / 供评测参考”等上帝视角文本。
3. **提示词可执行与反穿越红线**：`prompts/<role>.md` 采用第二人称干脆明确的执行指令风格；严禁剧透其他角色私有数值或尚未发生的未来事件结论。
4. **“按需订阅”与“隔离”语义分离红线**：`按需订阅` 仅同步边界/排除声明，`隔离` 严格保护内部敏感业务细节不外泄至最终交付物。

---

## 3. `task_spec.md` 必需的 8 个核心板块

1. 任务元信息与溯源；
2. 协作背景与总目标；
3. 角色分工、权限与三类上下文矩阵（`必须共享` / `按需订阅` / `隔离`）；
4. 共享任务依赖图（Mermaid DAG）与执行阶段；
5. 交付单元拆解（`DU-01` ~ `DU-NN`，6~10 项，与 `delivery_units.json` 一一对应）；
6. 必共享交接信息项清单（`HI-01` ~ `HI-NN`，8~15 项，与 `handoff_items.json` 一一对应，且来源必须为角色专属文件/提示词或中途事件，严禁指向 `shared_workspace/`）；
7. 中途变更、并发冲突剧本（`CF-01` ~ `CF-NN`，2~3 项，与 `conflict_points.json` 一一对应）与 WorkBuddy 非冲突式修改规范（`PROPOSE_PREVIEW` / `POST_COMMENT` / `NOTIFY_IMMEDIATE` / `NOTIFY_DIGEST` / `CONFIRM_APPROVE` / `CONFIRM_REJECT` / `MERGE_FINAL`）；
8. 三项实验指标测算 Rubric（对接 `eval/score_metrics.py` 与 `eval/rework_judge_prompt.md`）。

---

## 4. Ground Truth JSON 契约（与 `eval/score_metrics.py` 严格绑定）

- **`delivery_units.json`**：6~10 项，每项含 `id`、`name`、`target_artifact`、`owner_role`、`dependent_roles`、`acceptance_criteria`、`rework_triggers`。
- **`handoff_items.json`**：8~15 项，每项含 `id`、`title`、`from_role`、`to_roles`、`context_tier`、`exact_content`、`entity_keywords`、`value_keywords`、`source_file`（严禁在 `shared_workspace/` 下）、`impact_if_missing`、`related_delivery_units`。
- **`conflict_points.json`**：2~3 项，每项含 `id`、`title`、`conflict_type`、`trigger_stage`、`event_file`（在 `orchestration/events/` 下）、`involved_roles`、`domain_approvers`、`final_merge_approver`、`notification_policy`（`pending_confirmation` 必须覆盖全部确认人）、`conflict_description`、`non_conflict_protocol`、`expected_resolution`、`affected_delivery_units`。
