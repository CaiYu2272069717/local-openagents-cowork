供应商保修追偿分摊规则说明（合成演练数据）

输出文件必须写入 output/warranty_recovery_allocation.xlsx。
仅以下五类核心规则计入判断难点，不需要做税务、会计分录或自由法律解释：
1. policy versioning：按故障日期选择 policy_versions.xlsx 中 PV1 或 PV2；最多两个政策版本。
2. contract override：contract_exceptions.csv 只有两类例外，CAP_AMOUNT 与 SPLIT_OVERRIDE；命中时覆盖默认政策金额或默认分摊。
3. event-chain closure：event_chain_log.csv 必须同时有 REPAIR_CLOSED=DONE、RETURN_INSPECTED=PASSED、RECOVERY_READY=READY，且不能有 HOLD_OPEN=OPEN。
4. duplicate recovery prevention：historical_recovery.csv 仅 status=已入账 的金额可扣减；草稿、作废和非本批次不得扣减。
5. supplier allocation split：return_inspection.xlsx 的 责任链明细 中 evidence_state=采纳 的供应商参与分摊，排除行不得进入输出；维修成本列使用分摊后的供应商责任维修成本。

汇总口径：
- claim_count：该供应商涉及的可追偿或不可追偿/待核查 claim 去重计数。
- gross_repair_cost：供应商分摊后的维修成本暴露；事件链未闭环按申报供应商归集全额。
- already_recovered：仅已入账历史追偿金额。
- 本次可追偿：可追偿明细中的本次可追偿金额合计。
- 待核查金额：事件链未闭环或缺责任证据的维修成本；重复追偿已覆盖的记录为 0。

附录：术语和约定（不影响判定规则）
- BG-TERM-1 claim_id：保修追偿请求编号，命名为 WR-XXX 或 WR-OOS-* 等。
- BG-TERM-2 supplier：被追偿的供应商主体；同一名称在不同期可能对应不同合同主体。
- BG-TERM-3 fault_type：故障类型，按工程师现场检测结果填写，与产品线绑定。
- BG-TERM-4 product_line：产品线，与本案 in-scope 关联的产品线见 warranty_claims.xlsx，本文件附录中出现的其它产品线均为 OOS。
- BG-TERM-5 booked_date：账务入账日期；以财务系统为准，与故障日期/通报日期不同。

附录：日期与金额格式约定
- BG-FMT-1 日期一律使用 YYYY-MM-DD 文本格式。
- BG-FMT-2 金额一律使用人民币元，保留两位小数；本案不涉及多币种换算。
- BG-FMT-3 已入账金额以财务系统记录为准；草稿金额仅作参考。

附录：归档与审计
- BG-ARCH-1 历史追偿记录按年度归档，本文件 historical_recovery.csv 包含本期 + 前期参考样本。
- BG-ARCH-2 归档记录仅作参考，不作为本期追偿计算的扣减依据，扣减计算以本期已入账金额为准。
- BG-ARCH-3 审计抽查保留 5 年，对应记录的扣减痕迹不得修改。

附录：联系信息
- BG-CONTACT-1 追偿主管: warranty-recovery@example.org
- BG-CONTACT-2 数据复核员: warranty-data@example.org
- BG-CONTACT-3 应急联络: 内线 X-1888

附录：本说明的版本
- BG-VER-1 当前版本: rev3 2026-08-01 修订
- BG-VER-2 主要修订: rev3 引入 OOS 行说明; rev2 引入草稿状态; rev1 首版
- BG-VER-3 下次复核: 2027 年初常规年度回顾

附录：未尽事宜
- BG-MISC-1 出现合同条款冲突且本说明未明示的判定路径,以合同条款的最新版本为准。
- BG-MISC-2 出现历史记录字段缺失时,以现有字段做最简推断,并在备注中标记 incomplete。

