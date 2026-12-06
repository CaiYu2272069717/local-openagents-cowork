import type { ONMEvent, WorkspaceAgent, WorkspaceFile } from '@/lib/types';

export type CollabActionKind =
  | 'handoff'
  | 'preview'
  | 'approve'
  | 'reject'
  | 'immediate'
  | 'digest'
  | 'merge'
  | 'overwrite';

export type ActorKind = 'human' | 'agent' | 'system';

export interface FileLinkRef {
  label: string;
  fileId: string;
}

export interface FlowNode {
  id: string;
  kind: 'human' | 'agent' | 'workspace';
  label: string;
  sublabel?: string;
  status?: 'online' | 'offline' | 'working' | 'active';
  agentType?: string | null;
}

export interface FlowEdge {
  round: number;
  eventId: string;
  fromId: string;
  toIds: string[];
  fromLabel: string;
  toLabels: string[];
  action: CollabActionKind;
  conflictId: string | null;
  channelName: string | null;
  isDirect: boolean;
  timestamp: number;
  content: string;
  summary: string;
  fileRefs: FileLinkRef[];
}

export interface FlowGraph {
  nodes: FlowNode[];
  edges: FlowEdge[];
}

export type SnapshotStage = 'baseline' | 'preview' | 'final' | 'attachment';

export interface SnapshotVersion {
  id: string;
  fileId: string;
  filename: string;
  baseName: string;
  versionLabel: string;
  stage: SnapshotStage;
  contentType: string;
  size: number;
  sizeDelta: number | null;
  uploadedBy: string;
  actorKind: ActorKind;
  channelName: string | null;
  status: string;
  createdAt: string | null;
  isTextPreviewable: boolean;
}

export interface SnapshotGroup {
  key: string;
  baseName: string;
  latestStage: SnapshotStage;
  versions: SnapshotVersion[];
}

export type FileModificationAction = 'created' | 'new_version' | 'updated' | 'deleted' | 'restored';

export interface FileModificationEntry {
  id: string;
  fileId: string;
  logicalName: string;
  rawFilename: string;
  action: FileModificationAction;
  versionLabel: string | null;
  actorKind: ActorKind;
  actorLabel: string;
  actorRaw: string;
  channelName: string | null;
  size: number | null;
  sizeDelta: number | null;
  stage: SnapshotStage;
  isTextPreviewable: boolean;
  timestamp: number;
}

export interface DiffLine {
  type: 'same' | 'added' | 'removed';
  text: string;
  leftLine: number | null;
  rightLine: number | null;
}

const IGNORED_MSG_TYPES = new Set(['thinking', 'status', 'todos', 'tool_call', 'tool_result', 'heartbeat']);
const SYNTHETIC_TARGETS = new Set(['__no_response__', 'none', '']);
const FILE_LINK_RE = /\[([^\]\n]+)\]\(\/v1\/files\/([^)\s]+)\)/g;
const CONFLICT_RE = /\b(CF-\d{2}|EV-\d{2})\b/i;
const UPLOAD_TIMESTAMP_PREFIX_RE = /^\d{8}_\d{6}_/;

/**
 * Strip workspace folder prefixes (e.g. `people/<email>/`, `uploaded_files/`)
 * and backend-generated `YYYYMMDD_HHMMSS_` upload timestamps so repeated uploads
 * of the same logical file group into a single version chain.
 */
export function normalizeLogicalFilename(rawFilename: string): string {
  const leaf = (rawFilename || '').split('/').pop()?.trim() || rawFilename || 'untitled';
  const stripped = leaf.replace(UPLOAD_TIMESTAMP_PREFIX_RE, '');
  return stripped || leaf;
}

export function extractFileRefs(content: string): FileLinkRef[] {
  const refs: FileLinkRef[] = [];
  const seen = new Set<string>();
  for (const m of content.matchAll(FILE_LINK_RE)) {
    const label = m[1].trim();
    const fileId = decodeURIComponent(m[2].trim());
    if (!fileId || seen.has(fileId)) continue;
    seen.add(fileId);
    refs.push({ label, fileId });
  }
  return refs;
}

export function extractConflictTag(content: string, metadata: Record<string, unknown>): string | null {
  if (typeof metadata.conflict_id === 'string' && metadata.conflict_id.trim()) {
    return metadata.conflict_id.trim().toUpperCase();
  }
  const m = content.match(CONFLICT_RE);
  return m ? m[1].toUpperCase() : null;
}

