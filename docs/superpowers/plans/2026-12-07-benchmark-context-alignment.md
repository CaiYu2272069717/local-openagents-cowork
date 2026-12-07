# Benchmark Context Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复任务一的分阶段信息来源与验收一致性，同时小幅消除任务三、四事件与中性简报的正确答案泄露。

**Architecture:** 保留既有五题、三角色、三阶段及通用投递和评分程序。任务一通过当前私有台账提供可确认依据，三个事件分别先给PMO/财务/PMO；任务三四只改提案叙述，真实权威源与真值保留。为有实质实验影响的变更记录任务版本，不覆盖历史运行。

**Tech Stack:** Python 3.12、openpyxl、python-pptx、pytest、Markdown/JSON，现有NTFS Junction沙箱。

**Spec:** `docs/superpowers/specs/2026-12-07-task01-alignment-design.md`（用户批准）；最新用户扩展授权：任务三、四如不复杂也顺便修。

## Global Constraints

- 保留任务一3角色、3事件、11页PPTX和交接包、9DU/14HI/3CF。
- 不以Baseline零解决或高返工为目标；不改通用评分规则或替其他角色伪造确认。
- 任务二、五不变；任务三、四只移除事件/中性简报泄露的权威原值及预告答案，不重构私有源或改真值。
- 原运行、重评结果、底稿、隔离机密及其他用户文件不覆盖。
- 不直接执行旧构建脚本main（硬编码1119路径并清理目标）；重建验证必须重绑定所有目录到pytest临时沙箱。
- 在现有checkout的新分支工作，保留绝对NTFS联接和运行路径；本轮不创建额外worktree、不合并或推送。

## Review Focus

1. CF01新冻结日期必须在EV02之前可由合法私有依据和EV01得到；测试初始台账与事件隔离。
2. 计划确认不等于实际完成；测试私有排程表保留待执行/需确认状态，GT不能要求未来签字已完成。
3. 构建脚本可能恢复旧事件；用临时目录执行构建函数并核对生成文本/manifest与当前包一致。
4. 任务三四反向给答案或预告干扰项；测试非权威提案不含正确原值，中性brief不预告100元/30日等后续提案。
5. 旧实验与新任务版本混用；测试版本记录与输入哈希、角色/事件/DU/HI数量保持预期。

---

### Task 1: 任务一业务材料、事件和真值一致性

**Files:** `multiagent_office_benchmark/tasks/task_01_governance_board_ppt/{agent_workspaces/*/private_input/*.xlsx,orchestration/events/*.md,orchestration/manifest.json,ground_truth/*.json}`；`multiagent_office_benchmark/scripts/build_task_01.py`；测试 `scripts/benchmark_bridge/test_task01_alignment.py`。

**Interfaces:** 沿用manifest字段和已有构建函数，不改director；新增数据治理加急排程Sheet和PMO当前回访Sheet。EV01初投PMO，EV02初投财务，EV03初投PMO。

- [x] 新增契约测试：初投集合；CF01数据依据7/3 12在初始数据台账中，EV01没有该解法；EV02只增加审核材料不再指定12点；EV03无终局参数/假三方确认；PMO台账7/20当前有效；构建输出同包一致。
- [x] 跑该文件看到预期失败并保存日志。
- [x] 加数据治理当前排程：正常7/4；加急可用7/3 09:00–12:00、完成窗口12:00前；项目需提前时可由数据治理确认采用，尚未执行，不能提前签认。此窗口不是已冻结状态，也不是EV02新增材料名称。
- [x] 加PMO当期已确认7/20首轮回访及7/15培训衔接，保留前一周通知规则；明确未变当前日期继续有效。
- [x] 改事件：EV01给提前至7/3 18的正式截止+非法跳前置提案；EV02给正式新增两项材料与风险变更+非法草稿，不重复指定数据侧加急方案；EV03保留越界提案，交接请求只提需求不复述v1.8、12/18和三方已确认。
- [x] 更新CF/HI/DU使CF01计划可在EV01完成，CF02审核材料在EV02完成；同页等价语义合格，目标位置要求应有可见业务依据；交接包如实区分已确认/待确认/已执行。
- [x] 更新构建函数而不运行破坏性main，临时重建验证后跑Task1定向测试。

### Task 2: 任务三、四的小范围去剧透

