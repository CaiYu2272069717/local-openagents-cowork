# 跨周运营状态迁移与三产物同步通用规范（共享基线）

## 一、目标交付范围（仅限三份目标文件）
本次跨周迁移的最终定稿产物包括三份相互联动的运营文件（由 `incoming_ops_owner` 在三方确认后统一写入 `output/`，或经确认合入共享基线并同步归档至 `output/`）：
1. `output/2026-W21_ops_report.md`（由 `01_reports/2026-W21_ops_report_template.md` 迁移更新）
2. `output/status_dashboard.html`（由 `02_dashboard/status_dashboard.html` 同步更新）
3. `output/week21_followups.txt`（由 `03_reminders/week21_followups_draft.txt` 校对更新）

## 二、通用迁移口径（具体事项状态与日期以各责任角色交接为准）
1. **来源优先级原则**：官方周历配置与上一周正式运营周报的优先级**严格高于**临时导出快照或草稿碎片；历史归档报告与已发送提醒仅作背景上下文，不可用来覆盖新周正式迁移口径。
2. **历史完成项不重开**：上一周已正式闭环的事项仅保留为历史背景说明，严禁重新打开为活跃待办或写入待发送提醒清单；无关设施噪音事项不得混入运营待办。
3. **看板 Text-First 三层同步**：HTML 看板更新重点在文本与数据绑定一致性，必须同时同步：① 可见 DOM 文本与摘要计数；② `data-item-id`、`data-state`、`data-target-section` 等 `data-*` 属性与提醒锚点；③ 内嵌 JSON（`chart-spec-status-mix` 与 `data-binding-map`）。严禁修改 `02_dashboard/assets/` 静态样式文件，不做视觉重绘或截图。
4. **受保护文件禁改红线**：任何历史周归档、历史已发提醒、日历配置源文件、静态样式资源及原始导出表均属只读保护文件，严禁原地篡改。

## 三、非冲突式协作约定（预览 → 评论/通知 → 确认 → 合入）
1. `incoming_ops_owner` 拥有最终三份交付物的定稿合入权（`MERGE_FINAL`）；`outgoing_ops_owner` 与 `schedule_partner_coordinator` 通过在各自 `output/` 输出交接包、修改预览（`PROPOSE_PREVIEW`）与评论（`POST_COMMENT`）参与协同，禁止静默覆写。
2. 若发现过期导出快照与上周正式周报冲突、提醒日期撞上非会议日、外部审批状态被误判或三份产物口径脱节，须即时通知（`NOTIFY_IMMEDIATE`）相关专业确认人共同确认后再合入。
3. 请持续留意各自 `inbox/` 中动态投递的新协同提案或异常提醒。
