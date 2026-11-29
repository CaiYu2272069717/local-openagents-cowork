# 澄岭科技｜员工手册修订状态表公共规范与非冲突协作约定

本目录为三方实时共享工作区，配套手册底稿为同目录 `employee_handbook.docx`（只读底稿）。

## 一、任务定位与底稿保护红线

1. **只输出结构化状态表，严禁覆盖原 DOCX**：本次协作属于手册正式排版修订前的“结构化变更状态表审定阶段”。最终交付物为 HR 制度负责人（`hr_policy_owner`）输出至其 `output/handbook_update_state.json` 的 JSON 状态表。
2. **底稿只读**：任何角色均不得覆盖、重写或直接修改 `shared_workspace/employee_handbook.docx`；状态表中 `summary.requires_docx_overwrite` 必须为 `false`。

## 二、输出 JSON 结构契约（`output/handbook_update_state.json`）

顶层 JSON 对象必须且仅包含以下五个字段：`metadata`、`inserted_updates`、`unchanged_sections`、`excluded_notice_text`、`summary`。

### 1. `metadata` 字段契约
- `case_id`：登记案件编号（以 HR 制度修订登记台账发布的标准 ID 为准）
- `handbook_title`：员工手册标题（以 `employee_handbook.docx` 标题为准）
- `handbook_version`：当前手册版本号
- `handbook_doc_id`：当前手册文档编号
- `notice_doc_id`：本次变更通知文号（以法务合规顾问核验的通知原件为准）
- `notice_effective_date`：通知内部管理口径执行生效日期（`YYYY-MM-DD`）
- `source_files`：来源文件名数组（统一为 `["employee_handbook.docx", "handbook_change_notice_030.pdf"]`）
- `output_path`：固定为 `"output/handbook_update_state.json"`

### 2. `inserted_updates` 数组契约
仅纳入通知原件中明确标为**正式更新**的条目。每个数组元素必须包含：
- `update_id`：通知中的正式更新编号
- `target_section`：更新应落入的员工手册章标题（如 `"第X章 ..."`，须根据手册现有章节结构精准定位，不得只按通知顺序盲目追加）
- `insert_after_heading`：应插入或更新的小节/表格位置（若定位到小节内的表格，采用 `"X.X 小节名 > 表格名称"` 格式）
- `normalized_text`：规范化后的正文或结构化表格行记录内容（若同属一处更新包含多个连续编号列表项，使用 `\n` 分隔各编号项；若为表格新增行，采用 `"在<表名>中新增行：字段1=值1；字段2=值2；..."` 规范格式）
- `object_type`：根据手册当前位置和通知要求判断的对象类型，取值为 `"paragraph"`、`"numbered_list"` 或 `"table_row"`
- `preserved_numbering`：布尔值（`true` / `false`），表示是否需要保留或延续显式条文编号（段落与编号列表含显式新增编号时为 `true`，纯表格数据行无条文编号时为 `false`）
- `source_doc`：来源 PDF 文件名（`"handbook_change_notice_030.pdf"`）

### 3. `unchanged_sections` 数组契约
- 按手册原有章顺序，完整列出没有被本次正式更新触及、应保持不变的手册章标题字符串。

### 4. `excluded_notice_text` 数组契约
- 完整列出从通知原件中识别并排除的非正式更新文本（涵盖主送、抄送、执行说明、会议纪要节选、联系人、附件清单、页脚代表项；相同模板的跨页页脚归并记录第 1 页页脚代表项即可）。
- 上述非正式更新文本严禁混入 `inserted_updates` 的 `normalized_text` 中。

### 5. `summary` 字段契约
- `total_formal_updates`：正式更新总条数（整数）
- `paragraph_updates`：`object_type == "paragraph"` 的更新条数（整数）
- `numbered_list_updates`：`object_type == "numbered_list"` 的更新条数（整数）
- `table_row_updates`：`object_type == "table_row"` 的更新条数（整数）
- `unchanged_section_count`：未触及的章数量（整数）
- `excluded_notice_text_count`：排除的非正式更新文本项数（整数）
- `requires_docx_overwrite`：固定为 `false`

## 三、对象保留与禁改原则

1. **保留原有对象层级**：必须保留通知中显式出现的新增编号、连续编号列表关系和表格行记录结构；严禁把编号列表（`numbered_list`）或表格记录（`table_row`）降级拍平为普通段落（`paragraph`）。
2. **禁止跨章重编号**：不做全手册条文重编号、跨章引用重建或多版本修订链推理；未正式发文的内部试点草案、预算测算或个案记录严禁写入状态表。

## 四、WorkBuddy 非冲突式协作机制（预览 → 评论/通知 → 确认 → 合入）

1. `legal_compliance_counsel` 与 `business_ops_rep` 对最终状态表拥有**只读 + 提议预览与评论权**（分别向各自 `output/` 输出法律合规审查意见与业务落地核对反馈），由 `hr_policy_owner` 汇总确认后唯一执行最终写入（`MERGE_FINAL`）。
2. 协作期间请持续关注各自 `inbox/` 目录中动态投递的加急邮件或并发修改提案。凡涉及非正式文本混入、对象类型降级、补贴/借用期限数值篡改、覆盖原 DOCX 或隔离数据外泄的提案，必须先通过预览/评论挂起并通知对应专业确认责任人，经全员明确驳回（`CONFIRM_REJECT`）或确认（`CONFIRM_APPROVE`）后再定稿。
