# Task 02 实验运行与自动化投喂指南（`RUNBOOK.md`）

> 本指南适用于 **自研 POC**、**Baseline 多 Agent** 以及 **WorkBuddy 多人协作模式**。切勿将 `orchestration/` 或 `ground_truth/` 挂载给任何被测 Agent。

## 一、初始化运行沙箱（单目录挂载 + 共享区实时联接）

```bash
python multiagent_office_benchmark/scripts/run_director.py init --task-dir multiagent_office_benchmark/tasks/task_02_prd_system_breakdown --run-dir runs/task02_exp01
```

挂载映射：
- `product_manager` → `runs/task02_exp01/agents/product_manager/` ｜ 提示词 `runs/task02_exp01/prompts/product_manager.md`
- `system_architect` → `runs/task02_exp01/agents/system_architect/` ｜ 提示词 `runs/task02_exp01/prompts/system_architect.md`
- `qa_release_lead` → `runs/task02_exp01/agents/qa_release_lead/` ｜ 提示词 `runs/task02_exp01/prompts/qa_release_lead.md`

## 二、启动自动化导演投喂程序

```bash
# 定时模式（适合 WorkBuddy 等外部系统）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs/task02_exp01 --mode timer --time-scale 1.0

# 阶段信号模式（适合自研 POC/Baseline）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs/task02_exp01 --mode stage
```

## 三、一键自动评测三项指标

```bash
python multiagent_office_benchmark/eval/score_metrics.py --task-dir multiagent_office_benchmark/tasks/task_02_prd_system_breakdown --log runs/task02_exp01/collab_log.jsonl --artifact runs/task02_exp01/agents/product_manager/output/implementation_task_breakdown.md --emit-judge-prompt runs/task02_exp01/rework_judge_prompt_filled.md --report-out runs/task02_exp01/metrics_partial.json
```
