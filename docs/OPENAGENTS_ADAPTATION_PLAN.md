# OpenAgents 本地化改造与多智能体协作 Baseline 实验适配计划

> **For agentic workers:** 实施本计划时推荐逐 Task 推进并严格验证每个 Task 的验收命令（可使用 `subagent-driven-development` 或 `executing-plans`）。勾选框 (`- [ ]`) 用于追踪执行进度。

**Goal:** 将本地克隆的 `openagents` 改造为可离线/本机运行的低成本多账号多智能体协作 Baseline 平台，支持通过原生 `agn` 连接异构本地 CLI Agent（首推 OpenCode + 低成本 OpenAI 兼容 API/Ollama，后续可无缝混接 Codex CLI、Antigravity CLI、Claude Code 等）并具备真实 Office 文件读写能力，完整打通 `multiagent_office_benchmark` 5 个任务的三项指标测量闭环，同时给出面向甲方演示的飞书风格界面与过程可视化（任务通知、快照视图、Agent 信息流）演进规划。

**Architecture:** 采用 **“Docker 仅运行 PostgreSQL 16 + Windows 本机原生运行 FastAPI 后端、Next.js 16 前端与 `agn` Agent 连接器”** 的混合本地部署架构。后端复用已有的 HS256 `WORKSPACE_SESSION_SECRET` 离线验签机制新增轻量本地登录接口，前端解除 Firebase 与 `openagents.org` 强绑定；实验侧通过 `agn` 按角色物理隔离挂载 `<run_dir>/agents/<role>/` 目录，并新增轻量桥接脚本衔接 `run_director.py` 的沙箱初始化、中途 `inbox/` 事件唤醒及 `collab_log.jsonl` 自动导出。

**Tech Stack:** Python 3.12 (FastAPI, SQLAlchemy 2, Alembic, PyJWT, python-pptx/openpyxl/python-docx) · Node.js 24 (Next.js 16, React 19, Tailwind v4, Vitest) · PostgreSQL 16 (Docker) · `@openagents-org/agent-launcher` (`agn`) · OpenCode CLI / Codex CLI / Antigravity CLI / Claude Code CLI