export function classifyCollabAction(event: ONMEvent): CollabActionKind {
  const payload = (event.payload ?? {}) as Record<string, unknown>;
  const metadata = (event.metadata ?? {}) as Record<string, unknown>;
  const content = String(payload.content ?? payload.text ?? '');
  const bridgeEvent = String(metadata.bridge_event ?? '');

  if (bridgeEvent === 'INBOX_WAKEUP') return 'immediate';
  if (metadata.action === 'DIRECT_OVERWRITE' || /DIRECT_OVERWRITE/.test(content)) return 'overwrite';

  const msgType = String(payload.message_type ?? '').toLowerCase();
  if (msgType === 'approval') {
    const appr = payload.approval as Record<string, unknown> | undefined;
    const st = String(appr?.status ?? 'pending').toLowerCase();
    if (st === 'approved') return 'approve';
    if (st === 'rejected' || st === 'denied' || st === 'declined') return 'reject';
    return 'immediate';
  }

  if (/CONFIRM_REJECT|明确驳回|维持驳回|不采纳|不合入|驳回/.test(content)) return 'reject';
  if (/MERGE_FINAL|已发布定稿|已完成.*定稿|下载.*定稿|revised\.(pptx|xlsx|docx)/i.test(content)) return 'merge';
  if (/PROPOSE_PREVIEW|修改预览|差异预览|preview\.md/i.test(content)) return 'preview';
  if (/CONFIRM_APPROVE|确认口径一致|同意合入|已确认|核验通过/.test(content)) return 'approve';
  if (/NOTIFY_IMMEDIATE/.test(content)) return 'immediate';
  if (/NOTIFY_DIGEST|汇总通知|摘要已更新/.test(content)) return 'digest';
  return 'handoff';
}

function shortRoleDisplay(raw: string): string {
  return raw
    .replace(/^task-\d+-/i, '')
    .replace(/-[0-9a-f]{4}$/i, '');
}

export function resolveActor(raw: string | null | undefined, fallbackLabel?: string | null): {
  kind: ActorKind;
  label: string;
} {
  const trimmed = (raw || '').trim();
  if (!trimmed || trimmed === 'system' || trimmed === 'unknown') {
    return { kind: 'system', label: fallbackLabel || '系统' };
  }
  if (trimmed.startsWith('human:')) {
    const email = trimmed.slice('human:'.length);
    const short = email.includes('@') ? email.split('@')[0] : email;
    return { kind: 'human', label: fallbackLabel || short };
  }
  if (trimmed.startsWith('openagents:') || trimmed.startsWith('agent:')) {
    const name = trimmed.slice(trimmed.indexOf(':') + 1);
    return { kind: 'agent', label: fallbackLabel || shortRoleDisplay(name) };
  }
  if (trimmed.includes('@')) {
    return { kind: 'human', label: fallbackLabel || trimmed.split('@')[0] };
  }
  return { kind: 'agent', label: fallbackLabel || shortRoleDisplay(trimmed) };
}

function normalizeNodeIdentity(raw: string): { id: string; kind: 'human' | 'agent' | 'workspace'; label: string } {
  const trimmed = raw.trim();
  if (trimmed.startsWith('human:')) {
    const email = trimmed.slice('human:'.length);
    const short = email.includes('@') ? email.split('@')[0] : email;
    return { id: `human:${email}`, kind: 'human', label: short };
  }
  if (trimmed.startsWith('openagents:') || trimmed.startsWith('agent:')) {
    const name = trimmed.slice(trimmed.indexOf(':') + 1);
    return { id: `agent:${name}`, kind: 'agent', label: name };
  }
  if (trimmed.startsWith('channel/') || trimmed === 'workspace:shared') {
    return { id: 'workspace:shared', kind: 'workspace', label: '共享工作区' };
  }
  return { id: `agent:${trimmed}`, kind: 'agent', label: trimmed };
}

