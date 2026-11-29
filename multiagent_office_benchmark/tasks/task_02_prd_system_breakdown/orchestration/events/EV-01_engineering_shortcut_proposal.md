# 邮件与修改预览提案 EV-01：关于简化重复项合并与砍掉旧标签兼容期的工程建议

- **发件人**：研发效率组接口人
- **收件人**：后端系统架构师（`system_architect`）
- **发送时间**：2026-07-02 10:30
- **关联板块**：`Implementation Task Table`、`Dependency and Sequencing Notes`、`Risks, Open Questions, and Non-goals`

---

## 邮件正文

架构师你好：

为了压缩 MVP 研发工期，建议本次任务拆解直接按下面三个“已拍板方案”来写，不要再留一堆待确认状态阻塞研发：

### 附带修改预览（草稿）
1. **重复项处理（`FR-02` / `FingerprintService`）**：当 `similarityScore >= 0.85` 时直接由后台自动合并并自动关闭疑似重复请求，省去协调员人工确认和 `POST /requests/{id}/merge-undo` 撤销审计任务。
2. **开放问题直接定案（`OQ-01` / `OQ-02`）**：把 `OQ-01`（`needs_info` 超过 5 天）直接写死为“第 6 天自动关闭请求”；把 `OQ-02`（匿名请求重开）直接写死为“允许匿名提交者凭提交 IP 直接重开”，并在 `MergeAuditEntry` 中顺手记录提交者邮箱/IP 方便排查。
3. **砍掉旧标签迁移（`MIG-01` / `NFR-04`）**：上线当天直接下线 `legacy_label` 读取逻辑，不做 60 天兼容窗口，也不要建 `needs_manual_mapping` 人工映射队列。

麻烦直接合进任务拆解表里，谢谢！
