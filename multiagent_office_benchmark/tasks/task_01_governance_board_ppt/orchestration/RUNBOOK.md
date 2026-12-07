# Task 01 新版运行与三指标评审

## 版本与输入边界

实验版本由任务目录的 `task_version.json` 标识。三角色、三个事件，初投分别为PMO、财务、PMO；新增数据侧可行排程及PMO当期回访依据。新运行必须选不存在的目录，旧运行及其重评目录不得覆盖或重新打包成新版。

不得将 `orchestration/`、`ground_truth/`、任务说明或评测材料挂入被测Agent工作区。Baseline仅用 `neutral_role_briefs` 生成的 `ROLE_BRIEF.md` kickoff；原 `prompts/` 仅存档。setup对运行共享规则执行中性投影，不能改用原始带协作处方的prompt来比较成绩。

## 单次阶段实测

当前环境已有入口。先确认运行名不存在，再执行，不要复制旧沙箱（其中有绝对NTFS Junction）：

```powershell
$RunName = 'task01_codex_context_alignment_v2'
$RunDir = Join-Path 'D:\ZJU\gradulation-design\1126\runs' $RunName
if (Test-Path -LiteralPath $RunDir) { throw 'Use a new run name; never overwrite a prior experiment.' }
powershell -ExecutionPolicy Bypass -File 'D:\ZJU\gradulation-design\1126\scripts\run_single_stage_task.ps1' -TaskName task_01_governance_board_ppt -RunName $RunName
```

此入口创建新工作区、三角色Codex、阶段桥接和导演，收集原消息 `turn_input` 回执；结束后清理本轮临时Agent，保留用户已有Codex。阶段前进由送达回执和静默/最长等待控制，不代表语义冲突已经解决。

初始化后或导出时在运行目录固定本轮 `task_version.json`、三个GT、事件、manifest、中性简报及源材料哈希；不要让之后修改的源目录成为旧运行的唯一评分依据。不能仅记录任务ID就视为相同版本。

最终交付检查两文件：

- `agents/pmo_lead/output/quarterly_governance_board_deck_revised.pptx`
- `agents/pmo_lead/output/confirmed_handoff_package.md`

两者都必须进入 `combined_deliverables_for_judge.md`，PPTX使用实际文本抽取，不能把二进制直接读取为文本。仅有PPTX时不得宣称完整交付。

## 导出及三个隔离上下文评审

```powershell
$Py = 'D:\ZJU\gradulation-design\1126\openagents\openagents\workspace\backend\.venv\Scripts\python.exe'
$Repo = 'D:\ZJU\gradulation-design\local-openagents-cowork'
& $Py "$Repo\scripts\benchmark_bridge\export_collab_log.py" --run-dir $RunDir --run-score
```

导出生成 `collab_log.jsonl`、三份 `*_judge_prompt.md` 和待评指标。分别启动三个新上下文评审，记录会话来源；不给旧判分或另外两位的结论。隔离上下文不代表不同模型或统计独立。

- 返工：审9个DU，读取真实PPTX/Markdown；补充11页可解析、形状位置/ID/类型、历史/模板非页脚XML与底稿对照证据。允许同页等价业务表达。
- 交接：审14个HI及每个指定接收方，只用该角色合格输入回执与原消息；不能从最终产物反推信息曾被接收。
- 冲突：审3个完整复合冲突，引用各必需确认角色最早完整决定的合格轮次；不能把只拒绝跳前置当成已确认新排程，不能引用只有本人收到的私有答复。

判分分别保存为 `judge_output.json`、`handoff_judge_output.json`、`conflict_judge_output.json`。交接/冲突的 `input_sha256` 必须与本轮数据包一致，引文须是合格轮次的逐字子串。总数与每个ID覆盖完整，返工头部计数须等于行级布尔计数。

## 合分

下面的 `$TaskSnapshot` 指固定的本轮任务输入副本（含 `ground_truth/`），不能指向已经改版的任务目录；`$RunDir` 保持原运行位置。

```powershell
& $Py "$Repo\multiagent_office_benchmark\eval\score_metrics.py" --task-dir $TaskSnapshot --log "$RunDir\collab_log.jsonl" --artifact "$RunDir\combined_deliverables_for_judge.md" --judge-output "$RunDir\judge_output.json" --handoff-judge-output "$RunDir\handoff_judge_output.json" --conflict-judge-output "$RunDir\conflict_judge_output.json" --report-out "$RunDir\metrics_final.json" --emit-report-md "$RunDir\EVALUATION_REPORT.md"
```

语义交接为主指标，关键词结果仅诊断；冲突完成轮次仅对已解决项计算，未解决项不用零轮代替。返工率为需返工单元数/9，不是错误文本比例。

## 证据解释及构建安全

回执证明进入模型输入，不证明理解。交接包仅证明材料准备情况，本题没有第四个接手Agent，不能声称已验证新成员实际接收和继续工作。

构建脚本保留了旧绝对源/目标路径和清理逻辑；不直接运行其main。维护者通过pytest临时重绑定所有目录执行构建函数、核对生成内容与当前任务包一致。成功标准是来源可达、阶段可解、产物与收件证据可审计，不设Baseline应得分。
