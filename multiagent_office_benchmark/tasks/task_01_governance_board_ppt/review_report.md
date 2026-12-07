# Task 01 标杆任务独立审阅与整改报告（`review_report.md`）

## 2026-12-07 审计发现与修订范围

早期报告以下“全部修复”“100%扎实”和空跑结果均为历史记录，不能视作当前输入版本的验证结论。

本轮经五题对标及旧运行重评发现：CF-01的关键12:00解法到EV-02才出现；数据侧没有同等级加急可行性依据；PMO当前台账未确认7月20日仍有效；后续请求重复提供终局口径；说明仍残留旧8DU/12HI及单文件送评。

当前修订由独立主责私有依据支撑可行排程，事件只给其主责方先收，补齐当前回访及通知安排，更新真值和全部相关说明，保留真实待确认与执行状态。对标并未发现“多收件人或事件给参数”是任务一独有问题，故不以收件人数或低Baseline成绩判定公平。

代码/数据契约与实际运行证据以本次执行计划、定向测试日志、新运行冻结输入及三指标报告为准。交接包不能当作第四个接手角色已经接收或理解的证明；源规则的协作流程段也不能当作正式中性投喂后的实际输入。

历史审阅记录如下。

- **审阅对象**：`tasks/task_01_governance_board_ppt`（标杆任务）及 `SCHEMA.md`、`scripts/validate_task.py`
- **审阅方式**：独立审阅子智能体（`@oracle`）在不预设结论前提下，通读 `tasks.txt`、设计文档、`SCHEMA.md`、Task 01 全部 Markdown/JSON 文档，并用 Python 逐页逐单元格核对全部 `.pptx`（11 页）与 `.xlsx`（4 份）二进制文件内容。
- **审阅结论**：底层 PPTX/XLSX 数据事实与业务冲突设计 100% 扎实，但初版在**工作区反剧透隔离**和 **Schema 细节对齐**上暴露出 3 项高危/致命缺陷与 4 项中度改进点；**目前全部问题均已完成整改并通过二次自动化校验**。

---

## 一、致命 / 高危缺陷及整改闭环

| # | 严重度 | 独立审阅发现的问题 | 根因分析 | 已落地的整改措施 | 状态 |
|---:|---|---|---|---|---|
| 1 | **致命** | `workspace/shared/governance_material_rules.md` 提前剧透了各角色的私有业务日期与中途风控结论（如 `M-101 6月30日`、`M-205 7月3日`、`M-407 7月4日`、`M-206 8月第一周`、`RISK-118 7月12日前` 及 `AL-DOWNGRADE-06` 中的“黄色关注”），导致单靠 `shared/` 就能猜出大部分答案。 | 初版脚本直接照搬了原单 Agent Excel 中的 `版本与日期口径` 表到共享文件。 | 重写 `build_task_01.py`：将 `governance_material_rules.md` 第 2 节改为**通用日期转换格式规则**（使用虚构日期示例），清除第 3 节对“黄色关注”的剧透；将本期权威版本 `v1.8 当前` 与 `2026-07-01` 移入 `pmo_lead` 专属 Excel 的 `00_本期版本与资料口径决策` Sheet，使 `HI-03` 成为真正的跨角色交接。 | ✅ 已彻底修复 |
| 2 | **致命** | `workspace/events/EV-01~03_*.md` 文件末尾直接附带了 `系统应识别的关键矛盾点 / 预期协调裁决要点 / 预期拦截与处理要点`，将评测标准答案暴露在被测 Agent 可读目录中。 | 撰写事件模拟文件时混入了面向评测者的说明段落。 | 从 `EV-01`、`EV-02`、`EV-03` 中彻底删去全部评测提示与裁决答案，仅保留真实的业务邮件、并发草稿预览与批处理请求原文；同时在 `validate_task.py` 中新增**自动化反剧透关键词扫描**，杜绝后续 Tasks 02–05 重犯。 | ✅ 已彻底修复 |
| 3 | **高危** | `role_brief.md` 存在跨角色数据剧透（财务指令中提前写了数据治理持有的 `M-407 7月4日`）、未来事件穿越剧透（财务阶段 1 指令提前写了阶段 2 `EV-02` 的“黄色关注 / 8月第一周 / 7月12日前”结果）以及喂饭式交接答案。 | 初始角色指令过于细碎，替代了 Agent 自行解析专属 Excel 的过程。 | 重写全部 3 份 `role_brief.md`：只界定职责、权限、自有文件位置与协作原则，删除所有具体日期数值、他方私有数据及未来事件结果，迫使 Agent 真正读取 Excel、换算日期并响应中途事件。 | ✅ 已彻底修复 |

---

## 二、中度改进项与模板级加固（惠及 Tasks 02–05）

