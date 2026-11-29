# 系统设计：Community Ops Console — Request Triage Architecture

> 文档状态：公开设计草案 0.7  
> 设计范围：请求分流、重复项提示、人工合并、队列分派、通知节流、状态归档  
> 注意：本文中的 module、API、event、data object 名称均为本文档中的示例化公开标识，不指向真实服务。

## 1. 设计原则

- 使用小模块和事件边界，而不是把所有逻辑放进一个单体 handler。
- 所有外部触达仅建模为内部事件或占位任务；不得在本设计中依赖真实邮件、短信、CRM、工单系统或私有账号。
- 重复项识别只提供候选提示，不自动合并、不自动关闭。
- 合并、撤销合并、分派和状态变更必须可审计，但审计字段要遵守匿名和私密联系方式边界。
- 旧字段 `legacy_label` 与新字段 `componentKey` 有 60 天兼容窗口。

## 2. 模块划分

| Module | 责任 | 关键输入 | 关键输出 | 备注 |
|---|---|---|---|---|
| RequestIntake | 接收创建请求命令、校验字段、初始化状态和可见性 | `CreateRequestCommand` | `HelpRequest`, `RequestCreated` | 匿名提交默认 `pending_review` |
| FingerprintService | 基于标题、组件提示和描述片段生成重复候选 | `HelpRequest`, `ComponentProfile` | `TriageFingerprint`, `DuplicateCandidate[]` | 不负责自动合并 |
| TriageQueue | 维护协调员队列、筛选视图、待补充/超时/待归档 buckets | `HelpRequest`, `TriageFingerprint`, `EscalationSignal` | queue buckets | 视图允许后台刷新 |
| AssignmentRouter | 根据 `componentKey` 和 `QueueMapping` 分派维护者队列 | `HelpRequest`, `QueueMapping` | `AssignmentRecord`, `RequestAssigned` | 需要处理 `needs_manual_mapping` |
| MergeAuditLog | 记录合并、撤销合并、订阅迁移依据和审计字段 | merge commands, undo commands | `MergeAuditEntry`, `RequestMerged` | 先写审计再发事件 |
| NotificationLimiter | 对站内通知和邮件占位事件做节流 | event stream, `NotificationBudget` | allowed/suppressed notification intent | 不能回滚核心状态变更 |

## 3. API / Command 草案

| ID | API / Command | Caller | 说明 |
|---|---|---|---|
| API-01 | `POST /requests` | 社区成员或公开表单 | 创建请求；匿名提交进入 `pending_review`。 |
| API-02 | `PATCH /requests/{id}/triage` | 值班协调员 | 更新组件、优先级、重复项判断和公开备注。 |
| API-03 | `POST /requests/{id}/assign` | 值班协调员 | 分派到维护者队列并写入 `assignmentId`。 |
| API-04 | `POST /requests/{id}/merge` | 值班协调员 | 把当前请求合并到主请求，必须提供人工确认原因。 |
| API-05 | `POST /requests/{id}/merge-undo` | 值班协调员 | 撤销最近一次合并，保留原审计链。 |
| API-06 | `POST /requests/{id}/reopen` | 成员或协调员 | 在允许窗口内重新打开请求；匿名请求策略待定。 |
| API-07 | `GET /triage/queues` | 协调员视图 | 返回新请求、待补充、疑似重复、超时、待归档 buckets。 |
| API-08 | `POST /exports/triage-summary` | 协调员或运营管理员 | 生成当前筛选结果 Markdown 摘要，不做 CSV 或 BI。 |

## 4. Event 草案

| ID | Event | 生产者 | 消费者 | 注意事项 |
|---|---|---|---|---|
| EVT-01 | `RequestCreated` | RequestIntake | FingerprintService, TriageQueue | 创建后发布；不包含私密联系方式。 |
| EVT-02 | `FingerprintGenerated` | FingerprintService | TriageQueue, Observability hooks | 可异步到达，视图需显示刷新中状态。 |
| EVT-03 | `RequestAssigned` | AssignmentRouter | NotificationLimiter, TimeoutMonitor | 分派成功后发布。 |
| EVT-04 | `RequestMerged` | MergeAuditLog | SubscriptionMover, TriageQueue | 审计写入成功后发布。 |
| EVT-05 | `RequestNeedsInfo` | TriageQueue or maintainer action | NotificationLimiter, TimeoutMonitor | 5 天后策略未定。 |
| EVT-06 | `RequestResolved` | maintainer action or member confirmation | ReopenPolicy, ArchiveWorker | 成员确认解决与维护者标记解决需要区分。 |
| EVT-07 | `EscalationReminderCreated` | TimeoutMonitor | NotificationLimiter, TriageQueue | 48h 首响和 72h 已分派无更新是不同规则。 |
| EVT-08 | `NotificationSuppressed` | NotificationLimiter | Observability hooks | 用于节流计数，不代表请求失败。 |