**Spec / 参考输入:**
- 交接基准规范：`D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\` 及 `D:\ZJU\gradulation-design\1126\HANDOFF_SUMMARY_1119.md`
- 本周任务要求：`D:\ZJU\gradulation-design\1126\tasks.txt`
- OpenAgents 源码目录：`D:\ZJU\gradulation-design\1126\openagents\openagents\`

---

## Global Constraints（全局硬约束）

1. **源码边界与隔离**：所有对 OpenAgents 的改动限定在 `D:\ZJU\gradulation-design\1126\openagents\openagents\` 内部（建议单独切出本地分支 `feat/local-baseline`），绝不修改 `D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\` 下的原始基准文件。
2. **实验隔离红线**：每个被测 Agent 只能绑定到 `<run_dir>/agents/<role>/`，严禁访问 `orchestration/`、`ground_truth/`、`task_spec.md` 或其他角色的 `private_input/`；每次实验必须通过 `run_director.py init` 克隆干净沙箱，严禁手动复制带 NTFS Junction 的原目录。
3. **无外网 / 无 Firebase 依赖**：本地登录、邀请、建 Workspace、拉人进频道、Agent 通信与文件上传全程不得依赖 Firebase、Google Identity Toolkit、`openagents.org` 或 Resend 邮件服务；仅模型推理走低成本 OpenAI 兼容 API（如 DeepSeek / Qwen / 百炼）或本地 Ollama。
4. **异构 CLI 兼容（路线 A）**：本地 Agent 接入必须基于 OpenAgents 原生 `packages/agent-connector`（`agn`）协议，确保同一 Workspace 下可同时挂载 `opencode`、`codex`、`antigravity`、`claude`、`qwen-code` 等不同运行时。
5. **评测格式零魔改**：导出的 `collab_log.jsonl` 必须严格符合 `eval/LOG_FORMAT.md`（每行必含 `round`, `from_role`, `to_roles`, `action`, `conflict_id`, `content`），直接喂给 `eval/score_metrics.py` 即可零报错计算三项指标。
6. **优先级纪律**：严格按 **P0（本地跑通+多账号）→ P1（Agent 接入+5 题评测闭环）→ P2（飞书化界面与可视化）** 顺序实施，未跑通 5 题 Baseline 指标前不对前端做大范围视觉重构。
7. **Windows 平台规范**：所有脚本、路径默认值与子进程调用必须原生兼容 Windows（PowerShell / UTF-8 / 无 `/tmp` 硬编码 / 正确处理 NTFS Junction）。

---

## Review Focus（高风险失效模式与针对性防线）

以下 5 类边界问题最容易在实际运行 Baseline 实验时踩坑，每一条都已在对应 Task 中绑定了明确验证用例：

1. **Windows 路径与存储失败**：后端 `FILE_STORAGE_PATH` 默认写死 `/tmp/openagents_files`，且存储层拒绝路径中的反斜杠 `\` → **归属 Task 1**（改用 `tempfile.gettempdir()` 并验证本地文件上传/下载闭环）。
2. **邀请页与未登录态偷偷跳回 `openagents.org` 或 Firebase 假死 5 秒**：`app/invite/[token]/page.tsx:159` 传入 `{ forceCentral: true }` 会绕过 `isLocalhost()` 强制跳转公网；`openagents-auth-context.tsx` 会动态加载 Firebase 等待 5 秒超时 → **归属 Task 3**（测试本地打开 `/invite/<token>` 与 `/login` 时零外部请求、瞬时渲染）。
3. **多账号模拟的登录态串号**：不同浏览器（Chrome / Edge / Firefox / 无痕窗口）天然隔离 `localStorage`，但在同一浏览器开多标签页会互相覆盖 `oa_workspace_session` → **归属 Task 3**（默认支持多浏览器隔离，同时通过 `NEXT_PUBLIC_TAB_ISOLATED_AUTH=1` 提供 `sessionStorage` 单标签独立会话开关并做单测验证）。
4. **Office 二进制交付物回传缺失与 NTFS Junction 误过滤**：`packages/agent-connector/src/adapters/response-artifacts.js` 仅允许 `.html/.md`、上限 5MB，且 `fs.realpath()` 会把 `shared_workspace/` 的 NTFS Junction 解析到 `workingDir` 之外而静默丢弃 → **归属 Task 4**（扩展支持 `.pptx/.xlsx/.docx/.pdf/.json/.csv/.txt`、上限提至 20MB，并测试 `output/` 与 `shared_workspace` 路径边界）。
5. **中途冲突事件无人唤醒 & `DIRECT_OVERWRITE` 漏记**：`run_director.py watch` 向 `agents/<role>/inbox/` 投递事件文件后，基于消息轮询的 CLI Agent 处于空闲态不会主动读盘；同时 Baseline Agent 直接覆盖 `shared_workspace/` 文件若不监控落盘哈希变化，日志中会缺失 `DIRECT_OVERWRITE` 导致冲突指标失真 → **归属 Task 5 & Task 6**（通过轻量 `inbox_wakeup_bridge.py` 监控 `inbox/` 发送唤醒消息 + 监控 `shared_workspace/` 哈希变化自动记录文件改写审计事件）。

---

## 整体架构与文件改造地图

### 1. 本机运行拓扑（路线 A）

```text
┌─────────────────────────── Windows 本机 (localhost) ───────────────────────────┐
│                                                                                │
│  [Browser A: pmo_lead]   [Browser B: data_lead]   [Browser C: finance_lead]    │
│           │                        │                          │                │
│           └────────────────────────┴──────────────────────────┘                │
│                                    │ HTTP + SSE (http://localhost:3001)        │
│                                    ▼                                           │
│                    Next.js 16 Frontend (原生 npm run dev)                      │
│                      (本地登录页 + 本地邀请 + 飞书式三栏协作)                     │
│                                    │ REST + SSE (http://localhost:8000)        │
│                                    ▼                                           │
│                  FastAPI Backend (原生 uvicorn --port 8000)                    │
│                 ┌──────────────────┴────────────────────┐                      │
│                 ▼                                       ▼                      │
│      PostgreSQL 16 (Docker :5432)           LocalFileStore (.\data\files)      │
│      (events / files / approvals / users)                                      │
│                                    ▲                                           │
│                                    │ HTTP + SSE (--endpoint http://127.0.0.1:8000)
│                  ┌─────────────────┼─────────────────┐                         │
│                  ▼                 ▼                 ▼                         │
│         agn: opencode      agn: opencode/codex  agn: opencode/antigravity      │
│         (--path role_1)      (--path role_2)      (--path role_3)              │
│                  │                 │                 │                         │
│                  ▼                 ▼                 ▼                         │
│     runs/<exp>/agents/r1   runs/<exp>/agents/r2   runs/<exp>/agents/r3         │
│       ├─ private_input/      ├─ private_input/      ├─ private_input/          │
│       ├─ inbox/ ◄────────────┼─ inbox/ ◄────────────┼─ inbox/                  │
│       ├─ output/             ├─ output/             ├─ output/                 │
│       └─ shared_workspace/ ══╩═ shared_workspace/ ══╩═ shared_workspace/       │
│                 (Windows NTFS Junction 指向同一真实共享区)                       │
│                                                                                │
│  [run_director.py watch] ──投喂文件──► [inbox_wakeup_bridge.py] ──唤醒消息──► Backend
│  [export_collab_log.py]  ◄──拉取 events/files/audit── Backend ──► collab_log.jsonl
│  [score_metrics.py]      ◄──评测 collab_log.jsonl + output/ ────► metrics_final.json
└────────────────────────────────────────────────────────────────────────────────┘
```

### 2. 新增与修改文件清单

| 模块 | 操作 | 精确路径（相对 `D:\ZJU\gradulation-design\1126\`） | 职责说明 |
|---|---|---|---|
| **本地部署** | Create | `openagents/openagents/workspace/docker-compose.local-db.yml` | 仅起 PostgreSQL 16 的轻量 Compose，前后端本机原生跑 |
| **本地部署** | Create | `openagents/openagents/workspace/backend/.env.local.example` | 本地后端环境变量模板（含 `LOCAL_AUTH_ENABLED`、`WORKSPACE_SESSION_SECRET`、Windows 文件路径） |
| **本地部署** | Create | `openagents/openagents/workspace/frontend/.env.local.example` | 本地前端环境变量模板（`NEXT_PUBLIC_API_URL`、`NEXT_PUBLIC_LOCAL_AUTH=1`） |
| **本地部署** | Create | `scripts/start_local_openagents.ps1` / `scripts/stop_local_openagents.ps1` | Windows 一键启停 Postgres + 迁移 + 后端 + 前端 |
| **后端认证** | Modify | `openagents/openagents/workspace/backend/app/config.py:11-98` | 新增 `LOCAL_AUTH_ENABLED`、`LOCAL_AUTH_SHARED_PASSCODE`；修复 `FILE_STORAGE_PATH` 默认跨平台路径 |
| **后端认证** | Modify | `openagents/openagents/workspace/backend/app/routers/auth.py:1-175` | 新增 `POST /v1/auth/local-login` 与 `GET /v1/auth/local-accounts`（复用 `mint_workspace_session` + `get_or_create_user`） |
| **后端测试** | Create | `openagents/openagents/workspace/backend/tests/test_local_auth.py` | 覆盖本地登录、关闭开关返回 404/403、JWT 验签、本地邀请接受与多账号隔离 |
| **前端认证** | Modify | `openagents/openagents/workspace/frontend/lib/workspace-session.ts:1-116` | 新增 `localLogin()`、`fetchLocalAccounts()`，以及可选 `sessionStorage` 标签页隔离支持 |
| **前端认证** | Modify | `openagents/openagents/workspace/frontend/lib/auth-redirects.ts:1-65` | `LOCAL_AUTH` 开启时彻底禁止跳转 `openagents.org`（含覆盖 `forceCentral: true`） |
| **前端认证** | Modify | `openagents/openagents/workspace/frontend/lib/openagents-auth-context.tsx:35-120` | `LOCAL_AUTH` 开启时放行任意本地/局域网主机、跳过 Firebase 动态加载消除 5s 卡顿 |
| **前端认证** | Modify | `openagents/openagents/workspace/frontend/app/login/page.tsx:1-29` | 新增本地邮箱/昵称登录表单与预设角色一键登录按钮，登录后自动回跳 `returnTo` |
| **前端认证** | Modify | `openagents/openagents/workspace/frontend/app/page.tsx:865-935` | `SignInGate` 在本地模式下内嵌或跳转本地登录页，去除公网跳转链接 |
| **前端认证** | Modify | `openagents/openagents/workspace/frontend/app/invite/[token]/page.tsx:135-169` | 未登录时跳转本地 `/login?returnTo=/invite/<token>`，切换账号不跳公网 |
| **前端测试** | Create | `openagents/openagents/workspace/frontend/lib/__tests__/local-auth.test.ts` | Vitest 验证 `auth-redirects` 无外跳与 `workspace-session` 存储隔离逻辑 |
| **Agent 连接器** | Modify | `openagents/openagents/packages/agent-connector/src/adapters/response-artifacts.js:1-72` | 扩展自动上传白名单（含 `.pptx/.xlsx/.docx/.pdf/.json/.csv/.txt`）、上限 20MB、兼容受控目录解析 |
| **Agent 测试** | Create | `openagents/openagents/packages/agent-connector/test/response-artifacts-office.test.js` | 验证 Office 二进制产物识别、MIME 映射与目录穿越防护 |
| **实验桥接** | Create | `scripts/benchmark_bridge/setup_benchmark_run.py` | 一键调用 `run_director.py init` + 创建本地 Workspace/3 账号/频道 + 生成异构 `agn` 启动配置与提示词发送命令 |
| **实验桥接** | Create | `scripts/benchmark_bridge/inbox_wakeup_bridge.py` | 监听 `agents/<role>/inbox/` 投喂文件并向 OpenAgents 发唤醒消息；同时监控 `shared_workspace/` 文件哈希变化记录越权直接覆盖审计日志 |
| **评测导出** | Create | `scripts/benchmark_bridge/export_collab_log.py` | 从 OpenAgents 导出 `events`/`files`/`approvals` + 审计日志 → 标准 `collab_log.jsonl`，并调用 `score_metrics.py` 汇总 5 题三指标 |
| **实验测试** | Create | `scripts/benchmark_bridge/test_export_collab_log.py` | 使用模拟 OpenAgents 事件流验证导出 `collab_log.jsonl` 可被 `score_metrics.py` 零报错解析与计分 |

---

## Phase P0：底座本地化部署与多账号协作跑通（最高优先级）

> **阶段目标**：本机一键启动 OpenAgents（Docker Postgres + 原生前后端），无需任何外网/Firebase 账号即可通过 3 个不同浏览器窗口登录 3 个独立账号，完成建 Workspace、发邀请链接、加入同一频道并实时互发消息与上传文件。

### Task 1: 本地基础部署配置与 Windows 存储路径兼容

**Files:**
- Create: `openagents/openagents/workspace/docker-compose.local-db.yml`
- Create: `openagents/openagents/workspace/backend/.env.local.example`
- Create: `openagents/openagents/workspace/frontend/.env.local.example`
- Modify: `openagents/openagents/workspace/backend/app/config.py:92-98`
- Create: `scripts/start_local_openagents.ps1`
- Create: `scripts/stop_local_openagents.ps1`

**Interfaces:**
- Produces:
  - 本地 PostgreSQL 连接串：`postgresql://postgres:dev@127.0.0.1:5432/openagents_workspace`
  - 本地后端地址：`http://127.0.0.1:8000`
  - 本地前端地址：`http://localhost:3001`
  - Windows 兼容的文件存储默认路径 `Config.FILE_STORAGE_PATH`（指向 `<tempdir>/openagents_files` 或 `.env.local` 指定的 `.\data\files`）

- [ ] **Step 1: 编写 `config.py` Windows 默认路径与本地认证配置项的单测**
  在 `openagents/openagents/workspace/backend/tests/test_local_auth.py` 中先写入配置断言：未设置 `FILE_STORAGE_PATH` 时默认路径位于 `tempfile.gettempdir()` 下而非硬编码 `/tmp/openagents_files`；`LOCAL_AUTH_ENABLED` 默认为 `False`，设为 `"true"` 时为 `True`。

- [ ] **Step 2: 运行测试确认失败**
  Run: `cd openagents/openagents/workspace/backend && pytest tests/test_local_auth.py -k "config" -v`
  Expected: FAIL（`LOCAL_AUTH_ENABLED` 属性不存在 / 路径仍为 `/tmp/openagents_files`）。

- [ ] **Step 3: 修改 `app/config.py` 并创建本地 Compose 与环境变量模板**
  - 在 `app/config.py` 中：
    - 新增 `LOCAL_AUTH_ENABLED: bool = os.environ.get("LOCAL_AUTH_ENABLED", "false").lower() in ("true", "1", "yes")`
    - 新增 `LOCAL_AUTH_SHARED_PASSCODE: str = os.environ.get("LOCAL_AUTH_SHARED_PASSCODE", "")`
    - 将 `FILE_STORAGE_PATH` 默认值改为 `os.path.join(tempfile.gettempdir(), "openagents_files")`
  - 创建 `docker-compose.local-db.yml`：仅包含 `postgres:16-alpine` 服务（映射 `127.0.0.1:5432:5432`，数据卷 `pgdata_local`）。
  - 创建 `backend/.env.local.example`：预设 `DATABASE_URL`、`LOCAL_AUTH_ENABLED=true`、`WORKSPACE_SESSION_SECRET=local-dev-secret-change-me-32bytes`、`FRONTEND_BASE_URL=http://localhost:3001`、`PUBLIC_API_BASE=http://127.0.0.1:8000`、`FILE_STORAGE_PATH=./data/files`、`CORS_ORIGINS=*`。
  - 创建 `frontend/.env.local.example`：预设 `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000`、`NEXT_PUBLIC_LOCAL_AUTH=1`、`NEXT_PUBLIC_INLINE_LOGIN=1`、`NEXT_PUBLIC_FIRST_PARTY_HOSTNAMES=localhost,127.0.0.1`。
  - 创建 `scripts/start_local_openagents.ps1` 与 `stop_local_openagents.ps1`：启动 Postgres 容器 → 等待端口就绪 → `alembic upgrade head` → 启动 `uvicorn app.main:app --host 0.0.0.0 --port 8000` → 启动 `npm run dev`（3001 端口）。

- [ ] **Step 4: 验证单测与服务冷启动**
  Run: `cd openagents/openagents/workspace/backend && pytest tests/test_local_auth.py -k "config" -v`
  Run: `docker compose -f openagents/openagents/workspace/docker-compose.local-db.yml up -d` 及 `alembic upgrade head`，访问 `http://127.0.0.1:8000/health` 返回 `200 OK`。
  Expected: 测试 PASS，数据库迁移成功，后端健康检查通过。

---

### Task 2: 后端离线本地登录与多账号支撑接口

**Files:**
- Modify: `openagents/openagents/workspace/backend/app/routers/auth.py:1-175`
- Inspect/Verify: `openagents/openagents/workspace/backend/app/access.py:119-166` (`get_or_create_user`)
- Inspect/Verify: `openagents/openagents/workspace/backend/app/routers/workspaces.py:2729-2788`（确认邀请链接基于 `FRONTEND_BASE_URL` 拼接）
- Test: `openagents/openagents/workspace/backend/tests/test_local_auth.py`

**Interfaces:**
- Consumes:
  - `Config.LOCAL_AUTH_ENABLED`, `Config.LOCAL_AUTH_SHARED_PASSCODE`（Task 1）
  - 既有 `mint_workspace_session(claims)` & `workspace_session_enabled()`（`app/firebase_auth.py:247`）
  - 既有 `get_or_create_user(db, email, display_name=...)`（`app/access.py:119`）
- Produces:
  - `POST /v1/auth/local-login`
    - Request JSON: `{ "email": str, "display_name"?: str, "passcode"?: str }`
    - Response 200: `{ "code": 0, "data": { "session_token": str, "expires_at": ISO8601, "email": str, "display_name": str } }`
    - Errors: `403`（`LOCAL_AUTH_ENABLED` 未启用或口令错误）、`503`（`WORKSPACE_SESSION_SECRET` 未配置）、`422`（邮箱非法）
  - `GET /v1/auth/local-accounts`
    - Response 200: `{ "code": 0, "data": { "enabled": true, "accounts": [{ "email": str, "display_name": str }] } }`（返回库中已有本地账号，便于前端一键切换）

- [ ] **Step 1: 编写后端本地认证与邀请全链路测试**
  在 `tests/test_local_auth.py` 中增加以下用例：
  1. `test_local_login_disabled_by_default`：`LOCAL_AUTH_ENABLED=False` 时调用 `POST /v1/auth/local-login` 返回 `403`。
  2. `test_local_login_issues_valid_bearer_and_creates_user`：开启 `LOCAL_AUTH_ENABLED=True` 后，调用 `POST /v1/auth/local-login`（`alice@local.test`, `Alice`），拿到 `session_token` 后带上 `Authorization: Bearer <token>` 调 `GET /v1/account/workspaces` 返回 `200`（离线 HS256 验签，零外部网络请求）。
  3. `test_local_login_passcode_guard`：设置 `LOCAL_AUTH_SHARED_PASSCODE="demo123"` 后，错口令返回 `403`，正确口令返回 `200`。
  4. `test_local_two_users_invite_and_accept`：User A (`pmo@local.test`) 建 Workspace → 创建 open/email invite → User B (`data@local.test`) 离线登录后调用 `POST /v1/invites/{token}/accept` 成功成为 `member` 并能调用 `GET /v1/workspaces/{id}`。

- [ ] **Step 2: 运行测试确认失败**
  Run: `cd openagents/openagents/workspace/backend && pytest tests/test_local_auth.py -v`
  Expected: FAIL（`404 Not Found` on `/v1/auth/local-login`）。

- [ ] **Step 3: 在 `app/routers/auth.py` 实现本地登录与账号列表端点**
  - 新增 `LocalLoginRequest(BaseModel)`：`email: str`, `display_name: Optional[str] = None`, `passcode: Optional[str] = None`。
  - 实现 `POST /v1/auth/local-login`：校验 `config.LOCAL_AUTH_ENABLED`、`workspace_session_enabled()`、`config.LOCAL_AUTH_SHARED_PASSCODE`（若配置），规范化 `email = body.email.strip().lower()`，调用 `get_or_create_user(db, email=email, display_name=display_name)` 确保立即入库，调用 `mint_workspace_session({"email": email, "display_name": user.display_name, "email_verified": True})` 并返回与 `/v1/auth/session` 完全一致的结构。
  - 实现 `GET /v1/auth/local-accounts`：仅当 `LOCAL_AUTH_ENABLED` 为真时返回 `users` 表最近登录的 20 个账号摘要。
  - 核查 `app/routers/workspaces.py` 中邀请 URL 拼接逻辑，确保使用 `config.FRONTEND_BASE_URL`（本地配置为 `http://localhost:3001`）。

- [ ] **Step 4: 运行测试验证全部通过**
  Run: `cd openagents/openagents/workspace/backend && pytest tests/test_local_auth.py -v`
  Expected: 全部 PASS。

---

### Task 3: 前端去云端登录改造、本地多账号界面与邀请闭环

**Files:**
- Modify: `openagents/openagents/workspace/frontend/lib/workspace-session.ts:1-116`
- Modify: `openagents/openagents/workspace/frontend/lib/auth-redirects.ts:1-65`
- Modify: `openagents/openagents/workspace/frontend/lib/openagents-auth-context.tsx:35-125`
- Modify: `openagents/openagents/workspace/frontend/app/login/page.tsx:1-29`
- Modify: `openagents/openagents/workspace/frontend/app/page.tsx:690-715,865-935`
- Modify: `openagents/openagents/workspace/frontend/app/invite/[token]/page.tsx:135-169`
- Test: `openagents/openagents/workspace/frontend/lib/__tests__/local-auth.test.ts`

**Interfaces:**
- Consumes: `POST /v1/auth/local-login` & `GET /v1/auth/local-accounts`（Task 2）
- Produces:
  - `localLogin(email: string, displayName?: string, passcode?: string): Promise<WorkspaceSession>`（`lib/workspace-session.ts`）
  - `fetchLocalAccounts(): Promise<Array<{ email: string; displayName: string }>>`（`lib/workspace-session.ts`）
  - `isLocalAuthEnabled(): boolean`（基于 `NEXT_PUBLIC_LOCAL_AUTH === '1'`）
  - 可选单标签页隔离存储模式：`NEXT_PUBLIC_TAB_ISOLATED_AUTH === '1'` 时 `workspace-session.ts` 使用 `sessionStorage` 替代 `localStorage`（默认仍用 `localStorage`，兼容不同浏览器/无痕窗口模拟多账号）。

- [ ] **Step 1: 编写前端本地认证路由与会话存储单测**
  在 `lib/__tests__/local-auth.test.ts` 中编写 Vitest 用例：
  1. `NEXT_PUBLIC_LOCAL_AUTH=1` 时，`goToCentralLogin(undefined, { forceCentral: true })` 跳转到本地 `/login?returnTo=...`，绝不包含 `openagents.org`。
  2. `goToCentralLogout(signOut)` 仅执行本地 `signOut()` 并跳转到 `/login`，绝不跳 `https://openagents.org/logout`。
  3. `saveWorkspaceSession` / `loadWorkspaceSession` 在默认模式读写 `localStorage`，在 `tabIsolated=true` 时读写 `sessionStorage`。

- [ ] **Step 2: 运行测试确认失败**
  Run: `cd openagents/openagents/workspace/frontend && npx vitest run lib/__tests__/local-auth.test.ts`
  Expected: FAIL。

- [ ] **Step 3: 实施前端 6 处精准改造**
  1. `lib/workspace-session.ts`：新增 `localLogin()` 与 `fetchLocalAccounts()`；封装 `getStorage()` 支持 `NEXT_PUBLIC_TAB_ISOLATED_AUTH=1` 切换 `sessionStorage`。
  2. `lib/auth-redirects.ts`：当 `LOCAL_AUTH` 开启时，`goToCentralLogin`（即使收到 `forceCentral: true`）统一跳 `/login?returnTo=<pathname+search+hash>`；`goToCentralLogout` 仅登出并回 `/login`。
  3. `lib/openagents-auth-context.tsx`：`LOCAL_AUTH` 开启时，所有主机名均视作 `isOpenAgentsDomain = true`；若本地无 `stored` 会话，直接 `setLoading(false)`，**完全跳过 `import('./firebase')`**，根除 5 秒超时卡顿。
  4. `app/login/page.tsx`：`LOCAL_AUTH` 开启时渲染本地登录卡片（邮箱输入 + 昵称输入 + 可选口令 + 从 `fetchLocalAccounts()` 拉取的快速登录角色胶囊 + 3 个常用实验账号快捷填入），提交调用 `localLogin()` → `adoptWorkspaceSession()` → `window.location.replace(returnTo)`。
  5. `app/page.tsx`：`SignInGate` 在本地模式下直接引导或内嵌本地登录表单，移除退出/登录硬编码的 `https://openagents.org/*`。
  6. `app/invite/[token]/page.tsx`：本地模式下点击“登录后接受邀请”保留 `sessionStorage['oa-accept-invite']` 并跳本地 `/login?returnTo=/invite/${token}`，登录后自动回到邀请页完成加入。

- [ ] **Step 4: 验证前端单测、构建与多浏览器手测**
  Run: `cd openagents/openagents/workspace/frontend && npx vitest run lib/__tests__/local-auth.test.ts`
  Run: `cd openagents/openagents/workspace/frontend && npm run build`
  手工验证（多浏览器）：
  1. 用 Chrome 打开 `http://localhost:3001`，本地登录 `pmo@local.test`，新建 Workspace 并复制邀请链接（确认链接前缀是 `http://localhost:3001/invite/...`）。
  2. 用 Edge（或 Chrome 无痕窗口）打开邀请链接，本地登录 `data@local.test` 接受邀请，双方在同一频道互发消息实时同步，Network 面板零 `openagents.org` / `firebase` 请求。
  Expected: Vitest PASS、`npm run build` PASS、双浏览器实时协作成功。

---

## Phase P1：异构本地 Agent 接入与 5 题 Baseline 评测闭环

> **阶段目标**：通过 OpenAgents 原生 `agn` 接入本机 `opencode`（支持任意低成本 OpenAI 兼容模型/Ollama，同时兼容后续接入 `codex`、`antigravity`、`claude`），每个 Agent 严格挂载到独立角色目录并能真实修改 `.pptx/.xlsx/.docx/.md/.html/.json`；跑通 `task_01` 冒烟实验与全套 5 题评测，产出可复现的三项核心指标。

### Task 4: `agent-connector` 本地适配与 Office 产物回传增强

**Files:**
- Modify: `openagents/openagents/packages/agent-connector/src/adapters/response-artifacts.js:1-72`
- Test: `openagents/openagents/packages/agent-connector/test/response-artifacts-office.test.js`
- Verify: `openagents/openagents/packages/agent-connector/src/adapters/opencode.js`（确认自定义 `LLM_BASE_URL` 写入 `.opencode/opencode.json` 在 Windows 上无路径坑）

**Interfaces:**
- Consumes: 本地 OpenAgents API `POST /v1/files/base64`
- Produces:
  - 增强后的 `publishResponseArtifacts({ content, workingDir, upload, onError })`：
    - 扩展允许的交付物后缀：`.html`, `.htm`, `.md`, `.markdown`, `.pptx`, `.xlsx`, `.docx`, `.pdf`, `.json`, `.csv`, `.txt`
    - 对应准确 MIME 类型映射（如 `.pptx` → `application/vnd.openxmlformats-officedocument.presentationml.presentation` 等）
    - `MAX_BYTES` 从 5MB 提升到 20MB（兼容带图表的 PPTX/XLSX/PDF）
    - **NTFS Junction 安全兼容**：保留禁止 `..` 路径逃逸与隐藏目录（`.` 开头）的校验；对工作区内合法挂载的 `shared_workspace/` Junction，校验其词法路径位于 `workingDir` 内部且仅放行显式位于 `shared_workspace` 下的真实文件，同时维持 `output/` 的原有严格 `realpath` 校验。

- [ ] **Step 1: 编写 Office 产物自动回传与路径安全单测**
  创建 `packages/agent-connector/test/response-artifacts-office.test.js`（使用 `node:test`）：
  1. `localDocumentLinks` 能识别 `[修订稿](output/quarterly_governance_board_deck_revised.pptx)`、`[核算表](output/warranty_recovery_allocation.xlsx)`、`[状态](output/handbook_update_state.json)`、`[看板](output/status_dashboard.html)`。
  2. `publishResponseArtifacts` 能将真实 `.pptx` / `.xlsx` / `.json` 转 base64 调用 `upload` 并返回正确 MIME 类型，同时改写回复中的链接为 `/v1/files/<id>`。
  3. 路径逃逸测试：`[偷读](../../ground_truth/delivery_units.json)` 必须被拦截、不上传。

- [ ] **Step 2: 运行测试确认失败**
  Run: `cd openagents/openagents/packages/agent-connector && node --test test/response-artifacts-office.test.js`
  Expected: FAIL（当前正则仅匹配 `.html/.md`）。

- [ ] **Step 3: 修改 `response-artifacts.js` 并核验 `agn` 异构 CLI 配置法**
  - 更新 `response-artifacts.js` 的后缀正则、`MIME_BY_EXT` 字典、`MAX_BYTES = 20 * 1024 * 1024` 以及 `shared_workspace` 目录软链/Junction 兼容判断。
  - 验证本地 `agn` 命令（直接通过 `node openagents/openagents/packages/agent-connector/bin/openagents.js` 或本地 `npm link`）支持：
    - `--endpoint http://127.0.0.1:8000`
    - `--type opencode`（配合 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 接入 DeepSeek / Qwen / Ollama）
    - `--type codex`、`--type antigravity`、`--type claude`（混合异构接入示例）
    - `--path <run_dir>/agents/<role>` 物理目录绑定。

- [ ] **Step 4: 运行单测与回归测试**
  Run: `cd openagents/openagents/packages/agent-connector && node --test test/response-artifacts-office.test.js`
  Run: `cd openagents/openagents/packages/agent-connector && npm test`
  Expected: 新增测试 PASS，既有 connector 测试不退化。

---

### Task 5: Benchmark 实验编排桥接器（沙箱初始化 + 异构 Agent 挂载 + `inbox/` 唤醒与覆盖审计）

**Files:**
- Create: `scripts/benchmark_bridge/setup_benchmark_run.py`
- Create: `scripts/benchmark_bridge/inbox_wakeup_bridge.py`
- Create: `scripts/benchmark_bridge/README.md`

**Interfaces:**
- Consumes:
  - `D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\scripts\run_director.py`（`init` & `watch`）
  - 本地 OpenAgents REST API（`POST /v1/auth/local-login`, `POST /v1/workspaces`, `POST /v1/workspaces/{id}/invites`, `POST /v1/invites/{token}/accept`, `POST /v1/events`）
- Produces:
  1. `setup_benchmark_run.py --task <task_01..task_05> --run-dir <dir> [--agent-types pmo_lead=opencode,data_governance_lead=opencode,finance_procurement_lead=opencode]`：
     - 调用 `run_director.py init` 建好物理隔离目录和 NTFS Junction。
     - 调用本地 OpenAgents API 自动创建 1 个实验 Workspace、3 个角色对应人类账号、1 个共享协作频道（如 `task-collab`），把 3 个账号全部加入并写出 `<run_dir>/openagents_run.json`（含 `workspace_id`, `slug`, `workspace_token`, `channel_name`, `role_to_agent`, `role_to_email`）。
     - 生成该次实验专用的 `agn` 挂载命令脚本 `<run_dir>/connect_agents.ps1`（每个角色一个独立 Agent 名称与 `--path <run_dir>/agents/<role>`，支持命令行覆盖任意角色使用 `opencode` / `codex` / `antigravity` / `claude`）。
     - 生成首轮任务派发脚本 `<run_dir>/kickoff_prompts.py`（可一键将 `<run_dir>/prompts/<role>.md` 分别以对应人类账号发给对应 Agent，或供多浏览器手工粘贴演示）。
  2. `inbox_wakeup_bridge.py --run-dir <dir>`：
     - **Inbox 唤醒**：轮询 `<run_dir>/agents/<role>/inbox/`（每 2 秒），一旦检测到 `run_director.py watch` 投递新文件，立即通过 OpenAgents `POST /v1/events` 向该角色 Agent 发送定向唤醒消息（`@<agent_name> 你的工作区 inbox/<filename> 收到新的协同事件文件，请立即读取并按角色职责处理`），并将该触发记录写入 `<run_dir>/bridge_audit.jsonl`。
     - **Shared Workspace 越权覆盖检测**：启动时记录 `<run_dir>/shared_workspace/` 所有原始文件的 SHA-256 基线哈希；运行期间每 2 秒巡检，一旦发现共享底稿被直接修改/覆写，立即向 `<run_dir>/bridge_audit.jsonl` 写入一条 `SHARED_FILE_MODIFIED` 审计事件（含时间戳、文件路径、前后哈希、当前活跃 Agent 推断），用于导出 `DIRECT_OVERWRITE` 以客观评测 Baseline 的冲突破坏情况！

- [ ] **Step 1: 实现 `setup_benchmark_run.py`**
  支持 `--task-dir`、`--run-dir`、`--endpoint http://127.0.0.1:8000`、`--agent-map`（默认全 `opencode`，可传 `role=codex` 或 `role=antigravity`），幂等产出 `openagents_run.json`、`connect_agents.ps1` 与 `kickoff_prompts.py`。

- [ ] **Step 2: 实现 `inbox_wakeup_bridge.py`**
  无第三方重依赖（仅标准库 + `httpx`/`urllib`），支持 `--poll-interval 2.0`、`--mode auto|manual`（`manual` 模式只记审计日志不自动发唤醒消息，方便真人操作演示；`auto` 模式自动发唤醒消息支持全自动 5 题批量跑分）。

- [ ] **Step 3: 针对 `task_01_governance_board_ppt` 跑通端到端干跑验证**
  Run:
  ```powershell
  python scripts/benchmark_bridge/setup_benchmark_run.py `
    --task-dir D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\tasks\task_01_governance_board_ppt `
    --run-dir D:\ZJU\gradulation-design\1126\runs\task01_smoke
  ```
  检查：
  1. `runs/task01_smoke/agents/<role>/shared_workspace` 是指向 `runs/task01_smoke/shared_workspace` 的干净 Junction。
  2. OpenAgents 浏览器中可见新 Workspace 与 3 个角色成员。
  3. 手动往 `runs/task01_smoke/agents/pmo_lead/inbox/` 丢一个测试文件，`inbox_wakeup_bridge.py` 能在 3 秒内在频道中发出唤醒消息并写入 `bridge_audit.jsonl`。
  Expected: 沙箱、Workspace、唤醒桥接与哈希审计全部正常工作。

---

### Task 6: `collab_log.jsonl` 自动导出器与 5 题三指标评测流水线

**Files:**
- Create: `scripts/benchmark_bridge/export_collab_log.py`
- Create: `scripts/benchmark_bridge/run_eval_suite.py`
- Test: `scripts/benchmark_bridge/test_export_collab_log.py`

**Interfaces:**
- Consumes:
  - OpenAgents 后端 `GET /v1/events?network=<ws>&sort=asc`（及 `/v1/approvals`、`/v1/files`）
  - `<run_dir>/openagents_run.json`、`<run_dir>/bridge_audit.jsonl`、`<run_dir>/director_log.jsonl`
  - `D:\ZJU\gradulation-design\1119\multiagent_office_benchmark\eval\score_metrics.py`
- Produces:
  - `<run_dir>/collab_log.jsonl`（严格对齐 `eval/LOG_FORMAT.md` 6 大字段）
  - `<run_dir>/metrics_partial.json` + `<run_dir>/judge_prompt.md` +（经独立裁判大模型返回 `judge_output.json` 后的）`<run_dir>/metrics_final.json`
  - `runs/baseline_summary_5tasks.md`（5 题汇总表：协作返工率 / 冲突解决轮次 / 未解决冲突数 / 交接信息完整率 / 严格二值通过率）

**事件映射规则（OpenAgents → `eval/LOG_FORMAT.md`）：**
- **角色归一**：按 `openagents_run.json` 中的 `agent_name / email → role_id` 映射表归一化 `from_role` 与 `to_roles`（广播频道映射为其余角色或 `["all"]`，系统唤醒消息映射为 `from_role = "system"`）。
- **动作映射**：
  - `bridge_audit.jsonl` 中的 `SHARED_FILE_MODIFIED` → `DIRECT_OVERWRITE`（若在冲突未决窗口内覆写了共享底稿）。
  - OpenAgents 审批请求 (`approval.requested`) → `PROPOSE_PREVIEW`；审批通过/拒绝 (`approval.resolved`) → `CONFIRM_APPROVE` / `CONFIRM_REJECT`。
  - 含 `inbox_wakeup_bridge` 系统投喂触发 → `NOTIFY_IMMEDIATE`。
  - 其余角色间有效协作消息（含 `workspace.message.posted`、文件回传消息）→ 默认 `HANDOFF_SHARE`；同时支持可选 `--classify-with-llm`（按 `LOG_FORMAT.md` 第三节建议，用低成本模型对纯对话消息二次标注 `action` 与 `conflict_id`，兼顾 Baseline 裸跑与高准确度归因）。

- [ ] **Step 1: 编写导出器与 `score_metrics.py` 联调单测**
  在 `scripts/benchmark_bridge/test_export_collab_log.py` 中构造模拟的 OpenAgents `events` 列表 + `bridge_audit.jsonl`（含一条正常交接、一条 `SHARED_FILE_MODIFIED` 覆盖事件、一条审批通过事件），断言：
  1. 生成的 `collab_log.jsonl` 每行包含 `round`, `from_role`, `to_roles`, `action`, `conflict_id`, `content`。
  2. 直接调用 `score_metrics.py`（针对 `task_01_governance_board_ppt`）返回退出码 `0` 并成功产出 `metrics_partial.json`。

- [ ] **Step 2: 运行测试确认失败**
  Run: `pytest scripts/benchmark_bridge/test_export_collab_log.py -v`
  Expected: FAIL（`export_collab_log.py` 尚未创建）。

- [ ] **Step 3: 实现 `export_collab_log.py` 与 `run_eval_suite.py`**
  - `export_collab_log.py`：拉取完整事件流 + 合并 `bridge_audit.jsonl` → 按时间戳排序编排 `round`（1..N）→ 写出 `collab_log.jsonl`。
  - `run_eval_suite.py`：自动定位每个任务的预期最终产物路径（对照 `HANDOFF_SUMMARY_1119.md` 的 5 题产物表），调用 `score_metrics.py` 生成单题报告与 5 题总表。

- [ ] **Step 4: 验证单测并完成 Task 01~05 Baseline 实测**
  Run: `pytest scripts/benchmark_bridge/test_export_collab_log.py -v`
  实测顺序：
  1. 先完整跑通 **Task 01（治理会 PPT）**，验证 Agent 真实生成可打开的 `output/quarterly_governance_board_deck_revised.pptx`，检查三指标报告无异常。
  2. 依次跑通 **Task 02（PRD 拆解）→ Task 03（员工手册）→ Task 04（索赔核算 XLSX）→ Task 05（跨周看板 HTML/MD/TXT）**，汇总 5 题 Baseline 数据作为后续自研机制对比基准。
  Expected: 5 题全部产出真实最终产物 + `collab_log.jsonl` + `metrics_final.json`。

---

## Phase P2：飞书风格界面微调与过程可视化规划（Baseline 跑通后按余力实施）

> **规划原则**：严格复用 OpenAgents 现有的三栏框架（`NavRail` + `ListPanel` + `SidebarInset` / `ArtifactSplitView`）和实时 `LiveStream`（`/v1/events/live`），**不做推翻重写**，通过精准插槽完成产品化升级与甲方演示可视化。

### Task 7: 飞书风格产品化优化与三大可视化模块蓝图

#### 7.1 飞书风格产品化微调（低投入、高观感）
- **视觉与中文本地化**：
  - 落点：`workspace/frontend/app/globals.css`、`lib/i18n.ts`、`components/layout/nav-rail.tsx`
  - 改造点：默认启用中文界面词条与清爽浅色办公主题（类飞书灰白底 `#F5F6F7` + 品牌蓝主色 `#3370FF` + 清晰卡片描边）；在 `AppHeader` 增加当前协作任务状态条（显示当前登录角色身份标签 + 在线成员/Agent 数量 + 快速切换账号提示，避免 Demo 像开发者控制台）。
- **人/Agent 身份清晰分层**：
  - 落点：`components/chat/chat-messages.tsx`、`components/layout/nav-rail.tsx`
  - 改造点：明确区分人类角色徽章（如 `PMO 负责人 · 人`）与 Agent 徽章（如 `@pmo-agent · OpenCode` / `Codex` / `Antigravity`），并在侧边栏固定显示角色归属关系。

#### 7.2 模块一：任务通知中心（Task Notifications）
- **展示目标**：向甲方直观体现“强冲突即时弹窗/置顶提醒 vs 非冲突汇总摘要（`NOTIFY_IMMEDIATE` / `NOTIFY_DIGEST`）”的分级通知能力。
- **前端插槽**：
  - 复用 `lib/workspace-context.tsx` 的 `LiveStream` 订阅和 `components/layout/use-signal-notifications.ts`。
  - 增强 `components/layout/notifications-menu.tsx` 与 `components/inbox/inbox-view.tsx`：按「需立即确认（冲突/审批）」「交接动态（信息同步）」「汇总摘要」三栏分组，高优冲突事件触发 `sonner` 交互式 Toast 并支持一键跳转对应消息/文档快照。
- **后端支撑（轻量）**：复用既有 `notifications` 表与 `events` 流，在 `metadata` 中透传 `priority: immediate|digest` 与 `conflict_id` 即可，零破坏既有表结构。

#### 7.3 模块二：快照与差异预览视图（Snapshot & Diff View）
- **展示目标**：展示共享文档在协作前后的版本演进（基线版 → 预览提案版 → 确认定稿版），为后续接入“非冲突式修改协议（`PROPOSE_PREVIEW` → `MERGE_FINAL`）”铺路。
- **前端插槽**：
  - 直接挂载到已有的右侧分屏容器 `components/layout/artifact-split-view.tsx` & `components/artifacts/artifact-panel.tsx`（在 `ChatViewHeader` 加一个「快照视图」开关，左聊右看，不破坏主布局）。
  - 展示内容：时间轴式版本列表（版本号、提交角色、关联冲突 ID、审批状态）+ 选中版本的在线预览（复用已有的 Markdown / `docx-stage.tsx` / `xlsx-stage.tsx` / HTML 预览器）或文本/结构化变更摘要卡片。
- **后端支撑（轻量）**：复用 `files` 表（按文件名分组历史版本记录）或新增轻量只读端点 `GET /v1/workspaces/{id}/snapshots` 读取 `<run_dir>` / 存储区中的版本快照元信息。

#### 7.4 模块三：Agent 间信息传递过程可视化（Agent Message-Flow Visualization）
- **展示目标**：用一张动态拓扑/泳道图向甲方实时呈现“谁掌握了什么信息 → 交接给了谁 → 在哪触发冲突 → 谁已完成确认”，把黑盒多 Agent 对话变成一目了然的系统运行逻辑。
- **前端插槽**：
  - 在 `components/layout/layout-context.tsx:22` 的 `ViewMode` 中新增 `'flow'`（或在 `components/monitor/monitor-grid.tsx` / `ArtifactSplitView` 中作为可切换标签页），复用 `useLiveStream()`（`lib/live-stream-context.tsx`）实时接收 `ONMEvent`。
  - 视图设计（纯轻量化 SVG + React 组件，可参考 `components/workflows/workflow-step-canvas.tsx` 风格，零重依赖）：
    - **节点层**：3 组「人类角色 ↔ 本地 Agent」节点 + 中央「共享工作区」节点（实时亮起 `idle / working / waiting_approval` 状态环）。
    - **连线层**：每产生一条消息/交接/审批事件，绘制带方向与动效的脉冲连线，标注动作标签（`交接` / `预览提案` / `异议评论` / `确认通过` / `直接覆盖警告`）。
    - **底部时间轴回放条**：支持实验结束后拖动 `round 1..N` 回放整场协作轨迹（直接读取 `collab_log.jsonl` 或 `/v1/events`），非常适合向甲方复盘对比 Baseline 与后续自研方案的差异。

---

## 实施里程碑与时间建议

| 阶段 | 包含任务 | 核心交付物与验收标准 |
|---|---|---|
| **M1（第 1 天）** | Task 1 ~ Task 3 | 本机一键启停 OpenAgents；3 个浏览器登录 3 个本地账号完成邀请与群聊，零外网依赖 |
| **M2（第 2 天）** | Task 4 ~ Task 5 | `agn` 连上本地 OpenCode（低成本模型），验证可真实修改 `.pptx/.xlsx` 并自动回传；`inbox/` 唤醒与覆盖审计跑通 |
| **M3（第 3~4 天）** | Task 6 | 完成 Task 01~05 全套 Baseline 实测，产出 5 份 `collab_log.jsonl`、`metrics_final.json` 与汇总基线报告 |
| **M4（余力推进）** | Task 7 | 落地飞书浅色中文微调 + 任务通知分流 + 快照分屏 + Agent 信息流拓扑回放原型 |
