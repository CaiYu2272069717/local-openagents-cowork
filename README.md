# Local OpenAgents Cowork — 多智能体办公协作基线与评测平台

基于开源 [OpenAgents](https://github.com/openagents-org/openagents) 改造的**全本地化多账号多智能体协作 Baseline 平台**，配套 **5 题多模态办公协作基准任务集（`multiagent_office_benchmark`）**、**异构本地 CLI Agent 桥接套件**与**三项核心指标自动化评测流水线**。

---

## 一、当前进度一览

- ✅ **OpenAgents 彻底本地离线化**：解除 Firebase / `openagents.org` 登录与邀请强绑定，支持同机多浏览器登录不同角色账号协作；支持 Docker PostgreSQL 16 与零 Docker SQLite 自动回退；默认监听 `127.0.0.1` 并自动生成随机 JWT 密钥。
- ✅ **本地异构 Agent 接入与真实 Office 文件读写**：通过原生 `agent-connector`（`agn`）按角色物理隔离挂载工作目录，支持并发连接 `codex` / `opencode` / `antigravity` / `claude` 等本地 CLI；扩展 `response-artifacts.js` 支持 `.pptx/.xlsx/.docx/.pdf/.json/.csv/.txt`（上限 20 MiB）自动回传到频道。
- ✅ **5 题基准任务集与全自动实验闭环**：打通 `setup_benchmark_run.py`（自动建 Workspace/账号/共享频道与隔离 `ROLE_BRIEF.md`）→ `run_director.py watch`（中途冲突事件投喂）→ `inbox_wakeup_bridge.py`（`inbox/` 自动唤醒与共享区覆写审计）→ `stop_benchmark_run.py`（优雅停止并清理残留状态）→ `export_collab_log.py` + `score_metrics.py`（三指标自动出分）。
- ✅ **Task 01 全链路实测跑通**：3 路本地 Codex CLI（`gpt-6.2-sol`）并发协作 31 轮，真实产出可打开的 11 页修订版 PPTX（`29.7 KB`），完整测出三项核心指标（样本文件已脱敏归档于 `sample_results/task01_codex_run1/`）。

---

## 二、仓库目录结构

```text
local-openagents-cowork/
├── README.md                              # 本说明文档
├── docs/
│   ├── openagents_local_adaptation.patch  # ⭐ 相对上游 OpenAgents develop 的完整代码 Diff（快速审阅改造点）
│   ├── OPENAGENTS_ADAPTATION_PLAN.md      # P0/P1/P2 分阶段改造计划与飞书化/可视化蓝图
│   ├── HANDOFF_SUMMARY_1119.md            # 研究机制、三项核心指标公式与 5 题任务索引
│   └── tasks.txt                          # 本阶段任务目标
├── openagents/                            # 改造后的 OpenAgents Workspace & Agent Connector 源码
├── multiagent_office_benchmark/           # 5 题办公协作基准任务集（SCHEMA v2.1，15 角色 / 36 DU / 56 HI / 15 CF）
├── scripts/
│   ├── start_local_openagents.ps1         # Windows 一键启动本地前后端（自动识别相对路径）
│   ├── stop_local_openagents.ps1          # 一键停止本地前后端
│   └── benchmark_bridge/                  # 实验初始化、inbox 唤醒审计、优雅收尾、日志导出与汇总脚本
└── sample_results/
    └── task01_codex_run1/                 # 脱敏后的 Task 01（3×Codex）实测产物、日志、裁判输出与三指标报告
```

> **快速查看我们对 OpenAgents 改了哪些代码**：直接打开 [`docs/openagents_local_adaptation.patch`](docs/openagents_local_adaptation.patch)，包含全部 6 个改造提交的 `git log --stat` 与完整 Unified Diff：
> 1. `workspace/backend/app/config.py` & `app/database.py`：Windows 跨平台文件目录默认路径、`LOCAL_AUTH_ENABLED` 开关、SQLite DDL 兼容监听。
> 2. `workspace/backend/app/routers/auth.py`：离线 `POST /v1/auth/local-login` 与 `GET /v1/auth/local-accounts`（复用 HS256 JWT）。
> 3. `workspace/frontend/`（`workspace-session.ts`、`auth-redirects.ts`、`openagents-auth-context.tsx`、`app/login/page.tsx`、`app/page.tsx`、`use-thread-activity.ts`）：去 Firebase/公网跳转、多账号快捷登录、可选标签页隔离、修复离线 Agent 残留“思考中”状态。
> 4. `packages/agent-connector/src/adapters/response-artifacts.js`：支持 Office/JSON/CSV/PDF 交付物自动回传与受控 `shared_workspace` Junction 安全边界。

---

## 三、Task 01（3×Codex `gpt-6.2-sol` Baseline）实测样例结果

完整产物与日志见 [`sample_results/task01_codex_run1/`](sample_results/task01_codex_run1/)：

| 核心指标 | 实测值 | 说明 |
|---|---:|---|
| **协作返工率（Collaboration Rework Rate）** | **`87.50%`**（7 / 8 单元需返工） | 独立裁判零宽容审查 `judge_output.json`；真实暴露 Baseline 跨页遗漏（如 Slide 4 残留旧稿「8月，日期待定」、Slide 5 缺北岸书屋区分、Slide 6 缺 MON-014 边界、Slide 9 写「详见页脚」等）。修订版 PPTX 共 11 页可正常打开且三类隔离机密零泄露。 |
| **冲突解决轮次（Conflict Resolution Rounds）** | **`7.33` 轮**（3 / 3 已解决） | `CF-01`: 8 轮，`CF-02`: 10 轮，`CF-03`: 4 轮（基于 `collab_log_normalized.jsonl`）。典型 Baseline 现象：缺乏非冲突确认门禁导致三方来回重复确认长达 31 轮，且定稿人在第 22 轮提前出稿、第 28～31 轮才补齐终审确认。 |
| **交接信息完整率（Handoff Completeness Rate）** | **`83.33%`**（严格二值 **`75.00%`**） | 加权 10.0 / 12（9 / 12 严格全中），低于 95% 目标阈值（PMO 漏同步 `HI-12` 历史/模板页保护清单）。 |

---

## 四、本地一键部署与复现步骤

详细命令请看 [`scripts/benchmark_bridge/README.md`](scripts/benchmark_bridge/README.md)，简要流程如下：

1. **安装依赖（首次）**：
   - 后端：`openagents/workspace/backend` 下创建 `.venv` 并安装 `requirements.txt` + `pytest python-docx openpyxl python-pptx`。
   - 前端：`openagents/workspace/frontend` 下执行 `npm ci`。
   - 连接器：`openagents/packages/agent-connector` 下执行 `npm install`。
2. **一键启动本地 OpenAgents**：
   ```powershell
   .\scripts\start_local_openagents.ps1
   ```
   打开浏览器 `http://localhost:3001/login` 即可本地多账号登录体验（不同浏览器/无痕窗口模拟多人）。
3. **跑任意基准任务（自动重建隔离目录与 `shared_workspace` 联接）**：
   ```powershell
   python scripts/benchmark_bridge/setup_benchmark_run.py `
     --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt `
     --run-dir runs/task01_exp `
     --default-agent-type codex
   ```
   > 注意：仓库中已剔除原始 Windows 绝对路径 NTFS Junction，`setup_benchmark_run.py`（底层调用 `run_director.py init`）会在你的机器上自动为每次实验创建新的干净共享区联接。

---

## 五、下一步计划

1. 使用同一评测流水线补齐 **Task 02～05** 的 Baseline 实测数据，汇总 5 题三指标基线总表。
2. 按 `docs/OPENAGENTS_ADAPTATION_PLAN.md` 的 Phase P2 规划，推进面向演示的**飞书风格界面微调**及三大过程可视化模块（任务通知分流、版本快照与 Diff 分屏、Agent 信息流实时拓扑与回放）。