## 5. 数据 / 状态对象

| Object | 关键字段 | 说明 |
|---|---|---|
| HelpRequest | `id`, `status`, `componentKey`, `legacyLabel`, `submitterVisibility`, `fingerprintId`, `primaryRequestId`, `assignmentId`, `reopenUntil` | 主请求状态对象，兼容旧标签读取。 |
| TriageFingerprint | `id`, `requestId`, `normalizedTitle`, `componentHint`, `similarityScore`, `candidateIds`, `createdAt` | 仅用于候选提示；不决定自动合并。 |
| QueueMapping | `componentKey`, `maintainerQueue`, `effectiveFrom`, `isActive`, `legacyLabelAliases` | 配置变更不能影响已分派请求。 |
| AssignmentRecord | `assignmentId`, `requestId`, `maintainerQueue`, `assignedAt`, `assignedByRole`, `firstMaintainerUpdateAt` | 支持 72h 无更新监控。 |
| MergeAuditEntry | `sourceRequestId`, `targetRequestId`, `reason`, `operatorRole`, `subscriptionMoved`, `privateFieldsExcluded` | 不存成员私密联系方式。 |
| NotificationBudget | `requestId`, `recipientBucket`, `kind`, `windowStart`, `sentCount`, `suppressedCount` | 节流按请求和 recipient bucket 组合计算。 |
| ReopenWindow | `requestId`, `resolvedAt`, `reopenUntil`, `reopenedByRole`, `archiveEligibleAt` | 支持 7 天重开窗口和归档。 |

## 6. 状态流

```mermaid
stateDiagram-v2
  [*] --> pending_review
  pending_review --> open_triage: coordinator approves or non-anonymous request
  pending_review --> withdrawn: submitter withdraws before assignment
  open_triage --> assigned: coordinator assigns queue
  open_triage --> merged: coordinator confirms duplicate
  open_triage --> needs_manual_mapping: legacy label cannot map
  assigned --> needs_info: maintainer asks member
  needs_info --> assigned: member provides info
  assigned --> resolved_pending_archive: member confirms or maintainer marks resolved
  resolved_pending_archive --> open_triage: reopen within window
  resolved_pending_archive --> archived: archive worker after reopen window
```

状态备注：`merged` 请求本身不再作为独立队列项处理，但审计和订阅关系仍需可追踪。`withdrawn` 只适用于尚未分派请求；已分派请求的撤回应追加意图并等待协调员处理。

## 7. 依赖边候选

| ID | From | To | 理由 |
|---|---|---|---|
| DEP-01 | RequestIntake | FingerprintService | 请求创建并有基础字段后才能生成指纹。 |
| DEP-02 | RequestIntake | TriageQueue | 队列视图依赖初始状态和字段校验。 |
| DEP-03 | FingerprintService | TriageQueue | 协调员需要看到疑似重复候选。 |
| DEP-04 | QueueMapping migration | AssignmentRouter | 分派必须读取 `componentKey` 和旧标签兼容映射。 |
| DEP-05 | AssignmentRouter | RequestAssigned event | 分派记录写入后才能发布分派事件。 |
| DEP-06 | RequestAssigned event | NotificationLimiter | 分派通知需要先通过节流预算。 |
| DEP-07 | RequestAssigned event | TimeoutMonitor | 分派后才计算 72 小时无维护者更新。 |
| DEP-08 | MergeAuditLog | RequestMerged event | 审计写入成功后才能发布合并事件。 |
| DEP-09 | RequestMerged event | SubscriptionMover | 订阅迁移依赖合并事件。 |
| DEP-10 | MergeUndoPolicy | MergeAuditLog | 撤销合并需要追踪原合并关系和订阅迁移。 |
| DEP-11 | ComponentProfile seed | FingerprintService | 组件词表有助于降低跨组件误合并。 |
| DEP-12 | NotificationLimiter | EscalationReminderCreated | 升级提醒也要受节流限制。 |
| DEP-13 | ReopenPolicy | ArchiveWorker | 7 天重开窗口结束后才能归档。 |
| DEP-14 | Observability hooks | TimeoutMonitor | 首响、分派后无更新、节流抑制等指标依赖事件埋点。 |
| DEP-15 | ManualMappingQueue | AssignmentRouter | 无法映射旧标签时不得自动分派。 |

## 8. 迁移 / 兼容

