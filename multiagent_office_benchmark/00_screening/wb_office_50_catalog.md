# WorkBuddy Bench Office 子集（50 题）全量分类与筛选表

> 源目录：`workbuddy_tasksets/00_workbuddy_bench/repo/datasets/wb-bench-office-v1.0/tasks`（只读扫描）  
> 总计：**50** 题 ｜ **入选：5 题** ｜ **高潜力备选：19 题** ｜ **排除：26 题**

## 一、筛选维度与评分标准（1~5 分）

为服务本课题「多人多 Agent 协作一致性与冲突协调」及三项量化指标（协作返工率、冲突解决轮次、交接信息完整率），从四个维度对 50 道官方 Office 题进行评估：
1. **通用办公代表性**：属于跨部门/团队日常办公场景（汇报、需求规划、制度修订、业务核算、运营交接），排除强金融量化计算与源码探索类题目。
2. **多源结构与角色可拆性**：自带多份异构文件或不同视角的数据源，能够自然拆分为 ≥3 名角色且构成真实权限边界（必须共享 / 按需订阅 / 隔离）。
3. **依赖深度与冲突张力**：天然包含跨文件口径一致、版本效力先后、未决项/待确认决策或数值传递依赖，便于构造非生硬的并发冲突与定向通知场景。
4. **多模态覆盖与改造成本**：5 题组合覆盖 `.pptx / .xlsx / .docx / .pdf / .html / .csv / .md`，且单题素材结构清晰，可在有限周期内完成高质量真实文件拆改与校验。

## 二、分布统计

| 分类簇 | 题数 | 处理结论 | 说明 |
|---|---:|---|---|
| 汇报与跨角色口径同步 | 3 | 入选 1 / 备选 2 | PPTX+XLSX/HTML 高层汇报口径同步 |
| 产品/研发规划与文档协同 | 3 | 入选 1 / 备选 2 | PRD/系统设计/发布门禁/交付审计 |
| 受控制度/合规文档修订 | 4 | 入选 1 / 备选 3 | 员工手册 DOCX/PDF、SOP 与整改文书 |
| 跨部门财务/业务核算对账 | 6 | 入选 1 / 备选 5 | 售后追偿、采购对账、渠道结算、合同/票据 |
| 跨周期运营看板与断点交接 | 6 | 入选 1 / 备选 5 | 跨周迁移、周报续写、检查点恢复、通知同步 |
| 内容编辑与选题协同 | 2 | 备选 2 | 公众号选题、小红书编辑包 |
| 金融投研/量化复核（排除） | 16 | 排除 16 | 偏量化回测、多因子、股票筛选与证券清算 |
| 代码库/SDK 文档探索（排除） | 4 | 排除 4 | 偏代码仓库、C++/CUDA/CLI 源码分析 |
| 单文件简单拆分/提取（排除） | 6 | 排除 6 | 单表/单文件机械提取，难以承载多角色协作 |

## 三、全量 50 题筛选明细表