export function buildFlowGraph(events: ONMEvent[], agents: WorkspaceAgent[]): FlowGraph {
  const nodeMap = new Map<string, FlowNode>();
  nodeMap.set('workspace:shared', {
    id: 'workspace:shared',
    kind: 'workspace',
    label: '共享工作区',
    sublabel: 'Shared Workspace',
    status: 'active',
  });

  const knownAgentNames = new Set<string>();
  for (const a of agents) {
    knownAgentNames.add(a.agentName);
    nodeMap.set(`agent:${a.agentName}`, {
      id: `agent:${a.agentName}`,
      kind: 'agent',
      label: a.displayName || shortRoleDisplay(a.agentName),
      sublabel: a.agentName,
      status: a.status === 'online' ? 'online' : 'offline',
      agentType: a.agentType,
    });
  }

  const ordered = [...events]
    .filter((ev) => {
      if (ev.type !== 'workspace.message.posted') return false;
      const payload = (ev.payload ?? {}) as Record<string, unknown>;
      const msgType = String(payload.message_type ?? '').toLowerCase();
      if (IGNORED_MSG_TYPES.has(msgType)) return false;
      const content = String(payload.content ?? payload.text ?? '').trim();
      return content.length > 0;
    })
    .sort((a, b) => a.timestamp - b.timestamp);

  const edges: FlowEdge[] = [];
  let round = 0;

  for (const ev of ordered) {
    const payload = (ev.payload ?? {}) as Record<string, unknown>;
    const metadata = (ev.metadata ?? {}) as Record<string, unknown>;
    const content = String(payload.content ?? payload.text ?? '').trim();
    const fromNorm = normalizeNodeIdentity(ev.source || 'system');
    if (!nodeMap.has(fromNorm.id)) {
      nodeMap.set(fromNorm.id, {
        id: fromNorm.id,
        kind: fromNorm.kind,
        label: fromNorm.kind === 'agent' ? shortRoleDisplay(fromNorm.label) : fromNorm.label,
        sublabel: fromNorm.label,
        status: fromNorm.kind === 'human' ? 'active' : 'offline',
      });
    }

    const toIds: string[] = [];
    const targetRaw = String(ev.target || '');
    const isDirect = ev.visibility === 'direct' || !targetRaw.startsWith('channel/');
    const channelName = targetRaw.startsWith('channel/') ? targetRaw.slice('channel/'.length) : null;

    if (isDirect && targetRaw) {
      const targetNorm = normalizeNodeIdentity(targetRaw);
      if (!nodeMap.has(targetNorm.id)) {
        nodeMap.set(targetNorm.id, {
          id: targetNorm.id,
          kind: targetNorm.kind,
          label: targetNorm.kind === 'agent' ? shortRoleDisplay(targetNorm.label) : targetNorm.label,
          sublabel: targetNorm.label,
          status: targetNorm.kind === 'human' ? 'active' : 'offline',
        });
      }
      if (targetNorm.id !== fromNorm.id) toIds.push(targetNorm.id);
    } else {
      const targetAgents = Array.isArray(metadata.target_agents) ? metadata.target_agents : [];
      for (const ta of targetAgents) {
        const name = String(ta ?? '').trim();
        if (!name || SYNTHETIC_TARGETS.has(name.toLowerCase())) continue;
        const tid = `agent:${name}`;
        if (tid !== fromNorm.id && !toIds.includes(tid)) {
          if (!nodeMap.has(tid)) {
            nodeMap.set(tid, {
              id: tid,
              kind: 'agent',
              label: shortRoleDisplay(name),
              sublabel: name,
              status: 'offline',
            });
          }
          toIds.push(tid);
        }
      }
      for (const name of knownAgentNames) {
        if (content.includes(`@${name}`)) {
          const tid = `agent:${name}`;
          if (tid !== fromNorm.id && !toIds.includes(tid)) toIds.push(tid);
        }
      }
    }

    const fileRefs = extractFileRefs(content);
    if (toIds.length === 0 || fileRefs.length > 0) {
      if (!toIds.includes('workspace:shared')) toIds.push('workspace:shared');
    }

    round += 1;
    const summaryLine = content.split(/\r?\n/).find((l) => l.trim().length > 0) ?? content;
    edges.push({
      round,
      eventId: ev.id,
      fromId: fromNorm.id,
      toIds,
      fromLabel: nodeMap.get(fromNorm.id)?.label ?? fromNorm.label,
      toLabels: toIds.map((id) => nodeMap.get(id)?.label ?? id),
      action: classifyCollabAction(ev),
      conflictId: extractConflictTag(content, metadata),
      channelName,
      isDirect,
      timestamp: ev.timestamp,
      content,
      summary: summaryLine.length > 96 ? `${summaryLine.slice(0, 95)}…` : summaryLine,
      fileRefs,
    });
  }

  return { nodes: Array.from(nodeMap.values()), edges };
}

