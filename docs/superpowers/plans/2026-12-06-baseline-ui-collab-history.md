# Baseline UI Polish & Global File Modification History Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every logged-in workspace user a global view of message flow and file modification history (who modified which file and when, with version grouping and diff), while removing unused OpenAgents feature pages from the navigation shell.

**Architecture:** Add a read-only workspace-member-scoped backend router (`/v1/collab/overview` and `/v1/collab/files/{file_id}`) without altering existing `/v1/events` or `/v1/files` isolation. Upgrade `components/collab-viz/` into two aligned global tabs (Global Message Flow + File Modification History with timeline and version diff modes), remove Task Notifications, and strip unused navigation entries (`issues`, `browser`, `routines`, `knowledge`, `skills`, `workflows`) across desktop and mobile shells.

**Tech Stack:** FastAPI + SQLAlchemy (Python 3.12, pytest), Next.js 16 + React 19 + TypeScript + Tailwind CSS (Vitest, tsc).

**Spec:** `docs/superpowers/specs/2026-12-06-baseline-ui-collab-history-design.md`

## Global Constraints

- Preserve `GET /v1/events` and `GET /v1/files` DM/file visibility isolation unchanged so `Threads` and benchmark scripts behave identically.
- Do not modify DB schema; must work directly against existing `openagents_local.db` records from the 5 baseline runs.
- Keep `main @ 6cda06a` intact (tagged `baseline-6cda06a`); commit all work on `feat/baseline-ui-polish` and sync changed files to `D:\ZJU\gradulation-design\1126\openagents\openagents\workspace\`.

## Review Focus

- Cross-workspace isolation: `GET /v1/collab/overview` and `GET /v1/collab/files/{file_id}` must reject non-members/unauthenticated callers (401) and files from another workspace (404).
- Non-ASCII filenames: downloading/previewing Chinese filenames via `GET /v1/collab/files/{file_id}` must encode RFC 5987 `Content-Disposition` cleanly without HTTP 500.
- Timestamp-prefixed filename grouping: `people/pmo_lead@local.test/20261201_114559_deck.pptx` and `people/pmo_lead@local.test/20261201_115052_deck.pptx` must group as `v1` and `v2` of `deck.pptx`, while non-timestamped filenames like `Week 21 状态看板.webproject.zip` remain untouched.
- Event/record deduplication: a file present in both `files` table and `workspace.file.uploaded` events must appear once (not twice) in the modification timeline, while subsequent `workspace.file.updated` / `deleted` / `restored` events appear as distinct history entries.
- Dangling navigation links: clicking a file link in Global Message Flow opens File Modification History focused on that file; clicking the shortcut in Files opens File Modification History directly; removed view IDs never trap the UI in an empty detail pane.

---

### Task 1: Backend global collaboration overview & file-read router

**Files:**
- Create: `openagents/workspace/backend/app/routers/collab.py`
- Modify: `openagents/workspace/backend/app/main.py:28` and `openagents/workspace/backend/app/main.py:802-806`
- Test: `openagents/workspace/backend/tests/test_collab_overview.py`

**Interfaces:**
- Produces:
  - `GET /v1/collab/overview?network=<id>&limit=500` → `{ code: 0, data: { events: list[dict], file_events: list[dict], files: list[dict] } }`
  - `GET /v1/collab/files/{file_id}?network=<id>&token=<optional>` → raw `Response` bytes with `Content-Disposition`, `Content-Length`, `X-Content-Type-Options: nosniff`

- [ ] **Step 1: Write failing backend tests in `openagents/workspace/backend/tests/test_collab_overview.py`**

Test cases:
1. `test_collab_overview_returns_global_messages_files_and_file_events_for_member`: creates workspace + two local users (Alice, Bob) + agent; posts a channel message, Alice's DM, Bob's DM, uploads a file in Alice's DM (v1 & v2), edits a markdown file (`PUT /v1/files/{id}/content`), and asserts Bob calling `GET /v1/collab/overview` receives all non-thinking messages (both DMs + channel), both uploaded files, and `workspace.file.uploaded` + `workspace.file.updated` events, while Bob calling `GET /v1/events` still does NOT see Alice's DM.
2. `test_collab_file_download_allows_workspace_member_and_blocks_cross_workspace`: Bob downloads Alice's DM-uploaded file (including a Chinese filename like `阶段报告.md`) via `GET /v1/collab/files/{file_id}?network=<ws>` → 200 with exact bytes & UTF-8 `Content-Disposition`; unauthenticated caller → 401; file from workspace B requested with workspace A's network → 404.

- [ ] **Step 2: Run pytest to verify tests fail**

Run: `D:\ZJU\gradulation-design\1126\openagents\openagents\workspace\backend\.venv\Scripts\pytest.exe tests/test_collab_overview.py -v` (workdir: `D:\ZJU\gradulation-design\local-openagents-cowork\openagents\workspace\backend`, `PYTHONPATH=.`)
Expected: FAIL (404 route not found).

- [ ] **Step 3: Implement `openagents/workspace/backend/app/routers/collab.py` and register in `app/main.py`**

Implement `router = APIRouter(prefix="/v1", tags=["collab"])` with:
- `get_collab_overview(network, limit=500, x_workspace_token, authorization, db)`
  - Uses `_resolve_workspace` + `_verify_workspace_access`.
  - Queries `EventRecord` for `workspace.message.posted` (filtering out payload `message_type` in `{"thinking", "status", "todos", "tool_call", "tool_result", "heartbeat"}`, ordered ascending by `timestamp`, capped at `limit`).
  - Queries `EventRecord` for `type.in_(("workspace.file.uploaded", "workspace.file.updated", "workspace.file.deleted", "workspace.file.restored"))` ordered ascending by `timestamp`.
  - Queries `FileRecord` for `workspace_id == str(workspace.id)` and `status.in_(("active", "deleted"))` ordered ascending by `created_at`.
- `download_collab_file(file_id, network, token, x_workspace_token, authorization, db)`
  - Uses `_resolve_workspace` + `_verify_workspace_access`, verifies `str(record.workspace_id) == str(workspace.id)` and `record.status in ("active", "deleted")`, reads bytes via `get_file_store().read(record.storage_key)`, and returns `Response` with safe inline/attachment RFC 5987 `Content-Disposition` and `X-Content-Type-Options: nosniff`.
- Register `collab` in `app/main.py` imports and `app.include_router(collab.router)`.

- [ ] **Step 4: Run pytest to verify tests pass**

Run: `D:\ZJU\gradulation-design\1126\openagents\openagents\workspace\backend\.venv\Scripts\pytest.exe tests/test_collab_overview.py tests/test_local_auth.py -v`
Expected: PASS.

- [ ] **Step 5: Commit Task 1**

```bash
git add openagents/workspace/backend/app/routers/collab.py openagents/workspace/backend/app/main.py openagents/workspace/backend/tests/test_collab_overview.py
git commit -m "feat(backend): add workspace-wide collab overview and file preview endpoints"
```

---

### Task 2: Frontend API client & global file modification history data derivations

**Files:**
- Modify: `openagents/workspace/frontend/lib/api.ts`
- Modify: `openagents/workspace/frontend/components/collab-viz/collab-viz-data.ts`
- Modify: `openagents/workspace/frontend/components/collab-viz/collab-viz-data.test.ts`

**Interfaces:**
- Consumes: Task 1's `GET /v1/collab/overview` and `GET /v1/collab/files/{file_id}`
- Produces:
  - `workspaceApi.getCollabOverview(limit?: number): Promise<CollabOverviewData>`
  - `workspaceApi.fetchCollabFile(fileId: string, signal?: AbortSignal): Promise<Response>`
  - `workspaceApi.downloadCollabFile(fileId: string, filename?: string): Promise<void>`
  - `normalizeLogicalFilename(rawFilename: string): string`
  - `buildSnapshotGroups(files: WorkspaceFile[]): SnapshotGroup[]` (with stripped logical filename, `sizeDelta`, `actorKind`, `actorLabel`)
  - `buildFileModificationHistory(files: WorkspaceFile[], fileEvents: ONMEvent[]): FileModificationEntry[]`

- [ ] **Step 1: Update `collab-viz-data.test.ts` with failing tests for new derivations**

Add tests for:
1. `normalizeLogicalFilename` stripping directory paths and `YYYYMMDD_HHMMSS_` prefixes while preserving non-timestamped / Chinese filenames.
2. `buildSnapshotGroups` grouping timestamped uploads of the same logical file into `v1 → v2 → v3`, computing `sizeDelta`, and distinguishing `human` vs `agent` actors.
3. `buildFileModificationHistory` combining `files` + `fileEvents` without duplicating `uploaded` records, properly attributing `created` vs `new_version` vs `updated` vs `deleted` vs `restored`, and sorting newest-first.
4. `buildFlowGraph` handling multiple humans' DMs and shared channel messages simultaneously.

- [ ] **Step 2: Implement `getCollabOverview`, `fetchCollabFile`, `downloadCollabFile` in `frontend/lib/api.ts`**

Add `CollabOverviewData` interface and methods on `WorkspaceApiClient`, mapping `raw.files` with `mapFileResponse`.

- [ ] **Step 3: Implement updated data derivations in `frontend/components/collab-viz/collab-viz-data.ts`**

- Implement `normalizeLogicalFilename(rawFilename: string): string` using `/^\d{8}_\d{6}_/`.
- Implement `resolveActor(raw: string): { kind: 'human' | 'agent' | 'system'; label: string }`.
- Upgrade `SnapshotVersion` with `logicalName`, `sizeDelta: number | null`, `actorKind: 'human' | 'agent' | 'system'`, `status: string`.
- Implement `FileModificationAction = 'created' | 'new_version' | 'updated' | 'deleted' | 'restored'` and `buildFileModificationHistory(files, fileEvents): FileModificationEntry[]`.
- Remove `buildTaskNotifications`, `TaskNotificationEntry`, `NotificationTier` (replaced by global file history).

- [ ] **Step 4: Sync & run Vitest for `collab-viz-data.test.ts`**

Sync changed files to `1126\openagents\openagents\workspace\frontend\` and run:
`npx vitest run components/collab-viz/collab-viz-data.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit Task 2**