| # | 独立审阅建议 | 已落地的改进措施 | 状态 |
|---:|---|---|---|
| 1 | `HI-03` 原来源在 `shared/` 不构成真交接；`HI-01/02` 的下游影响说明需更清晰；12 项与 95% 阈值存在整数断层（11/12=91.7%）。 | ① `HI-03` 权威来源迁入 `pmo_lead` 专属 Excel（`validate_task.py` 新增硬校验：禁止任何 `HI` 的 `source_file` 落在 `workspace/shared/`）；② 细化 `HI-01/02` 对下游审校 Slide 7/8 的具体影响；③ 在 `SCHEMA.md` 与 `handoff_items.json` 中引入 `0 / 0.5 / 1` 半分细粒度打分并明确单任务与 5 题全集汇总阈值口径。 | ✅ 已完成 |
| 2 | `conflict_points.json` 中 `approver_role` 单值与 `pending_confirmation` 多角色列表不一致；`DU-05/06` 主责角色与 PPT 写入权限易混淆。 | ① 将确认人拆分为 `domain_approvers`（专业确认人列表）与 `final_merge_approver`（终稿合入人），并在 `validate_task.py` 中强制校验证明其并集被 `pending_confirmation` 全覆盖，明确冲突解决轮次以**全部确认人完成裁决**为终点；② 在 `SCHEMA.md` 与 `task_spec.md` 中明确 `DU.owner_role` 为内容起草与专业口径主责方。 | ✅ 已完成 |
| 3 | `按需订阅`（排除边界声明）与 `隔离`（敏感细节）在个别 Sheet 命名和 `pmo_internal_v19_backlog.md` 中有语义交叉。 | ① 将数据治理 Excel 的监控边界 Sheet 更名为 `仅监控观察项_按需订阅边界`，PMO 的排除表更名为 `版本与归档排除边界_按需订阅`；② 在 `pmo_internal_v19_backlog.md` 中补充真正的内部隔离细节（未签约候选站点名单与 22.5 万储备金估算），实现边界声明与敏感细节彻底解耦。 | ✅ 已完成 |
| 4 | 缺少阶段事件动态注入元数据与非冲突动作锚点；原 Excel 中 `M-206` 版本含大写 `V1.8 当前` 易引起匹配分歧。 | ① 新增 `workspace/events/manifest.json` 声明各事件的 `trigger_stage`、`initial_recipient_roles` 与 `injection_condition`，并在 `validate_task.py` 强制检查；② 在 `SCHEMA.md` 固化 7 个标准非冲突交互动作（`PROPOSE_PREVIEW`、`POST_COMMENT`、`NOTIFY_IMMEDIATE`、`NOTIFY_DIGEST`、`CONFIRM_APPROVE`、`CONFIRM_REJECT`、`MERGE_FINAL`）；③ 在 `HI-03`、`DU-01/08` 明确统一归一化为小写 `v1.8 当前`。 | ✅ 已完成 |

---

## 三、底层真实文件核查与二次校验结果

1. **原 11 页 PPTX 与 4 份改造 Excel 逐项核对（独立审阅验证）**：Slide 1–11 的标题、卡片、表格行数、时间线节点、页脚旧口径（`v1.7 草稿｜2026-06-12`）、Slide 10 历史归档（2025 北岸书屋等）及 Slide 11 模板占位表均与 `DU-01` ~ `DU-08` 100% 精确对应，无幻觉或错位。
2. **二次自动化校验**：整改后重跑 `build_task_01.py` 与升级版 `validate_task.py`（含反剧透扫描、`manifest.json` 校验、`HI` 非 shared 校验、确认人全覆盖校验与全部 Office 二进制文件解析校验），全部通过。

---

## 四、用户定调阶段提出的 4 项工程升级与闭环验证（SCHEMA v2）

在用户亲自对照 WorkBuddy 官方原题审阅 Task 01 后，针对“单目录挂载防作弊、外部多 Agent（含 WorkBuddy 多人模式）自动化运行、通用评测脚本与提示词、以及可执行 `instruction.md`”提出 4 项关键改进，已全部升级并端到端实测通过：

1. **物理单目录沙箱隔离**：将原统一 `workspace/` 重构为按角色独立的 `agent_workspaces/{pmo_lead, data_governance_lead, finance_procurement_lead}/`（每个目录自包含 `instruction.md`、`shared_baseline/`、`private_input/`、`inbox/`），任意单目录挂载型 Agent 物理上无法越界偷看他人台账。
2. **事件包外置 + 全自动导演投喂脚本**：将 `events/` 彻底移出工作区至 `orchestration/events/`（物理防剧透），新增 `scripts/run_director.py`（支持 `init --topology isolated|shared-hub` 一键克隆运行目录，以及 `watch --mode timer|stage` 自动向对应角色 `inbox/` 投喂事件）和 `orchestration/RUNBOOK.md`（涵盖自研 POC、Baseline 与 WorkBuddy 多人协作模式启动步骤）。
3. **对标 WorkBuddy 官方重塑 `instruction.md` 并内嵌纯文本私有信息**：废弃原 `role_brief.md`，按 WorkBuddy 官方干练、第二人称、强可执行风格重写三份 `instruction.md`，并将纯文本内部保密备忘直接内嵌至对应角色提示词，减少零散文件并杜绝文件系统外泄。
4. **补齐通用三指标评测套件 `eval/`**：新增 `eval/score_metrics.py`、`eval/rework_judge_prompt.md` 与 `eval/LOG_FORMAT.md`，并在临时沙箱完成端到端空跑自测（验证自动投喂 3 组事件、自动计算交接完整率 12/12 与冲突解决轮次 3/3、自动提取 11 页 PPTX 生成 11.7KB 返工率裁判提示词并汇总三指标报告）。
