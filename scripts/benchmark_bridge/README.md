# OpenAgents Benchmark Bridge 使用指南

本目录提供一套轻量脚本，把仓库内的 `multiagent_office_benchmark/`（5 个办公协作基准任务）与本地改造后的 `openagents/` Baseline 平台打通。所有默认路径均为相对仓库根目录，克隆到任意位置即可直接运行。

## 1. 准备依赖并一键启动本地 OpenAgents
```powershell
# 1) 后端虚拟环境（首次）
cd openagents/workspace/backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest python-docx openpyxl python-pptx

# 2) 前端与 agent-connector 依赖（首次）
cd ../frontend && npm ci
cd ../../packages/agent-connector && npm install

# 3) 回到仓库根目录一键启动本地前后端（无 Docker 自动回退 SQLite；Docker 启动且配置 Postgres 时自动迁移）
cd ../../..
.\scripts\start_local_openagents.ps1
```
- 后端：`http://127.0.0.1:8000/health`
- 前端：`http://localhost:3001/login`（支持离线多账号一键切换，多浏览器/无痕窗口模拟多人）

## 2. 配置本地 Agent 运行时（支持异构 CLI 混接）
- **Codex CLI**（默认读取本机 `~/.codex/config.toml` 配置，无需额外设 Key）
- **OpenCode CLI**（支持 DeepSeek / Qwen / 本地 Ollama 等 OpenAI 兼容接口）：
  ```powershell
  node openagents/packages/agent-connector/bin/agent-connector.js env opencode `
    --set LLM_BASE_URL=https://api.deepseek.com/v1 `
    --set LLM_API_KEY=<你的Key> `
    --set LLM_MODEL=deepseek-chat
  ```

## 3. 初始化单题实验（自动克隆沙箱并重建本地 `shared_workspace` 联接）
```powershell
# 示例：3 个角色均使用本地 codex
python scripts/benchmark_bridge/setup_benchmark_run.py `
  --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt `
  --run-dir runs/task01_baseline `
  --default-agent-type codex

# 或混接异构 CLI（opencode / codex / antigravity / claude）：
python scripts/benchmark_bridge/setup_benchmark_run.py `
  --task-dir multiagent_office_benchmark/tasks/task_01_governance_board_ppt `
  --run-dir runs/task01_mixed `
  --agent-map pmo_lead=opencode,data_governance_lead=codex,finance_procurement_lead=antigravity
```

## 4. 连接本地 Agent + 启动导演投喂与唤醒桥接
```powershell
# 终端 1：挂载 3 个物理隔离角色目录并启动守护进程（自动等待全员 online）
powershell -ExecutionPolicy Bypass -File runs\task01_baseline\connect_agents.ps1

# 终端 2：监听 inbox/ 中途事件自动唤醒 Agent，并审计 shared_workspace/ 越权覆写
python scripts/benchmark_bridge/inbox_wakeup_bridge.py --run-dir runs\task01_baseline --mode auto

# 终端 3：启动基准导演定时投喂中途冲突事件（EV-01 / EV-02 / EV-03）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs\task01_baseline --mode timer --time-scale 1.0

# 终端 4：派发各角色隔离提示词触发协作（同时可打开浏览器 http://localhost:3001 实时围观）
python runs\task01_baseline\kickoff_prompts.py
```

## 5. 优雅收尾、导出 `collab_log.jsonl` 并计算三项指标
```powershell
# 1) 优雅停止所有角色 Agent 并清理末尾残留的“思考中”状态
python scripts/benchmark_bridge/stop_benchmark_run.py --run-dir runs\task01_baseline

# 2) 导出 collab_log.jsonl、自动计算交接完整率与冲突解决轮次、并生成大模型返工率裁判提示词 judge_prompt.md
python scripts/benchmark_bridge/export_collab_log.py --run-dir runs\task01_baseline --run-score

# 3) 将独立裁判大模型输出的 JSON 存为 runs\task01_baseline\judge_output.json 后合并汇总：
python scripts/benchmark_bridge/run_eval_suite.py --runs-root runs --merge-judge --summary-out runs/baseline_summary_5tasks.md
```
