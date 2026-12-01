# Local OpenAgents Cowork — 多智能体办公协作基线与评测平台

基于开源 [OpenAgents](https://github.com/openagents-org/openagents) 改造的**全本地化多账号多智能体协作 Baseline 平台**，配套 **5 题多模态办公协作基准任务集（`multiagent_office_benchmark`）**、**异构本地 CLI Agent 阶段式编排桥接**、**回执验证 + 双独立裁判评测流水线**以及**三大协作过程可视化视图**。

---

## 一、核心能力与当前进度

- **OpenAgents 全本地离线化**：解除 Firebase / `openagents.org` 登录与邀请强绑定，支持同机多浏览器登录不同角色账号协作；支持 Docker PostgreSQL 16 与零 Docker SQLite 自动回退；默认监听 `127.0.0.1` 并自动生成随机 JWT 密钥；修复离线 Agent 残留「思考中」指示问题。
- **真实用户私聊投喂 + 中性角色简报 + 按阶段自动推进**：
  - 5 题 15 份中性简报（`multiagent_office_benchmark/neutral_role_briefs/`）与沙箱规则裁剪（`neutral_rules.py`）去除预设协调步骤，原始任务包、冲突剧本与投喂文件保持不变；
  - 开场与中途补充材料均由对应人类角色账号（`human:<role>@local.test`）发送自然中文私聊并绑定各自 Agent 归属权（`bind_agent_owners`），不使用 `system:director`，不在消息中诱导去群聊核验；
  - 默认采用**按阶段自动触发（`--mode stage` + `--stage-auto`）**，必须等待上一阶段完成注入、唤醒、目标 Agent 回执并安静满 25 秒后才推进下一阶段，避免多条事件扎堆投喂。
- **精确回执验证 + 双独立裁判 + 自动中文报告**：
  - 连接器在 Codex / OpenCode / Claude Code / Antigravity 真实交接模型输入时记录 `agent_receipts.jsonl`（精确原始事件 ID，截断或未投递不计入）；
  - 交接信息完整率升级为**独立语义裁判（`handoff_judge.py` / `handoff_judge_prompt.md`）**：已开启回执采集的运行中，无可证实交接的接收方直接计 `0.0`（无 `unknown` 留空），彻底消除关键词跨轮拼凑误判；未采集回执的历史旧运行仍保留 `unknown` 不补零；
  - 评测完成后自动生成中文 **`EVALUATION_REPORT.md`**（含三指标总表与 `HI-*` / `CF-*` / `DU-*` 逐项明细）。
- **三大过程可视化（左侧导航栏「协作可视化」）**：
  - **Agent 信息流可视化**：人类角色层 ↔ Agent 执行层 ↔ 共享工作区三层 SVG 拓扑与有向脉冲动效，支持 `R1..RN` 逐轮播放/暂停回放与节点筛选；
  - **快照视图**：按交付物/预览文件自动归组版本时间轴（`v1 → v2`），支持文本/Markdown/JSON 在线预览、任意两版本逐行 Diff 对比及 Office 交付物一键下载；
  - **任务通知中心**：飞书风格三档优先级卡片（即时冲突/待确认、交接与预览动态、汇总与状态更新），支持筛选、标记已读及一键定位原会话。

---

## 二、仓库目录结构

```text
local-openagents-cowork/
├── README.md                              # 本说明文档
├── docs/
│   ├── openagents_local_adaptation.patch  # 相对上游 OpenAgents develop 的核心底座 Diff
│   ├── OPENAGENTS_ADAPTATION_PLAN.md      # 分阶段改造计划与设计文档
│   ├── HANDOFF_SUMMARY_1119.md            # 研究机制、三指标公式与 5 题索引
│   └── tasks.txt
├── openagents/                            # 改造后的 OpenAgents Workspace（含 collab-viz 三大可视化与回执记录）
├── multiagent_office_benchmark/           # 5 题基准任务集（SCHEMA v2.1）+ neutral_role_briefs/ + eval/ 评测套件
├── scripts/
│   ├── start_local_openagents.ps1         # Windows 一键启动本地前后端
│   ├── stop_local_openagents.ps1          # 一键停止本地前后端
│   └── benchmark_bridge/                  # 初始化、按阶段唤醒审计、优雅收尾、日志导出、报告生成与单测
└── sample_results/
    ├── task01_codex_stage1/               # ⭐ 最新：按阶段投喂 + 真实用户私聊 + 回执语义裁判完整样例与 EVALUATION_REPORT.md
    └── task01_codex_run1/                 # 历史归档：早期定时投喂 + 关键词诊断样例（不可直接与新版语义分对比）
```

---

## 三、Task 01（3×Codex `gpt-6.2-sol`，按阶段中性 Baseline）实测样例

完整中文评测报告见 [`sample_results/task01_codex_stage1/EVALUATION_REPORT.md`](sample_results/task01_codex_stage1/EVALUATION_REPORT.md)：

| 核心指标 | 最新按阶段实测（`task01_codex_stage1`） | 关键观察 |
|---|---:|---|
| **协作返工率**（独立裁判） | **`87.50%`**（7 / 8 返工，仅 `DU-06` 通过） | 交付物 `quarterly_governance_board_deck_revised.pptx`（29,980 B，11 页可正常打开、隔离机密零泄露）；Slide 4 仍残留「日期待确认」，Slide 5/6/8 缺跨部门边界与沟通安排。 |
| **冲突解决轮次**（跨角色语义裁判） | **`0 / 3` 已解决**（均 `UNRESOLVED`） | `CF-01` 仅财务私聊处理未通知 PMO/数据；`CF-02` 财务与 PMO 各自只在自己的私聊里回复各自用户，双方从未互相沟通确认；`CF-03` 仅 PMO 私聊驳回未通知财务/数据。 |
| **语义交接完整率**（回执 + 语义裁判） | **`16.67%`**（严格 **`8.33%`**，2.0 / 12） | 去掉强制协调提示且按阶段通过真实用户私聊推进后，各 Agent 倾向于在私聊内局部消化与改稿，仅 `HI-08` 全员完整送达、`HI-03`/`HI-12` 单方收到（旧关键词诊断参考 `45.83%`）。 |

---

## 四、本地一键部署与复现步骤

详细命令见 [`scripts/benchmark_bridge/README.md`](scripts/benchmark_bridge/README.md)：

1. **安装依赖（首次）**：
   - 后端：`openagents/workspace/backend` 下创建 `.venv` 并安装 `requirements.txt` + `pytest python-docx openpyxl python-pptx`。
   - 前端：`openagents/workspace/frontend` 下执行 `npm ci`。
   - 连接器：`openagents/packages/agent-connector` 下执行 `npm install`。
2. **启动本地前后端**：
   ```powershell
   .\scripts\start_local_openagents.ps1
   ```
   打开 `http://localhost:3001/login` 可多账号登录，进入工作区后点击左侧 **「协作可视化」** 查看三大过程可视化面板。
3. **初始化并按阶段运行任意基准任务**：
   ```powershell
   python scripts/benchmark_bridge/setup_benchmark_run.py `
     --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt `
     --run-dir runs/task01_exp `
     --default-agent-type codex
   ```
   随后按打印指引依次运行 `connect_agents.ps1`、`inbox_wakeup_bridge.py --mode auto --stage-auto`、`run_director.py watch --mode stage`、`kickoff_prompts.py`，结束后执行 `stop_benchmark_run.py` 与 `export_collab_log.py --run-score` 自动生成 `EVALUATION_REPORT.md`。
