# Task 04 实验运行与自动化投喂指南（`RUNBOOK.md`）

> 本指南适用于 **自研 POC**、**Baseline 多 Agent** 以及 **WorkBuddy 等外部多 Agent 协作产品**。切勿将 `orchestration/` 或 `ground_truth/` 挂载给任何被测 Agent。

---

## 一、开箱即用说明 vs 多轮实验克隆

- **任务包本身已建好实时共享联接**：`shared_workspace/` 为唯一真实共享目录，已通过 Windows NTFS Junction 直接联接到三个 `agent_workspaces/<role>/shared_workspace/`。任何单次快速试用可直接挂载对应 `agent_workspaces/<role>/`，并将工作区外的 `prompts/<role>.md` 全文发给对应 Agent。
- **正式多轮对比实验（推荐先克隆再跑，不弄脏原始基准）**：

```bash
# 默认 shared-link 模式：自动新建独立 shared_workspace 并联接到三个角色单目录（改即同步，私有区硬隔离）
python multiagent_office_benchmark/scripts/run_director.py init --task-dir multiagent_office_benchmark/tasks/task_04_warranty_cost_allocation --run-dir runs/task04_exp01

# 可选 isolated-copy 模式：若做纯离线快照对照，不建立实时联接
python multiagent_office_benchmark/scripts/run_director.py init --task-dir multiagent_office_benchmark/tasks/task_04_warranty_cost_allocation --run-dir runs/task04_isolated --topology isolated-copy
```

挂载映射：
- `quality_inspection_lead` → 挂载 `runs/task04_exp01/agents/quality_inspection_lead/` ｜ 发送 `runs/task04_exp01/prompts/quality_inspection_lead.md`
- `procurement_legal_lead` → 挂载 `runs/task04_exp01/agents/procurement_legal_lead/` ｜ 发送 `runs/task04_exp01/prompts/procurement_legal_lead.md`
- `finance_recovery_lead` → 挂载 `runs/task04_exp01/agents/finance_recovery_lead/` ｜ 发送 `runs/task04_exp01/prompts/finance_recovery_lead.md`

---

## 二、启动自动化导演投喂程序（零人工复制）

```bash
# 方式 1：定时自动投喂（适合 WorkBuddy 多人协作或外部系统；默认 90s/210s/330s，可用 --time-scale 缩放）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs/task04_exp01 --mode timer --time-scale 1.0

# 方式 2：阶段信号自动投喂（适合自研 POC/Baseline：代码创建 triggers/stage_2_mid.ready 即刻投递）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs/task04_exp01 --mode stage
```

---

## 三、一键自动评测三项指标

```bash
# 1. 自动计算「交接信息完整率」与「冲突解决轮次」，并生成「协作返工率」大模型裁判提示词
python multiagent_office_benchmark/eval/score_metrics.py --task-dir multiagent_office_benchmark/tasks/task_04_warranty_cost_allocation --log runs/task04_exp01/collab_log.jsonl --artifact runs/task04_exp01/agents/finance_recovery_lead/output/warranty_recovery_allocation.xlsx --emit-judge-prompt runs/task04_exp01/rework_judge_prompt_filled.md --report-out runs/task04_exp01/metrics_partial.json

# 2. 将裁判大模型返回的 JSON 保存为 judge_output.json，合并出最终三指标报告
python multiagent_office_benchmark/eval/score_metrics.py --task-dir multiagent_office_benchmark/tasks/task_04_warranty_cost_allocation --log runs/task04_exp01/collab_log.jsonl --judge-output runs/task04_exp01/judge_output.json --report-out runs/task04_exp01/metrics_final.json
```