- MIG-01：`legacy_label` 读取保留 60 天；写路径只接受 `componentKey`。
- MIG-02：历史请求没有 `fingerprint` 时不批量回填，只在被协调员打开时懒生成。
- MIG-03：旧状态 `closed` 映射为 `archived`，但最近 7 天内关闭的请求需要补充 `reopenUntil`。
- MIG-04：旧配置中的队列别名需要导入 `QueueMapping.legacyLabelAliases`，冲突别名进入人工映射清单。

## 9. 可观测性

| ID | 观测点 | 口径 |
|---|---|---|
| OBS-01 | `request_created`, `fingerprint_generated`, `request_assigned`, `request_merged` counters | 按事件成功发布计数。 |
| OBS-02 | coordinator view latency | P95 需要低于 900ms，重复项后台刷新不计入阻塞加载。 |
| OBS-03 | first response latency | 48h 首响规则使用协调员首次公开响应，不等同于维护者第一次更新。 |
| OBS-04 | assigned stale ratio | 分派后 72h 无维护者更新占比，维护窗口事件单独 tag。 |
| OBS-05 | notification suppressed count | 按 `requestId + recipientBucket + kind` 汇总。 |
| OBS-06 | manual mapping queue size | 旧标签无法映射时进入人工映射队列，不能静默丢弃。 |

## 10. 错误处理

- ERR-01：`POST /requests/{id}/merge` 如果目标请求已归档，应返回可恢复错误并提示先 reopen。
- ERR-02：通知占位事件失败不得回滚分派或合并，但要写入可重试 notification intent。
- ERR-03：`componentKey` 缺失且 `legacy_label` 无法映射时，`AssignmentRouter` 必须拒绝自动分派并写入 `needs_manual_mapping`。
- ERR-04：`POST /requests/{id}/reopen` 如果超过 `reopenUntil`，应返回明确错误，不能重新打开归档请求。
- ERR-05：合并撤销时如果订阅迁移状态不完整，必须保留人工修复任务，不能删除审计链。

## 11. 测试说明

| ID | 测试方向 | 覆盖点 |
|---|---|---|
| TEST-01 | request creation contract tests | 必填字段、匿名状态、`RequestCreated` 不含私密联系方式。 |
| TEST-02 | duplicate candidate tests | 跨组件相似标题只提示不合并，保守阈值可配置。 |
| TEST-03 | merge and undo audit tests | 合并前后审计、订阅迁移、撤销恢复、私密字段排除。 |
| TEST-04 | assignment routing tests | `componentKey`、旧标签别名、无法映射进入 `needs_manual_mapping`。 |
| TEST-05 | notification throttling tests | 同请求同类提醒 24h 不超过 2 次，同时考虑 recipient bucket。 |
| TEST-06 | timeout monitor tests | 48h 首响提醒与 72h 已分派无更新监控分开验证。 |
| TEST-07 | reopen/archive tests | 7 天窗口、窗口内 reopen、窗口后 archive、旧 `closed` 迁移。 |
| TEST-08 | coordinator view tests | buckets 准确、后台刷新状态、P95 加载口径。 |

## 12. 已知冲突 / 歧义

| ID | Type | 描述 | 设计处理建议 |
|---|---|---|---|
| CONFLICT-01 | privacy/audit tension | PRD 要求匿名请求可提交且状态变更可审计，但审计不能暴露成员私密联系方式。 | 任务拆解应包含审计最小字段和可见性测试，不应扩大审计字段。 |
| CONFLICT-02 | monitoring-rule mismatch | PRD 有 48h 无人首响升级，设计还有 72h 已分派无维护者更新；两者容易混淆。 | 应拆成两个监控规则或至少在任务中明确区分。 |
| CONFLICT-03 | resolution semantics | PRD 把成员确认解决作为关键指标，设计允许维护者标记 resolved。 | 需要区分 `RequestResolved` 来源，指标不能把自动归档当成员确认。 |
| AMBIG-01 | product policy | `needs_info` 超过 5 天后的处理归属未定。 | 任务应标记为开放问题或 gated policy task。 |
| AMBIG-02 | anonymous reopen | 匿名请求是否允许成员侧重新打开未定。 | 任务应避免直接实现身份校验假设。 |
| AMBIG-03 | export audit scope | Markdown 导出是否包含审计时间线未定。 | 可先实现当前状态摘要，并把审计时间线列为待确认。 |

## 13. 设计杂项和干扰备注

- 早期讨论中提过 `MobilePushGateway`，但本期不设计设备 token 或 native push；如果任务表出现相关内容，应列为 non-goal。
- 有志愿者建议把付费 SLA 信息放入队列排序，但 PRD 明确不做付费 SLA 面板或计费系统。
- `RealtimeWallboard` 名称出现在一次白板讨论中，但当前只要求协调员视图，不要求实时大屏。
- Markdown 导出只覆盖当前筛选结果；不要把它扩展成 CSV/BI pipeline。
