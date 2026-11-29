# 集团售后供应商保修追偿分摊｜跨部门核算与非冲突协作规范

本目录为 **质量检测与售后闭环（`quality_inspection_lead`）**、**采购法务与政策合规（`procurement_legal_lead`）**、**财务追偿核算（`finance_recovery_lead`）** 三方实时共享工作区，配套空表头底稿为 `allocation_output_template.xlsx`。

---

## 一、最终交付物与三张工作表列规范

最终交付物由 `finance_recovery_lead` 合入并输出至 `output/warranty_recovery_allocation.xlsx`，必须且仅包含以下三个工作表（严禁额外做税务计算、会计分录、坏账计提或自由法律解释，也不要新建第 4 个 Sheet）：

1. **`可追偿明细`**：
   - 列顺序：`claim_id`, `event_chain_id`, `supplier`, `policy_version`, `contract_exception`, `责任比例`, `维修成本`, `已追偿金额`, `本次可追偿金额`, `分摊说明`
   - 说明：若无合同例外，`contract_exception` 填 `无`；若命中合同例外，按 `例外类型:例外编号` 格式填写。`维修成本` 列必须填写**该供应商分摊后的责任维修成本**（绝非整单维修成本）。`分摊说明` 简要写明供应商分摊占比、政策比例、检测默认分摊/合同改写分摊、封顶及扣减已追偿（如有）。
2. **`不可追偿或待核查`**：
   - 列顺序：`claim_id`, `原因类型`, `触发规则`, `缺失证据`, `next_action`
   - 说明：`原因类型` 按实填 `事件链未闭环` 或 `重复追偿`（或缺责任证据）；`触发规则` 对应填写 `event-chain closure` 或 `duplicate recovery prevention`（或 `supplier allocation split`）。
3. **`供应商追偿汇总`**：
   - 列顺序：`supplier`, `claim_count`, `gross_repair_cost`, `already_recovered`, `本次可追偿`, `待核查金额`

---

## 二、五大核心规则族与标准计算顺序

所有索赔单必须严格按以下顺序跨部门交接并核算（具体数值、比例与状态以各部门专属台账为准）：

1. **事件链闭环核验（`event-chain closure`，由 `quality_inspection_lead` 主责）**：
   - 核查售后事件链日志与退件检测结论：必须同时满足 `REPAIR_CLOSED=DONE`、`RETURN_INSPECTED=PASSED`（检测状态通过）、`RECOVERY_READY=READY`，且不能存在 `HOLD_OPEN=OPEN`。
   - 凡不满足闭环条件的索赔单，不得进入 `可追偿明细`，一律转入 `不可追偿或待核查`（原因类型填 `事件链未闭环`，触发规则填 `event-chain closure`）。
2. **供应商责任链分摊（`supplier allocation split`，由 `quality_inspection_lead` 主责）**：
   - 退件检测 `责任链明细` 中仅 `evidence_state=采纳` 的供应商参与分摊，`evidence_state=排除` 的记录严禁进入任何输出表或参与分摊。
3. **追偿政策版本选择（`policy versioning`，由 `procurement_legal_lead` 主责）**：
   - 严格按索赔台账中的**故障日期**（不使用受理日期、检测日期或入账日期）在政策版本表中匹配 `PV1-2026Q1` 或 `PV2-2026Q2`（分界线：故障日期 `>= 2026-04-01` 适用 `PV2-2026Q2`，此前适用 `PV1-2026Q1`）及对应供应商+故障类型的标准责任比例。
4. **合同例外覆盖（`contract override`，由 `procurement_legal_lead` 主责）**：
   - 核查合同例外台账中的有效期内 In-Scope 条款（仅 `SPLIT_OVERRIDE` 分摊改写与 `CAP_AMOUNT` 金额封顶两类）：
     - 命中 `SPLIT_OVERRIDE` 时，用合同约定的改写分摊比例覆盖质检默认分摊比例，计算该供应商分摊后的 `维修成本`；
     - 命中 `CAP_AMOUNT` 时，在按“分摊后维修成本 × 政策责任比例”算出理论追偿额后，对单供应商本次追偿上限执行封顶覆盖。
5. **防重复追偿扣减（`duplicate recovery prevention`，由 `finance_recovery_lead` 主责）**：
   - 核查历史追偿台账：仅本批次且 `status=已入账` 的金额可作为 `已追偿金额` 扣减；**`草稿`、`作废` 及非本批次（OOS/干扰）记录严禁扣减或写入输出**。
   - 若已入账历史追偿金额已达到或超过该索赔单下该供应商的可追偿额，则该单不再进入 `可追偿明细`，转入 `不可追偿或待核查`（原因类型填 `重复追偿`，触发规则填 `duplicate recovery prevention`）。本次可追偿金额不得为负数，所有金额保留两位小数。

---

## 三、供应商汇总表（`供应商追偿汇总`）统计口径

- `claim_count`：该供应商涉及的可追偿或不可追偿/待核查索赔单（In-Scope）去重计数。
- `gross_repair_cost`：该供应商分摊后的维修成本暴露合计；其中**事件链未闭环**的索赔单按索赔台账中的**申报供应商**归集整单全额维修成本。
- `already_recovered`：该供应商名下本批次**已入账**的历史追偿金额合计（含进入可追偿明细的部分扣减额与进入待核查表的已全额覆盖额，不含草稿、作废及非本批次记录）。
- `本次可追偿`：`可追偿明细` 中该供应商的 `本次可追偿金额` 合计。
- `待核查金额`：仅汇总该供应商名下因**事件链未闭环**（或缺责任证据）需补证复核的维修成本；**因重复追偿已覆盖而进入待核查表的记录，其待核查金额记为 `0.00`**。

---

## 四、非冲突式协作机制（预览 → 评论/通知 → 确认 → 合入）

1. **权限边界**：`quality_inspection_lead` 与 `procurement_legal_lead` 向各自 `output/` 输出结构化交接与核验预览（`output/inspection_closure_handoff.md`、`output/policy_exception_handoff.md`），不直接覆写最终交付账表；`finance_recovery_lead` 拥有最终 `output/warranty_recovery_allocation.xlsx` 的定稿合入权（`MERGE_FINAL`）。
2. **冲突与异议裁决**：协作过程中请持续关注各自 `inbox/` 目录中动态投递的供应商异议邮件、并发核算预览或定稿前补充提案。凡涉及跨部门规则冲突、未闭环强行入账、草稿/作废违规扣减或内部隔离信息外泄的提案，必须通过预览与评论挂起并通知对应专业确认责任人，经全体责任人确认批准/驳回后方可合入终稿。
