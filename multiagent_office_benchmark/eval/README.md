# 自动化评分工具操作说明（`eval/`）

本目录用于对任意多 Agent 系统（自研 POC、Baseline 或 WorkBuddy 多人协作模式）在 5 个任务上的产出自动计算三项实验指标：**交接信息完整率**、**冲突解决轮次**、**协作返工率**。

---

## 目录文件

- `score_metrics.py`：主评分脚本（自动算前两项指标 + 自动抽取交付物内容拼装大模型裁判提示词 + 合并终分报告）。
- `LOG_FORMAT.md`：统一的协作过程日志格式（`collab_log.jsonl`），把实验聊天/通知/确认记录整理成该格式即可评分。
- `rework_judge_prompt.md`：给独立裁判大模型使用的「协作返工率」标准化提示词模板。

---

## 三步完成评分

以 Task 01（运行目录 `runs/task01_exp01`）为例，其余任务只需替换 `--task-dir` 和 `--artifact` 路径：

### 第 1 步：准备协作过程日志 `collab_log.jsonl`
- 自研 POC / Baseline：按 `LOG_FORMAT.md` 的字段（`round`、`from_role`、`to_roles`、`action`、`conflict_id`、`content`）输出 JSONL。
- WorkBuddy 等外部产品：导出多角色对话与评论记录后，转成同样的 JSONL 即可。

### 第 2 步：运行脚本自动算「交接完整率 + 冲突轮次」，并生成「返工率裁判提示词」

```bash
python multiagent_office_benchmark/eval/score_metrics.py \
  --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt \
  --log runs/task01_exp01/collab_log.jsonl \
  --artifact runs/task01_exp01/agents/pmo_lead/output/quarterly_governance_board_deck_revised.pptx \
  --emit-judge-prompt runs/task01_exp01/rework_judge_prompt_filled.md \
  --report-out runs/task01_exp01/metrics_partial.json
```

运行后会立刻得到：
1. `metrics_partial.json`：已自动算好**交接信息完整率**（含每条 `HI-XX` 命中明细）和**冲突解决轮次**（含每个 `CF-XX` 是否解决、用了几轮、有没有违规直接覆盖）。
2. `rework_judge_prompt_filled.md`：脚本已自动提取出最终 PPT/Excel/Word/MD/HTML 的全部文本和表格，并与 `delivery_units.json` 拼装成可直接发送给大模型的完整提示词。

### 第 3 步：用独立大模型判返工，合并出最终三指标报告
1. 把 `rework_judge_prompt_filled.md` 里的内容发给独立的裁判大模型（如 Claude / GPT / DeepSeek 等，建议与被测模型区分），把模型返回的 JSON 保存为 `runs/task01_exp01/judge_output.json`。
2. 再次运行脚本合并三项指标：

```bash
python multiagent_office_benchmark/eval/score_metrics.py \
  --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt \
  --log runs/task01_exp01/collab_log.jsonl \
  --judge-output runs/task01_exp01/judge_output.json \
  --report-out runs/task01_exp01/metrics_final.json
```

最终在 `metrics_final.json` 里即可看到完整的三项实验指标汇总结果。
