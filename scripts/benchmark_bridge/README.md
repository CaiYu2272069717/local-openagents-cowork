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

原任务材料、冲突剧本和冲突评分口径保持不变。桥接初始化时用中立的角色简报，并从本次沙箱的共享规则副本中去掉预设的协调步骤。原始任务包不会被修改。导演仍负责复制文件；Agent 收到的是对应用户账号发的定向私聊，不会被提示去召集协作者或按指定协议确认。原有共享频道仍可供正常协作。

如果本地登录设置了共享口令，请先在需要登录的终端设置 `LOCAL_AUTH_SHARED_PASSCODE`，不要把口令写进运行目录。连接器采集接收证据需要新启动的 daemon；如果已有 daemon，实验启动脚本会拒绝继续，不会自动关闭现有会话。请用专用的本地实验环境运行，避免 `agn up` 顺带启动此前配置的其他 Agent。

```powershell
# 终端 1：给 3 个角色配置各自的工作目录并启动守护进程（自动等待全员 online）
powershell -ExecutionPolicy Bypass -File runs\task01_baseline\connect_agents.ps1

# 终端 2：按协作进度生成阶段标记、发送定向唤醒、审计共享区变动
python scripts/benchmark_bridge/inbox_wakeup_bridge.py --run-dir runs\task01_baseline --mode auto --stage-auto

# 终端 3：基准导演按阶段标记投喂冲突事件（EV-01 / EV-02 / EV-03）
python multiagent_office_benchmark/scripts/run_director.py watch --run-dir runs\task01_baseline --mode stage

# 终端 4：各用户私聊启动自己的 Agent；角色简报只从各自工作目录读取
python runs\task01_baseline\kickoff_prompts.py
```

阶段投喂是推荐方式：桥接发现第一条实质性 Agent 消息或 `agents/*/output/` 中的非隐藏文件后，等待工作区和回执安静 25 秒，再放行第一个事件。后续事件必须等前一个事件的所有目标文件已注入、唤醒已发送，且对应消息 ID 在目标 Agent 的轮次输入回执中出现，才开始等待安静。`--stage-quiet-sec` 默认 25 秒；`--stage-max-wait` 默认 240 秒，仅在活动门槛或回执门槛满足后限制最长安静等待，不会跳过门槛。每次放行写入 `triggers/<阶段>.ready` 和 `bridge_audit.jsonl` 的 `STAGE_TRIGGERED` 记录。

若需要复现旧式定时投喂，可去掉桥接的 `--stage-auto`，并将导演参数改为 `--mode timer --time-scale 1.0`。

## 5. 优雅收尾、导出 `collab_log.jsonl` 并计算三项指标
```powershell
# 1) 优雅停止所有角色 Agent 并清理末尾残留的“思考中”状态
python scripts/benchmark_bridge/stop_benchmark_run.py --run-dir runs\task01_baseline

# 2) 导出日志、生成两份裁判提示词和本轮的 EVALUATION_REPORT.md
python scripts/benchmark_bridge/export_collab_log.py --run-dir runs\task01_baseline --run-score

# 3) 保存独立裁判输出 judge_output.json 和 handoff_judge_output.json，更新每轮报告并输出 runs/summary.md
python scripts/benchmark_bridge/run_eval_suite.py --runs-root runs --merge-judge
```

每轮报告保存在 `<run_dir>/EVALUATION_REPORT.md`；还没合并的指标会明确标为待评审或未知。汇总路径可用 `--summary-out` 覆盖；单独运行 `score_metrics.py` 时也可用 `--emit-report-md <路径>` 输出 Markdown。

`agent_receipts.jsonl` 只记录可定位的输入消息 ID，不记录正文。回执已覆盖 Codex、OpenCode、Claude Code、Antigravity 的受支持调用路径；不覆盖 Agent 自行读取的外部文件、工具历史或旧会话记忆。只有能与本轮源消息匹配的轮次输入回执才算接收证据；验证到采集生效并合并语义裁判后，无可证实交接的接收方记零分，整轮按全部交接项计算。未验证到采集的旧运行保留未知，不补零。不从频道可见、点名或后来发言推断接收；实际进入输入也不代表理解或采用。关键词分仅供诊断参考，不替代语义评分。新版裁判提示词绑定了回执状态；旧版裁判结果合并前请重新生成提示词并重新裁判。工作目录并不是操作系统权限沙箱，勿用此演示配置处理真实敏感数据。