```bash
git add openagents/workspace/frontend/lib/api.ts openagents/workspace/frontend/components/collab-viz/collab-viz-data.ts openagents/workspace/frontend/components/collab-viz/collab-viz-data.test.ts
git commit -m "feat(frontend): add global collab API client and file modification history derivations"
```

---

### Task 3: Upgrade CollabViz UI (Global Message Flow + File Modification History)

**Files:**
- Modify: `openagents/workspace/frontend/components/collab-viz/collab-viz-view.tsx`
- Modify: `openagents/workspace/frontend/components/collab-viz/message-flow-panel.tsx`
- Create: `openagents/workspace/frontend/components/collab-viz/file-history-panel.tsx`
- Delete: `openagents/workspace/frontend/components/collab-viz/snapshot-view-panel.tsx`
- Delete: `openagents/workspace/frontend/components/collab-viz/task-notifications-panel.tsx`

**Interfaces:**
- Consumes: Task 2 API methods & derivations; Task 4 `pendingCollabTab` / `consumeCollabTab` from `useLayout()` (optional prop/context hook)
- Produces: `<CollabVizView />` with 2 aligned tabs: `flow` (全局信息流) and `history` (文件修改历史)

- [ ] **Step 1: Create `file-history-panel.tsx`**

Build `<FileHistoryPanel groups={snapshotGroups} entries={historyEntries} focusedFileId={focusedFileId} onClearFocus={...} />`:
- Header sub-mode switcher: **「修改时间线」** (default) and **「版本与差异对比」**.
- **修改时间线**：actor filter pills (`全部` / `用户修改` / `Agent 修改`), filename search input, and chronological audit list showing timestamp, actor badge (用户 / Agent), action badge (`新建文件` / `更新版本 vN` / `在线编辑` / `已删除` / `已恢复`), logical filename + version pill, file size & delta, channel/DM source tag, and quick action buttons (`查看版本` / `对比差异` / `下载`).
- **版本与差异对比**：left column lists grouped logical files + `v1 → v2 → v3` version chain; right column loads text preview / line-by-line Diff via `workspaceApi.fetchCollabFile(...)` and binary download via `workspaceApi.downloadCollabFile(...)`.
- When `focusedFileId` is passed (e.g. from clicking a file ref in Global Message Flow), automatically switch to **「版本与差异对比」** and select the matching file group & version.