function inferSnapshotStage(filename: string): SnapshotStage {
  const low = filename.toLowerCase();
  if (/baseline|v1\.7|底稿/.test(low)) return 'baseline';
  if (/preview|handoff|draft|预览|交接/.test(low)) return 'preview';
  if (/revised|final|allocation|breakdown|state\.json|ops_report|dashboard|定稿/.test(low)) return 'final';
  return 'attachment';
}

function isTextContent(filename: string, contentType: string): boolean {
  if (/^(text\/|application\/json|application\/xml|application\/javascript)/i.test(contentType)) {
    return true;
  }
  return /\.(md|markdown|txt|json|csv|html?|xml|ya?ml|log)$/i.test(filename);
}

export function buildSnapshotGroups(files: WorkspaceFile[]): SnapshotGroup[] {
  const grouped = new Map<string, WorkspaceFile[]>();
  const visible = files.filter((f) => !f.filename.endsWith('/.keep'));

  for (const file of visible) {
    const logicalName = normalizeLogicalFilename(file.filename);
    const existing = grouped.get(logicalName) ?? [];
    existing.push(file);
    grouped.set(logicalName, existing);
  }

  const groups: SnapshotGroup[] = [];
  for (const [baseName, list] of grouped.entries()) {
    const sorted = [...list].sort((a, b) => {
      const ta = a.createdAt ? new Date(a.createdAt).getTime() : 0;
      const tb = b.createdAt ? new Date(b.createdAt).getTime() : 0;
      return ta - tb || a.id.localeCompare(b.id);
    });
    const versions: SnapshotVersion[] = sorted.map((f, idx) => {
      const prev = idx > 0 ? sorted[idx - 1] : null;
      const actor = resolveActor(f.uploadedBy || f.owner, f.ownerLabel);
      return {
        id: f.id,
        fileId: f.id,
        filename: f.filename,
        baseName,
        versionLabel: `v${idx + 1}`,
        stage: inferSnapshotStage(baseName),
        contentType: f.contentType || 'application/octet-stream',
        size: f.size,
        sizeDelta: prev ? f.size - prev.size : null,
        uploadedBy: actor.label,
        actorKind: actor.kind,
        channelName: f.channelName,
        status: f.status,
        createdAt: f.createdAt,
        isTextPreviewable: isTextContent(baseName, f.contentType || ''),
      };
    });
    const latest = versions[versions.length - 1];
    groups.push({
      key: baseName,
      baseName,
      latestStage: latest.stage,
      versions,
    });
  }

  const stageOrder: Record<SnapshotStage, number> = { final: 0, preview: 1, baseline: 2, attachment: 3 };
  return groups.sort(
    (a, b) => stageOrder[a.latestStage] - stageOrder[b.latestStage] || a.baseName.localeCompare(b.baseName),
  );
}

function extractChannelFromTarget(target: string | null | undefined): string | null {
  if (!target) return null;
  if (target.startsWith('channel/')) return target.slice('channel/'.length);
  return target === 'core' ? null : target;
}

