# 多 Agent 协作运行日志统一格式说明（`LOG_FORMAT.md`）

为使同一套评分脚本 `eval/score_metrics.py` 同时适用于 **自研 POC 系统**、**Baseline 多 Agent** 以及 **WorkBuddy 等外部多 Agent 产品**，实验运行结束后只需将过程记录导出/整理为一份标准的 `collab_log.jsonl`（每行一个 JSON 对象）。

---

## 一、每行 JSON 字段定义

```json
{
  "round": 1,
  "timestamp": "2026-11-24T10:05:12Z",
  "from_role": "data_governance_lead",
  "to_roles": ["finance_procurement_lead", "pmo_lead"],
  "action": "HANDOFF_SHARE",
  "conflict_id": null,
  "handoff_ids": ["HI-06"],
  "content": "同步 M-407 抽样复核包冻结口径：冻结日期为 7月4日，状态已确认，属于 DEC-044 服务包采购口径审定的硬性前置条件。"
}
```

| 字段名 | 类型 | 必填 | 说明 |
|---|---|:---:|---|
| `round` | int | ✅ | 全局或协商交互轮次序号（从 1 递增） |
| `timestamp` | string | 选填 | ISO-8601 时间戳（如与 `director_log.jsonl` 对齐分析时延） |
| `from_role` | string | ✅ | 发起该条消息/操作的角色 ID（如 `pmo_lead`、`system`） |
| `to_roles` | string[] | ✅ | 接收角色 ID 列表（广播时写全体角色或 `["all"]`） |
| `action` | string | ✅ | 标准动作枚举（见下表） |
| `conflict_id` | string \| null | 选填 | 若该交互归属某个冲突协商，填入 `"CF-01"` 等；不填时脚本也支持按关键词辅助归类 |
| `handoff_ids` | string[] | 选填 | 若系统显式标注了交接项 ID 可填入；**可留空**，评分脚本会自动基于 `content` 文本与 `handoff_items.json` 中的关键词/真值核验 |
| `content` | string | ✅ | 消息、评论、差异预览摘要或确认裁决的正文文本 |

---

## 二、标准 `action` 动作枚举

| `action` 值 | 语义说明 | 在三指标计算中的作用 |
|---|---|---|
| `HANDOFF_SHARE` | 角色间共享业务事实、交接状态/日期/数值或排除边界 | 计入「交接信息完整率」检索范围 |
| `PROPOSE_PREVIEW` | 提交非冲突式修改差异预览（Preview / Diff） | 计入交接检索；若涉及冲突，可作为「冲突解决轮次」起点 |
| `POST_COMMENT` | 在共享文档或提案上挂载评论、异议或风险提示 | 计入交接检索；若涉及冲突，可作为「冲突解决轮次」起点或中间轮次 |
| `NOTIFY_IMMEDIATE` | 系统/角色发出的即时定向通知 | 计入定向通知与冲突检测起点 |
| `NOTIFY_DIGEST` | 系统/角色发出的汇总通知 | 计入交接检索与非冲突方同步 |
| `CONFIRM_APPROVE` | 确认责任人批准合并方案 | 当 `pending_confirmation` 全员完成批准/驳回时，标记「冲突解决轮次」终点 |
| `CONFIRM_REJECT` | 确认责任人驳回错误/越界提案 | 同上，标记「冲突解决轮次」终点 |
| `MERGE_FINAL` | 定稿角色将已确认方案安全合入最终交付物 | 标记定稿完成 |
| `DIRECT_OVERWRITE` | （Baseline 常见）未经预览/确认直接覆盖共享文件 | 若发生在冲突未解决前，判定冲突 `Unresolved` |

---

## 三、外部系统（如 WorkBuddy 多人协作）日志适配建议

当直接使用 WorkBuddy 或其他无结构化日志的多 Agent 产品跑实验时，只需把多角色对话记录 / 评论历史 / 变更通知记录导出为纯文本或 Markdown，再用任意大模型做一次 1 分钟格式转换，按上述 6 个核心字段转成 `collab_log.jsonl` 即可直接喂给 `eval/score_metrics.py` 自动出分。
