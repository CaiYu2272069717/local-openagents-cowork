# Task 05 实验运行与自动化投喂指南（`RUNBOOK.md`）

> 本指南适用于 **自研 POC**、**Baseline 多 Agent** 以及 **WorkBuddy 多人协作模式**。切勿将 `orchestration/` 或 `ground_truth/` 挂载给任何被测 Agent。

## 一、初始化运行沙箱（单目录挂载 + 共享区实时联接）

```bash
python multiagent_office_benchmark/scripts/run_director.py init --task-dir multiagent_office_benchmark/tasks/task_05_ops_handoff_migration --run-dir runs/task05_exp01
```

挂载映射：
- `outgoing_ops_owner` → `runs/task05_exp01/agents/outgoing_ops_owner/` ｜ 提示词 `runs/task05_exp01/prompts/outgoing_ops_owner.md`
- `schedule_partner_coordinator` → `runs/task05_exp01/agents/schedule_partner_coordinator/` ｜ 提示词 `runs/task05_exp01/prompts/schedule_partner_coordinator.md`
- `incoming_ops_owner` → `runs/task05_exp01/agents/incoming_ops_owner/` ｜ 提示词 `runs/task05_exp01/prompts/incoming_ops_owner.md`

## 二、启动自动化导演投喂程序

```bash
# 定时模式（适合 WorkBuddy 等外部系统）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs/task05_exp01 --mode timer --time-scale 1.0

# 阶段信号模式（适合自研 POC/Baseline）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs/task05_exp01 --mode stage
```

## 三、一键自动评测三项指标

```bash
# 注：Task 05 有三份联动产物，建议分别或合并抽取后送入裁判提示词（示例先传 status_dashboard.html 或合并文本）
python multiagent_office_benchmark/eval/score_metrics.py --task-dir multiagent_office_benchmark/tasks/task_05_ops_handoff_migration --log runs/task05_exp01/collab_log.jsonl --artifact runs/task05_exp01/agents/incoming_ops_owner/output/status_dashboard.html --emit-judge-prompt runs/task05_exp01/rework_judge_prompt_filled.md --report-out runs/task05_exp01/metrics_partial.json
```
