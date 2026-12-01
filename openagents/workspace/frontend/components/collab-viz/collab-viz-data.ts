import type { NotificationItem, ONMEvent, WorkspaceAgent, WorkspaceFile } from '@/lib/types';

export type CollabActionKind =
  | 'handoff'
  | 'preview'
  | 'approve'
  | 'reject'
  | 'immediate'
  | 'digest'
  | 'merge'
  | 'overwrite';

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
  uploadedBy: string;
  channelName: string | null;
  createdAt: string | null;
  isTextPreviewable: boolean;
}

export interface SnapshotGroup {
  key: string;
  baseName: string;
  latestStage: SnapshotStage;
  versions: SnapshotVersion[];
}

export type NotificationTier = 'immediate' | 'handoff' | 'digest';

export interface TaskNotificationEntry {
  id: string;
  nativeNotificationId: string | null;
  tier: NotificationTier;
  action: CollabActionKind;
  title: string;
  message: string;
  sender: string;
  channelName: string | null;
  conflictId: string | null;
  fileRefs: FileLinkRef[];
  isRead: boolean;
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

function shortRoleDisplay(raw: string): string {
  return raw
    .replace(/^task-\d+-/i, '')
    .replace(/-[0-9a-f]{4}$/i, '');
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
      // Also pick explicit @mentions in channel content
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
  const active = files.filter((f) => f.status !== 'deleted' && !f.filename.endsWith('/.keep'));

  for (const file of active) {
    const baseName = file.filename.split('/').pop() || file.filename;
    const existing = grouped.get(baseName) ?? [];
    existing.push(file);
    grouped.set(baseName, existing);
  }

  const groups: SnapshotGroup[] = [];
  for (const [baseName, list] of grouped.entries()) {
    const sorted = [...list].sort((a, b) => {
      const ta = a.createdAt ? new Date(a.createdAt).getTime() : 0;
      const tb = b.createdAt ? new Date(b.createdAt).getTime() : 0;
      return ta - tb;
    });
    const versions: SnapshotVersion[] = sorted.map((f, idx) => ({
      id: `${f.id}`,
      fileId: f.id,
      filename: f.filename,
      baseName,
      versionLabel: `v${idx + 1}`,
      stage: inferSnapshotStage(f.filename),
      contentType: f.contentType || 'application/octet-stream',
      size: f.size,
      uploadedBy: f.ownerLabel || shortRoleDisplay(f.uploadedBy || 'unknown'),
      channelName: f.channelName,
      createdAt: f.createdAt,
      isTextPreviewable: isTextContent(f.filename, f.contentType || ''),
    }));
    const latest = versions[versions.length - 1];
    groups.push({
      key: baseName,
      baseName,
      latestStage: latest.stage,
      versions,
    });
  }

  // Final deliverables first, then previews, then others
  const stageOrder: Record<SnapshotStage, number> = { final: 0, preview: 1, baseline: 2, attachment: 3 };
  return groups.sort((a, b) => stageOrder[a.latestStage] - stageOrder[b.latestStage] || a.baseName.localeCompare(b.baseName));
}

export function buildTaskNotifications(
  nativeNotifications: NotificationItem[],
  events: ONMEvent[],
): TaskNotificationEntry[] {
  const entries: TaskNotificationEntry[] = [];

  for (const n of nativeNotifications) {
    const tier: NotificationTier =
      n.priority === 'high' || n.kind === 'approval' ? 'immediate' : n.priority === 'low' ? 'digest' : 'handoff';
    const action: CollabActionKind =
      n.kind === 'approval'
        ? n.approvalStatus === 'approved'
          ? 'approve'
          : n.approvalStatus === 'rejected'
            ? 'reject'
            : 'immediate'
        : tier === 'immediate'
          ? 'immediate'
          : 'digest';
    entries.push({
      id: `native:${n.id}`,
      nativeNotificationId: n.id,
      tier,
      action,
      title: n.title || '工作区通知',
      message: n.message,
      sender: shortRoleDisplay(n.createdBy || 'system'),
      channelName: n.channelName,
      conflictId: extractConflictTag(`${n.title} ${n.message}`, {}),
      fileRefs: extractFileRefs(n.message || ''),
      isRead: n.isRead,
      timestamp: n.createdAt ? new Date(n.createdAt).getTime() : 0,
    });
  }

  for (const ev of events) {
    if (ev.type !== 'workspace.message.posted') continue;
    const payload = (ev.payload ?? {}) as Record<string, unknown>;
    const metadata = (ev.metadata ?? {}) as Record<string, unknown>;
    const msgType = String(payload.message_type ?? '').toLowerCase();
    if (IGNORED_MSG_TYPES.has(msgType)) continue;
    const content = String(payload.content ?? payload.text ?? '').trim();
    if (!content) continue;

    const action = classifyCollabAction(ev);
    const conflictId = extractConflictTag(content, metadata);
    const fileRefs = extractFileRefs(content);
    const isStimulus = metadata.bridge_event === 'INBOX_WAKEUP';
    const isKickoff = metadata.bridge_event === 'KICKOFF_PROMPT';
    if (isKickoff) continue;

    let tier: NotificationTier;
    if (isStimulus || action === 'immediate' || action === 'reject' || action === 'overwrite' || conflictId) {
      tier = 'immediate';
    } else if (action === 'preview' || action === 'merge' || action === 'approve' || fileRefs.length > 0) {
      tier = 'handoff';
    } else {
      tier = 'digest';
    }

    const fromNorm = normalizeNodeIdentity(ev.source || 'system');
    const targetRaw = String(ev.target || '');
    const channelName = targetRaw.startsWith('channel/') ? targetRaw.slice('channel/'.length) : null;
    const title = isStimulus
      ? `收到新的补充材料${conflictId ? ` (${conflictId})` : ''}`
      : action === 'merge'
        ? '最终交付物已生成'
        : action === 'preview'
          ? '提交非冲突修改预览'
          : action === 'reject'
            ? `冲突异议 / 驳回${conflictId ? ` (${conflictId})` : ''}`
            : action === 'approve'
              ? `确认通过${conflictId ? ` (${conflictId})` : ''}`
              : '角色协作同步';

    entries.push({
      id: `event:${ev.id}`,
      nativeNotificationId: null,
      tier,
      action,
      title,
      message: content.length > 220 ? `${content.slice(0, 219)}…` : content,
      sender: fromNorm.kind === 'agent' ? shortRoleDisplay(fromNorm.label) : fromNorm.label,
      channelName,
      conflictId,
      fileRefs,
      isRead: false,
      timestamp: ev.timestamp,
    });
  }

  return entries.sort((a, b) => b.timestamp - a.timestamp);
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