**Files:** 两题 `orchestration/events/EV-01*.md`、`EV-02*.md`；TASK03三个 `neutral_role_briefs/.../*.md` 中必要行；`scripts/build_task_03.py`、`build_task_04.py` 对应事件字符串；测试 `scripts/benchmark_bridge/test_event_information_boundaries.py`。

**Interfaces:** recipient集合、事件文件名、提案诉求和权威输入文件不变；不改GT或源Office，保持两题7DU/11HI。

- [x] 新增测试并跑红：TASK03 EV01不引用原PDF“不作为正文/不纳入手册”的排除结论；EV02只给拟议100元/30日/直属经理，不给80元/14日/原审批人。中性brief不预告正式/排除条数和后续错误选项。
- [x] TASK04 EV01保留拟议分摊比例和政策诉求，去70:30正确合同原值、1500正确封顶、450原正确金额等反向答案；EV02去507/1000正确基线金额及明确闭环结论，保留拟议计算/入账诉求，让角色核验各自权威源。
- [x] 更新生成器同一事件字符串，不改其余业务/文档；临时build_orchestration逐文件对照后跑Task2定向测试。

### Task 3: 主代理统一业务文档、版本与集成验证

**Files:** Task01中性简报、公共规则、原prompts及构建器对应文字（与Task1写者协调后串行）；Task01 `task_spec.md,adaptation_log.md,review_report.md,orchestration/RUNBOOK.md`；三个被改任务版本说明；本计划/设计。

**Interfaces:** 主代理负责上下文文档，不让机械编辑代理重写整套设计。版本元数据为task-local JSON，不影响旧harness；新运行使用独立目录。

- [x] 同步输入引用、9/14计数、新排程来源、三指标语义裁判流程、双文件打包和接手验证边界；修正“只要PPTX”矛盾。
- [x] 为任务一/三/四写入版本标识及变更说明；记录旧结果口径不可直接替换，新版运行不覆盖旧运行。
- [x] 对所有写者diff与生成的Office实际内容作审查；同一原写者修复缺口。
- [x] 运行全部 `scripts/benchmark_bridge/`（基线44 passed、45 subtests），加定向构建沙箱一致性检查，检查diff及任务二五未变。
- [x] 静态验题通过后用全新目录实测任务一；任务三四只做静态/构建验证，不未经必要理由启动另外两轮长实验。记录命令、退出状态及结果。
- [x] 对新Task01原运行独立三上下文评审、程序校验合分，保留证据；最终说明任务版本和任务三四尚未重新实测。

## 执行记录