- [ ] **Step 2: Update `message-flow-panel.tsx` and `collab-viz-view.tsx`**

- `CollabVizView`: replace `pollEvents` + `useWorkspace().files` with `workspaceApi.getCollabOverview()`, remove `notifications` tab & `TaskNotificationsPanel`, render 2 tabs (`全局信息流` & `文件修改历史`), wire `onOpenFileHistory(fileId)` from `MessageFlowPanel` to `FileHistoryPanel`, and display accurate header summary metrics (`全局协作轮次`, `追踪文件`, `修改记录`).
- `MessageFlowPanel`: add global-view badge (`全局视角 · 频道 + 全员私聊`), show per-round scope badge (`私聊` vs `#频道`) in inspector and timeline list, and pass clicked `fileRef.fileId` to `onOpenFileHistory(fileId)`.
- Remove obsolete `snapshot-view-panel.tsx` and `task-notifications-panel.tsx`.

- [ ] **Step 3: Sync & verify TypeScript and Vitest**

Run in `1126\openagents\openagents\workspace\frontend`:
`npx tsc --noEmit` and `npx vitest run components/collab-viz/`
Expected: 0 TS errors, all tests PASS.

- [ ] **Step 4: Commit Task 3**

```bash
git add openagents/workspace/frontend/components/collab-viz/
git commit -m "feat(collab-viz): upgrade to global message flow and file modification history"
```

