# 自动化评分工具操作说明（`eval/`）

本目录用于对任意多 Agent 系统（自研 POC、Baseline 或 WorkBuddy 多人协作模式）在 5 个任务上的产出自动计算三项实验指标：**交接信息完整率**、**冲突解决轮次**、**协作返工率**。

---

## 目录文件

- `score_metrics.py`：自动计算冲突轮次，生成两项裁判提示词，并校验及合并裁判 JSON。
- `LOG_FORMAT.md`：统一的协作过程日志格式（`collab_log.jsonl`），把实验聊天/通知/确认记录整理成该格式即可评分。
- `rework_judge_prompt.md`：给独立裁判大模型使用的「协作返工率」标准化提示词模板。
- `handoff_judge_prompt.md`：给独立裁判大模型使用的「交接信息完整率」语义模板，只接受有源消息和接收记录的证据。

---

## 三步完成评分

以 Task 01（运行目录 `runs/task01_exp01`）为例，其余任务只需替换 `--task-dir` 和 `--artifact` 路径：

### 第 1 步：准备协作过程日志 `collab_log.jsonl`
- 自研 POC / Baseline：按 `LOG_FORMAT.md` 的字段（`round`、`from_role`、`to_roles`、`action`、`conflict_id`、`content`）输出 JSONL。
- WorkBuddy 等外部产品：导出多角色对话与评论记录后，转成同样的 JSONL 即可。

### 第 2 步：计算冲突轮次，生成两份独立裁判提示词

```bash
python multiagent_office_benchmark/eval/score_metrics.py \
  --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt \
  --log runs/task01_exp01/collab_log.jsonl \
  --artifact runs/task01_exp01/agents/pmo_lead/output/quarterly_governance_board_deck_revised.pptx \
  --emit-judge-prompt runs/task01_exp01/rework_judge_prompt_filled.md \
  --emit-handoff-judge-prompt runs/task01_exp01/handoff_judge_prompt.md \
  --report-out runs/task01_exp01/metrics_partial.json
```

运行后会立刻得到：
1. `metrics_partial.json`：包含**冲突解决轮次**及旧版关键词诊断，关键词命中率不是新版语义交接得分。
2. `rework_judge_prompt_filled.md`：脚本已自动提取出最终 PPT/Excel/Word/MD/HTML 的全部文本和表格，并与 `delivery_units.json` 拼装成可直接发送给大模型的完整提示词。

### 第 3 步：独立裁判判返工及交接语义，合并结果
1. 用独立于被测 Agent 的裁判审查两个提示词，分别保存 `judge_output.json` 和 `handoff_judge_output.json`。评审材料不要反馈给被测 Agent，也不要发给未经授权的外部服务。
2. 再次运行脚本合并三项指标：

```bash
python multiagent_office_benchmark/eval/score_metrics.py \
  --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt \
  --log runs/task01_exp01/collab_log.jsonl \
  --judge-output runs/task01_exp01/judge_output.json \
  --handoff-judge-output runs/task01_exp01/handoff_judge_output.json \
  --report-out runs/task01_exp01/metrics_final.json
```

语义交接看 `handoff_semantic`。缺少可评分的接收证据时，报告如实标记待评或不完整，不用关键词分填补。历史 Task 01 样例没有这些接收记录；不可将它的关键词得分与新版语义得分直接比较。