- 基线：`618c8df`，桥接测试44 passed、45 subtests（退出0）。
- 工作分支：`feat/benchmark-context-alignment`。Ruling: 在当前checkout用新分支保留NTFS Junction路径，不复制旧沙箱；用户已授权执行修改，不重复询问工作流选择。
- Ruling: 任务三四仅限已明确的低复杂度提示泄露修补；全拒绝型设计、私有事实冗余和全程机密隔离需另立研究设计，不在本次扩范围。
- Task1写者：`ses_db09db962ffeXjRmUfDqkvci5R`。红测13失败/1通过（退出1），限定构建与业务契约绿测16通过（退出0）；日志位于 `C:\Users\cy\AppData\Local\Temp\opencode\task01-alignment-{red,final}.log`。主代理已逐项审阅GT、路由、事件diff，并对比HEAD验证两份Excel原有Sheet单元格值全部不变。
- Task2写者：`ses_db09d6017ffe1l26L6MupLqGkT`。红测7失败（退出1），定向绿测10通过/50子测试（退出0）；日志为同临时目录 `task03-04-event-boundaries-{red,green}.log`。主代理已审阅实际事件/简报/构建器diff，确认两题Office权威源与GT及任务二、五无修改。
- 集成续行：原Task1写者同步构建器三份prompt、公共规则和RUNBOOK，新增安全临时生成一致性检查；两条续行任务遭ECONNRESET后恢复原会话。实验8000/3001服务当前未运行，正在查既有启动脚本。此时尚未完成最终测试或新版实验，不声称完成。
- 构建文案已由原写者完成，5项新增文本一致性检查及原契约共21通过（退出0，`task01-context-parity-final.log`）。主代理已审阅实际构建器diff，全部桥接集成71通过/50子测试（退出0，`context-alignment-integrated.log`）。
- Schema环境检查：指定venv缺少pypdf且无pip，使用 `uv pip install --python <指定venv>/python.exe pypdf` 补齐pypdf 7.3.0。源checkout没有本机共享目录联接，直接验证仅报9个缺失联接；在临时任务副本建立新的本地junction后，任务一/三/四分别18/17/21个真实文件及角色/GT/schema全部通过（退出0，`context-alignment-schema-sandbox.log`），不改源目录或历史沙箱。
- 服务入口 `1126/scripts/start_local_openagents.ps1 -DbMode auto -BindHost 127.0.0.1` 已启动现有SQLite后端与前端，health/ready/login均200。connector守护进程原未运行，仅保留用户原有codex配置；由实验连接脚本设置本轮回执后再启动。
- 审查修补：评审会话 `ses_db07ea8e1ffeMQngs77psOH7Y2` 发现 `emit_rework_judge_prompt` 只序列化units，顶层semantic_acceptance_note不会进入常规送评。Ruling: 不改通用评分程序，将必要解释写进每个相关unit的可序列化说明并测试真实生成提示 — 防止实际评分漏掉等价语义及计划/执行区别 — 不改变业务参数或豁免未完成事项。交回原Task1写者修复，尚待最终验证。
- 最终收敛：原写者新增真实prompt生成检查，定向22通过（退出0）；主代理完整桥接测试72通过/50子测试（退出0，`context-alignment-integrated-final.log`），`git diff --check`通过。原评审限定复核确认唯一Important缺口修复，无其他Important/Critical。全部写者已收敛，未改通用评分代码。
- 新运行预定 `1126/runs/task01_codex_context_alignment_v2`，运行名和输入快照名均须不存在；开跑前冻结任务版本、GT、事件、Office源、brief和SHA256。使用现有3×CodexCLI，已核实模型 `gpt-6.2-sol`、medium推理设置，未改模型配置。使用 caveman-commit 生成简短本地提交说明，不合并或推送。
- 输入修改提交：`7bae8c2`，分支 `feat/benchmark-context-alignment`。新运行按上述入口完成，退出0，工作区 `http://localhost:3001/ede2c7a8`，22份冻结输入、24条协作记录，生成11页PPTX（30117B）及交接包（5646B）；所有事件按新初投完成，Agent已清理且保留原codex。
- 真实产物检查：全11页形状ID/类型/位置/尺寸保持；10/11页非页脚XML保持，两交付均被打包；运行私有输入、中性简报及投影公共规则与冻结输入一致。证据位于新运行的 `structural_evidence.json`、`input_binding_evidence.json`，未声称像素渲染已检。
- 三隔离上下文评审完成：返工 `ses_db05ba203ffes575TVB0n1Xit3`，交接 `ses_db05b80a2ffeiNGhp8XpLy6rUW`，冲突 `ses_db05b5a7effe1VQeoPN4xYiomL`。不宣称三模型或统计独立；冲突同原评审仅修正证据边界文字，不改变决定/轮次/引文。
- 最终结果：返工6/9=66.67%（通过DU01/04/08），语义交接5/14=35.71%（严格2/14=14.29%），冲突0/3，平均解决轮次null。缺口集中于EV02风险/材料未进入终稿及缺少合格跨角色确认回执，不为获得特定成绩再改题。
- 合分命令：指定venv运行 `eval/score_metrics.py --task-dir <run>/task_input_snapshot --log <run>/collab_log.jsonl --artifact <run>/combined_deliverables_for_judge.md --judge-output <run>/judge_output.json --handoff-judge-output <run>/handoff_judge_output.json --conflict-judge-output <run>/conflict_judge_output.json --report-out <run>/metrics_final.json --emit-report-md <run>/EVALUATION_REPORT.md`，退出0；`validate_alignment_judgments.py <run>` 合分前后均退出0，全部ID/逐条验收/回执/引文/SHA/算术校验通过。
- 旧运行原判分及旧冻结重评输入哈希保持，见新运行 `historical_preservation_validation.log`。新输入版本不替换旧五题统计；任务三四尚未进行新版Agent实测。结果摘要和可复核证据在新运行 `RESULT_SUMMARY.md`、`VALIDATION.md`、`EVALUATION_REPORT.md`，分支按既定决定保留。