---

### Task 4: Remove unused OpenAgents feature pages from navigation & add Files shortcut

**Files:**
- Modify: `openagents/workspace/frontend/components/layout/layout-context.tsx`
- Modify: `openagents/workspace/frontend/components/layout/nav-rail.tsx`
- Modify: `openagents/workspace/frontend/components/layout/nav-main.tsx`
- Modify: `openagents/workspace/frontend/components/layout/mobile-header.tsx`
- Modify: `openagents/workspace/frontend/components/layout/mobile-shell.tsx`
- Modify: `openagents/workspace/frontend/components/layout/wrapper.tsx`
- Modify: `openagents/workspace/frontend/components/layout/list-panel.tsx`
- Modify: `openagents/workspace/frontend/components/layout/use-signal-notifications.ts`
- Modify: `openagents/workspace/frontend/components/files/file-grid.tsx`
- Modify: `openagents/workspace/frontend/components/layout/nav-rail.test.ts`

**Interfaces:**
- Produces:
  - `useLayout()` exposes `collabTabPending: 'flow' | 'history' | null`, `openCollabTab: (tab: 'flow' | 'history') => void`, `consumeCollabTab: () => void`
  - Clean desktop & mobile navigation showing only `threads`, `collab`, `files` (+ top `connect` & `inbox`, plus conditional `agents` when `services_enabled === true`).

- [ ] **Step 1: Update `nav-rail.test.ts` to pin the cleaned navigation surface**

Assert:
- Present: `views.threads`, `views.collab`, `views.files`, `views.inbox`
- Absent: `views.issues`, `views.browser`, `views.routines`, `views.knowledge`, `views.skills`, `views.workflows`, `views.tasks`

- [ ] **Step 2: Clean unused views from `nav-rail.tsx`, `nav-main.tsx`, `mobile-header.tsx`, `mobile-shell.tsx`, `wrapper.tsx`, `list-panel.tsx`, `use-signal-notifications.ts`, and `layout-context.tsx`**

- Keep `ViewMode` clean (or fallback any deep-linked removed view cleanly to `'threads'` so old URLs never show a blank screen).
- Add `collabTabPending` / `openCollabTab` / `consumeCollabTab` to `LayoutContext` and wire it in `CollabVizView` and `FileGrid` (compact `修改历史` button in `FileGrid` header).
- In `MobileHeader` bottom tabs: show `threads`, `collab`, `files` (instead of `browser`).

- [ ] **Step 3: Sync & run TypeScript check + layout & collab-viz Vitest suites**

Run in `1126\openagents\openagents\workspace\frontend`:
`npx tsc --noEmit`
`npx vitest run components/layout/nav-rail.test.ts components/collab-viz/collab-viz-data.test.ts`
Expected: 0 TS errors, all tests PASS.

- [ ] **Step 4: Commit Task 4**

```bash
git add openagents/workspace/frontend/components/layout/ openagents/workspace/frontend/components/files/file-grid.tsx openagents/workspace/frontend/components/collab-viz/collab-viz-view.tsx
git commit -m "feat(nav): remove unused feature pages and add file history shortcut"
```

---

### Task 5: Sync to `1126` runtime workspace & end-to-end verification against real 5-task DB

**Files:**
- Sync modified backend & frontend files from `local-openagents-cowork\openagents\workspace\` to `1126\openagents\openagents\workspace\`

- [ ] **Step 1: Sync all modified/added/deleted files to `1126\openagents\openagents\workspace\`**

Verify `diff` matches cleanly between `local-openagents-cowork` and `1126`.

- [ ] **Step 2: Run full focused backend + frontend verification suites**

- Backend pytest: `test_collab_overview.py`, `test_local_auth.py`, `test_file_content_edit.py`, `test_events.py`
- Frontend: `npx tsc --noEmit` and `npx vitest run components/collab-viz/ components/layout/`

- [ ] **Step 3: Live smoke test against existing `openagents_local.db` (Task 01 `1608327c`)**

Run a short Python check (using FastAPI `TestClient` or live server against `1126\openagents\openagents\workspace\backend\data\openagents_local.db` in read-only mode) logging in as `data_governance_lead@local.test` and verifying:
- `GET /v1/collab/overview?network=1608327c` returns all 30 non-thinking messages (channel + all 3 humans' DMs) and all 6 uploaded files across all 3 roles.
- `GET /v1/collab/files/<pmo_pptx_id>?network=1608327c` returns HTTP 200 (no 403).