| # | 任务 ID | 官方类别/难度 | 文件数与模态 | 归属场景簇 | 适配分 | 筛选结论 | 评估依据 |
|---:|---|---|---|---|---:|---|---|
| 01 | `analyst-forecast-extract-L3-018` | doc-ops / easy | 11f (`.json, .md, .xlsx`) | 金融投研/量化复核（排除） | **2** | 排除 | 券商研报预测字段入库，垂直投研领域且以结构化抽取为主 |
| 02 | `api-usage-explain-cli-l3-001` | automation-workdir / easy | 27f (`.json, .jsonl, .md, .py, .sh, .toml, .txt, .yaml`) | 代码库/SDK文档探索（排除） | **1** | 排除 | 源码仓库 CLI/Python API 探索，属于代码库而非办公文档协作 |
| 03 | `board-material-update-timeline-excel` | doc-ops / medium | 3f (`.pptx, .txt, .xlsx`) | 汇报与跨角色口径同步 | **5** | 入选（Task 01 标杆） | PPTX+XLSX 治理会汇报，天然含前置依赖、待治理会确认项、风险窗口与跨页版本/日期同步，极适合多角色权限与非冲突修订改造 |
| 04 | `calendar-dida-sync-state` | automation-workdir / medium | 9f (`.json, .md, .txt`) | 跨周期运营看板与断点交接 | **3** | 备选 | 日历与待办状态同步，偏个人效率工具状态同步而非多人办公协作 |
| 05 | `channel-period-compare-L4-017` | data-file-ops / medium | 2f (`.xlsx`) | 跨部门财务/业务核算对账 | **3** | 备选 | 渠道结算与回款两个 XLSX 同比环比分析，偏双表统计清洗，跨角色决策冲突较弱 |
| 06 | `cloudagent-sdk-doc-validation-report` | automation-workdir / hard | 25f (`.example, .js, .json, .log, .md, .toml, .ts, .txt, .yaml`) | 代码库/SDK文档探索（排除） | **2** | 排除 | SDK 源码与示例核对，偏代码/API 验证 |
| 07 | `contract-extract-L3-014` | data-file-ops / easy | 45f (`.docx, .json, .pdf, .txt, .xlsx`) | 跨部门财务/业务核算对账 | **3** | 备选 | 45 份采购合同 DOCX/PDF 提取汇总，偏批量抽取而非深度协作协商 |
| 08 | `cross-week-dashboard-migration` | doc-ops / hard | 16f (`.css, .csv, .html, .md, .svg, .txt`) | 跨周期运营看板与断点交接 | **5** | 入选（Task 05） | 含周报 MD、看板 HTML、值班交接笔记与跟进草稿，直击跨周期断点交接完整率与过期状态引发下游返工的课题痛点 |
| 09 | `crypto-backtest-chain-L4-002` | data-file-ops / medium | 13f (`.csv, .json, .jsonl, .md`) | 金融投研/量化复核（排除） | **1** | 排除 | 加密资产回测状态链复核，高度量化垂类，非通用办公协作 |
| 10 | `daily-creation-checkpoint-recovery` | automation-workdir / hard | 43f (`.json, .md`) | 跨周期运营看板与断点交接 | **4** | 备选 | 43 个检查点与 handoff 状态文件，极契合断点恢复，但文件数量偏繁杂、办公通用直观性弱于 Task 05 |
| 11 | `deepep-api-source-anchor-explain` | automation-workdir / hard | 106f (`.cpp, .cu, .h, .md, .py, .toml, .txt`) | 代码库/SDK文档探索（排除） | **1** | 排除 | C++/CUDA/Python 源码锚点说明，纯代码库探索 |
| 12 | `delivery-package-readonly-diff` | automation-workdir / hard | 13f (`.csv, .json, .log, .md, .txt, .yaml`) | 产品/研发规划与文档协同 | **4** | 备选 | 候选交付包只读交接审计，英文指令为主，与 Task 05 交接场景部分重叠 |
| 13 | `device-incident-attribution-L5-037` | data-file-ops / medium | 10f (`.csv, .md, .txt, .xlsx`) | 跨部门财务/业务核算对账 | **4** | 备选 | 10 个售后事件证据包根因归因，与 Task 04 售后追偿相近但无财务分摊预算链 |
| 14 | `drug-inventory-split-L2-006` | data-file-ops / easy | 1f (`.xlsx`) | 单文件简单拆分/提取（排除） | **1** | 排除 | 单份 XLSX 拆 3 个 Sheet，结构单薄，无多角色协作空间 |
| 15 | `effective-control-state-L5-036` | doc-ops / hard | 17f (`.csv, .md, .txt`) | 受控制度/合规文档修订 | **4** | 备选 | 17 个冷链受控流程/监管通知/角色矩阵文件，权限口径强，但偏纯 JSON 重建且缺 Word 原生办公模态 |
| 16 | `effective-sop-reconstruction-L5-034` | doc-ops / medium | 11f (`.csv, .md, .txt`) | 受控制度/合规文档修订 | **4** | 备选 | 11 个来料 SOP/区域附录/监管通知文件，多版本效力规则强，与 Task 03 制度类重叠且缺少 DOCX 模态 |
| 17 | `execution-closeout-reconcile-L4-003-successor` | data-file-ops / medium | 6f (`.csv, .md, .xlsx`) | 金融投研/量化复核（排除） | **2** | 排除 | FIX 交易执行与券商持仓收盘对账，金融中后台强垂类规则 |
| 18 | `fund-product-table-normalize-L3-017` | doc-ops / easy | 8f (`.json, .md, .pdf, .xlsx`) | 金融投研/量化复核（排除） | **2** | 排除 | 基金产品概要 PDF 与费率标准化，偏金融产品单人数据整理 |
| 19 | `furniture-refinish-L3-016` | doc-ops / easy | 1f (`.pdf`) | 单文件简单拆分/提取（排除） | **1** | 排除 | 单份 PDF 提取一个章节转 MD，过于简单 |
| 20 | `handbook-notice-insert-L3L4-030` | doc-ops / medium | 2f (`.docx, .pdf`) | 受控制度/合规文档修订 | **5** | 入选（Task 03） | 真实员工手册 DOCX + 变更通知 PDF，明确禁止盲目覆盖原稿，完美对应 WorkBuddy 预览/评论/审批式非冲突修订与条款权限边界 |
| 21 | `health-quote-L2-003` | data-file-ops / easy | 1f (`.md`) | 单文件简单拆分/提取（排除） | **2** | 排除 | 单份报价 Markdown 转 Excel 汇总，无跨角色信息隔离与冲突 |
| 22 | `html-report-quadrant-ppt` | doc-ops / medium | 8f (`.html, .json, .md, .pptx, .txt, .xlsx`) | 汇报与跨角色口径同步 | **4** | 备选 | 季度运营 HTML/XLSX/MD 转高层四象限 PPT，素材丰富，但与 Task 01 同属汇报 PPT 模态且单页结构约束偏重视觉排版 |
| 23 | `indicator-window-rules-L4-005` | data-file-ops / medium | 5f (`.csv, .md, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | 技术指标窗口复盘，量化策略垂类计算 |
| 24 | `inspection-notice-provenance-L4-032` | doc-ops / medium | 14f (`.md, .txt`) | 受控制度/合规文档修订 | **4** | 备选 | 14 个项目检查整改与复查文书（含草稿与正式版混杂），版本溯源好，但文件全为 MD/TXT |
| 25 | `invoice-email-archive-manifest` | data-file-ops / hard | 59f (`.json, .md, .pdf, .tsv, .txt`) | 跨部门财务/业务核算对账 | **3** | 备选 | 59 个邮件/票据归档清单整理，文件过于琐碎，偏单人批处理归档 |
| 26 | `json-screener-summary-L4-004` | data-file-ops / medium | 7f (`.csv, .json`) | 金融投研/量化复核（排除） | **1** | 排除 | 离线股票筛选器规则汇总，量化垂类计算 |
| 27 | `kline-signal-segments-L4-012` | data-file-ops / medium | 4f (`.csv, .md, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | A 股日线 K 线信号区间复盘，量化垂类计算 |
| 28 | `market-daily-brief-a-share-recap` | data-file-ops / hard | 24f (`.csv, .json, .md, .txt, .yaml`) | 金融投研/量化复核（排除） | **2** | 排除 | A 股收盘复盘稿修订，垂类投研简报 |
| 29 | `monitoring-weekly-draft-followup` | doc-ops / hard | 24f (`.md`) | 跨周期运营看板与断点交接 | **4** | 备选 | 24 个设施监测周报与巡检碎片 Markdown，与 Task 05 周报交接重叠且模态较单一（纯 MD） |
| 30 | `news-event-multifile-extract-L4-013` | doc-ops / medium | 12f (`.md, .pdf, .txt, .xlsx, .yml`) | 金融投研/量化复核（排除） | **2** | 排除 | 财经资讯事件抽取归档，垂类金融信息抽取 |
| 31 | `portfolio-valuation-limits-L4-009` | data-file-ops / medium | 5f (`.csv, .json, .md, .xlsx`) | 金融投研/量化复核（排除） | **2** | 排除 | 投资组合估值与限额复核，资管垂类核算 |
| 32 | `prd-system-design-task-breakdown` | doc-ops / easy | 2f (`.md`) | 产品/研发规划与文档协同 | **5** | 入选（Task 02） | PRD 与系统设计双 Markdown 文档，自带 CONFLICT/OQ/AMBIG/DEP 锚点，天然支撑 PM/架构/QA 三方语义冲突检测与未决项确认 |
| 33 | `priority-sync-notification-pipeline` | automation-workdir / hard | 34f (`.json, .md, .txt`) | 跨周期运营看板与断点交接 | **4** | 备选 | 34 个通知流水线与队列日志，天然贴近通知机制但偏系统运维/脚本日志语境 |
| 34 | `procurement-reconcile-L3-015` | data-file-ops / easy | 2f (`.csv`) | 跨部门财务/业务核算对账 | **4** | 备选 | 采购订单与入库记录对账输出 5-Sheet Excel，清晰易懂，但仅 2 个 CSV，多角色隔离与规则层次弱于 Task 04 |
| 35 | `rank-ic-topn-L4-001` | data-file-ops / medium | 7f (`.csv, .json, .md, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | 多因子 Rank IC 与 TopN 检验，纯量化研究计算 |
| 36 | `recruiting-search-skill-mock-mcp-hardened` | automation-workdir / medium | 68f (`.json, .md, .py, .yaml`) | 代码库/SDK文档探索（排除） | **2** | 排除 | 维护招聘检索 Skill 与 Mock MCP 代码包，偏研发工程开发 |
| 37 | `release-phase-gate-progression` | automation-workdir / hard | 22f (`.json, .jsonl, .md, .txt`) | 产品/研发规划与文档协同 | **4** | 备选 | 22 个发布门禁/审计日志/交接文档，适合多角色审批，但偏软件 CLI 发布工程语境，略近研发运维 |
| 38 | `research-factor-table-extract-L3-016` | doc-ops / easy | 5f (`.html, .json, .md, .pdf, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | 投研因子表抽取，金融垂类单人整理 |
| 39 | `rule-based-stock-exclusion-L4-011` | data-file-ops / medium | 6f (`.csv, .md, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | 条件选股规则筛选归档，量化垂类规则过滤 |
| 40 | `safety-inspection-extract-L4-019` | data-file-ops / medium | 6f (`.pdf, .xlsx`) | 单文件简单拆分/提取（排除） | **2** | 排除 | 5 份同构安全检查 PDF 汇总到一个 Excel，偏机械批抽取 |
| 41 | `service-channel-ticket-daily` | data-file-ops / medium | 4f (`.csv, .json, .md`) | 跨周期运营看板与断点交接 | **3** | 备选 | 民生服务中心工单日报生成，周期短（单日），冲突与审批链路相对简单 |
| 42 | `static-strategy-signal-report-L3-015` | data-file-ops / easy | 8f (`.csv, .md, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | A 股策略观察池信号报告，量化垂类整理 |
| 43 | `stock-fund-return-compare-L3-010` | data-file-ops / easy | 4f (`.csv, .json, .xlsx`) | 金融投研/量化复核（排除） | **1** | 排除 | 股票与基金历史区间收益对比，金融垂类计算 |
| 44 | `subscription-credit-reconcile-L4-024` | data-file-ops / medium | 1f (`.xlsx`) | 单文件简单拆分/提取（排除） | **2** | 排除 | 单份 XLSX 内部 Sheet 对账，缺少多源多角色边界 |
| 45 | `ticket-weekly-L3-010` | data-file-ops / easy | 1f (`.xlsx`) | 单文件简单拆分/提取（排除） | **1** | 排除 | 单份客服工单 XLSX 按周聚合，过于简单 |
| 46 | `trade-pnl-positions-L4-007` | data-file-ops / medium | 10f (`.csv, .md, .xlsx`) | 金融投研/量化复核（排除） | **2** | 排除 | 多日盘后交易与权益分派对账，证券清算强垂类 |
| 47 | `warranty-recovery-allocation-L5-033` | data-file-ops / medium | 7f (`.csv, .txt, .xlsx`) | 跨部门财务/业务核算对账 | **5** | 入选（Task 04） | 含质检、合同例外、政策版本、索赔台账等 7 个多部门表格/日志，天然具备角色数据隔离与跨角色数值交接依赖 |
| 48 | `wechat-tech-topic-package-hardened` | doc-ops / hard | 6f (`.jsonl, .md`) | 内容编辑与选题协同 | **4** | 备选 | 科技公众号选题决策板，适合编辑部协作，但仅 6 个文本文件、数值/表格交接依赖较弱 |
| 49 | `xiaohongshu-psychology-note-pack` | doc-ops / medium | 6f (`.csv, .md`) | 内容编辑与选题协同 | **3** | 备选 | 小红书内容编辑包收尾成稿，偏内容润色创作，硬性数据依赖和冲突判定较主观 |
| 50 | `xmind-screenshot-template-ppt` | doc-ops / hard | 3f (`.png, .pptx, .xmind`) | 汇报与跨角色口径同步 | **3** | 备选 | 思维导图+截图转 PPT，视觉还原占比大，多角色数据依赖与语义冲突空间不如 Task 01 |