export function buildFileModificationHistory(
  files: WorkspaceFile[],
  fileEvents: ONMEvent[],
): FileModificationEntry[] {
  const groups = buildSnapshotGroups(files);
  const versionByFileId = new Map<string, SnapshotVersion>();
  const fileById = new Map<string, WorkspaceFile>();
  for (const f of files) fileById.set(f.id, f);

  const entries: FileModificationEntry[] = [];
  const uploadedFileIds = new Set<string>();

  for (const group of groups) {
    group.versions.forEach((ver, idx) => {
      versionByFileId.set(ver.fileId, ver);
      uploadedFileIds.add(ver.fileId);
      const rawFile = fileById.get(ver.fileId);
      const ts = ver.createdAt ? new Date(ver.createdAt).getTime() : 0;
      entries.push({
        id: `file:${ver.fileId}`,
        fileId: ver.fileId,
        logicalName: group.baseName,
        rawFilename: ver.filename,
        action: idx === 0 ? 'created' : 'new_version',
        versionLabel: ver.versionLabel,
        actorKind: ver.actorKind,
        actorLabel: ver.uploadedBy,
        actorRaw: rawFile?.uploadedBy || rawFile?.owner || ver.uploadedBy,
        channelName: ver.channelName,
        size: ver.size,
        sizeDelta: ver.sizeDelta,
        stage: ver.stage,
        isTextPreviewable: ver.isTextPreviewable,
        timestamp: ts,
      });
    });
  }

  for (const ev of fileEvents) {
    const payload = (ev.payload ?? {}) as Record<string, unknown>;
    const fileId = String(payload.file_id ?? '').trim();
    const rawFilename = String(payload.filename ?? '');
    if (rawFilename.endsWith('/.keep')) continue;

    if (ev.type === 'workspace.file.uploaded') {
      // Avoid duplicating uploads already represented by FileRecord versions.
      if (fileId && uploadedFileIds.has(fileId)) continue;
      const logicalName = normalizeLogicalFilename(rawFilename);
      const actor = resolveActor(ev.source);
      const size = typeof payload.size === 'number' ? payload.size : null;
      entries.push({
        id: `event:${ev.id}`,
        fileId,
        logicalName,
        rawFilename,
        action: 'created',
        versionLabel: null,
        actorKind: actor.kind,
        actorLabel: actor.label,
        actorRaw: ev.source || 'unknown',
        channelName: extractChannelFromTarget(ev.target),
        size,
        sizeDelta: null,
        stage: inferSnapshotStage(logicalName),
        isTextPreviewable: isTextContent(logicalName, String(payload.content_type ?? '')),
        timestamp: ev.timestamp,
      });
      continue;
    }

    let action: FileModificationAction | null = null;
    if (ev.type === 'workspace.file.updated') action = 'updated';
    else if (ev.type === 'workspace.file.deleted') action = 'deleted';
    else if (ev.type === 'workspace.file.restored') action = 'restored';
    if (!action) continue;

    const ver = fileId ? versionByFileId.get(fileId) : undefined;
    const logicalName = ver?.baseName || normalizeLogicalFilename(rawFilename);
    const actor = resolveActor(ev.source);
    const size = typeof payload.size === 'number' ? payload.size : ver?.size ?? null;

    entries.push({
      id: `event:${ev.id}`,
      fileId,
      logicalName,
      rawFilename: rawFilename || ver?.filename || logicalName,
      action,
      versionLabel: ver?.versionLabel ?? null,
      actorKind: actor.kind,
      actorLabel: actor.label,
      actorRaw: ev.source || 'unknown',
      channelName: extractChannelFromTarget(ev.target) ?? ver?.channelName ?? null,
      size,
      sizeDelta: null,
      stage: ver?.stage ?? inferSnapshotStage(logicalName),
      isTextPreviewable: ver?.isTextPreviewable ?? isTextContent(logicalName, String(payload.content_type ?? '')),
      timestamp: ev.timestamp,
    });
  }

  return entries.sort((a, b) => b.timestamp - a.timestamp || a.id.localeCompare(b.id));
}

export function computeLineDiff(beforeText: string, afterText: string): DiffLine[] {
  const a = beforeText.replace(/\r\n/g, '\n').split('\n');
  const b = afterText.replace(/\r\n/g, '\n').split('\n');
  const m = a.length;
  const n = b.length;

  // Guard huge files cleanly
  if (m * n > 250_000) {
    return [
      ...a.map((text, idx) => ({ type: 'removed' as const, text, leftLine: idx + 1, rightLine: null })),
      ...b.map((text, idx) => ({ type: 'added' as const, text, leftLine: null, rightLine: idx + 1 })),
    ];
  }

  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array<number>(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }

  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      out.push({ type: 'same', text: a[i], leftLine: i + 1, rightLine: j + 1 });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      out.push({ type: 'removed', text: a[i], leftLine: i + 1, rightLine: null });
      i++;
    } else {
      out.push({ type: 'added', text: b[j], leftLine: null, rightLine: j + 1 });
      j++;
    }
  }
  while (i < m) {
    out.push({ type: 'removed', text: a[i], leftLine: i + 1, rightLine: null });
    i++;
  }
  while (j < n) {
    out.push({ type: 'added', text: b[j], leftLine: null, rightLine: j + 1 });
    j++;
  }
  return out;
}
