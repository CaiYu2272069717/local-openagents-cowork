# Baseline 页面精简与全局文件修改历史设计方案

> **日期**：2026-12-06  
> **分支**：`feat/baseline-ui-polish`（基线标签：`baseline-6cda06a` @ `6cda06a`）  
> **状态**：已确认（选项 A）

## 1. 目标与背景

在进入研究问题一（RQ1）与研究问题二（RQ2）系统机制开发之前，按指导老师要求对现有 Baseline 前端工作区进行两项聚焦改造：
1. **全局可见的协作与文件修改过程**：工作区中的任意登录用户，均能查看全局的消息流转，以及所有用户与 Agent 在何时对哪些文件做了什么修改（版本演进与差异对比）。
2. **精简无关功能页面**：移除原 OpenAgents 中本项目未使用的导航页面（议题、浏览器、定时任务、知识库、技能中心、工作流）。

## 2. 非目标与约束

- 不修改现有 `GET /v1/events` 与 `GET /v1/files` 的私聊/文件可见性隔离逻辑，`会话` 侧栏、Agent 路由与 5 题 Benchmark 评测脚本行为保持不变。
- 不修改 SQLite/PostgreSQL 数据库表结构，直接兼容 `1126` 运行目录中已有的 5 题 Baseline 实测数据库（`openagents_local.db`）。
- 保留 `main @ 6cda06a` 基线提交（标记 `baseline-6cda06a`），所有改动在 `feat/baseline-ui-polish` 分支开发并同步至 `1126\openagents\openagents\workspace\` 验证。

## 3. 方案对比与选定方案

- **选项 A（已选）**：后端新增仅限工作区成员访问的只读全局协作聚合接口；前端「协作可视化」精简为「全局信息流」与「文件修改历史」两个标签页（移除「任务通知」）；左侧导航仅保留「会话」「协作可视化」「文件」（顶部保留「管理智能体 + 收件箱」）。
- **选项 B（未选）**：仅隐藏「议题」「浏览器」并保留「任务通知」；会残留无关页面，且 Baseline 下「任务通知」只是对消息流的重复分类，易与后续 RQ1 的定向通知/分级确认混淆。

## 4. 核心设计

### 4.1 后端只读全局协作接口（`backend/app/routers/collab.py`）
- `GET /v1/collab/overview?network=<id>&limit=500`
  - 校验工作区存在且调用方具备工作区访问凭据（`_resolve_workspace` + `_verify_workspace_access`）。
  - 返回工作区全局非噪声消息事件（含 `channel` 与 `direct`，过滤 `thinking/status/todos/tool_call/tool_result/heartbeat`）、全量文件生命周期事件（`workspace.file.uploaded / updated / deleted / restored`）以及全量文件记录（`active` 与 `deleted`）。
- `GET /v1/collab/files/{file_id}?network=<id>`
  - 校验工作区凭据且确认 `file_id` 属于该工作区后，返回文件字节流（带 RFC 5987 中文文件名 `Content-Disposition` 与 `X-Content-Type-Options: nosniff`），解决其他成员对私聊上传文件做预览/Diff/下载时触发 `403` 的问题。

### 4.2 前端「协作可视化」重构（`frontend/components/collab-viz/`）
- 移除 `task-notifications-panel.tsx` 与「任务通知」标签页。
- **标签一：全局信息流**：消费 `GET /v1/collab/overview`，展示所有人类角色、智能体与共享工作区的全局拓扑与逐轮回放；标注每轮来源（共享频道 / 私聊）；点击文件链接可跳转到「文件修改历史」并定位到对应文件。
- **标签二：文件修改历史**（原「快照视图」升级）：
  - 逻辑文件名归一化：剥离目录路径及后端自动生成的 `YYYYMMDD_HHMMSS_` 时间戳前缀，使同名文件的多次上传自动串为 `v1 → v2 → v3` 版本链。
  - **全局修改时间线视图**（默认）：按时间展示每次文件新增、版本更新、在线编辑、删除与恢复记录，明确标注时间、操作人（用户 / Agent 徽章）、动作类型、逻辑文件名与版本、体积变化及来源频道/私聊，支持按操作人类型筛选与文件名搜索。
  - **按文件版本与 Diff 视图**：左侧逻辑文件列表 + 版本链，右侧支持文本行级 Diff 对比（调用 `/v1/collab/files/{id}`）与二进制 Office 文件元信息/下载。

### 4.3 导航精简与快捷入口（`frontend/components/layout/`、`frontend/components/files/`）
- 从 `NavRail`、`NavMain`、`MobileHeader`、`MobileShell`、`Wrapper` 移除 `议题 (issues)`、`浏览器 (browser)`、`定时任务 (routines)`、`知识库 (knowledge)`、`技能中心 (skills)`、`工作流 (workflows)`。
- 在「文件」页顶栏增加「修改历史」按钮，一键切到「协作可视化 → 文件修改历史」。
