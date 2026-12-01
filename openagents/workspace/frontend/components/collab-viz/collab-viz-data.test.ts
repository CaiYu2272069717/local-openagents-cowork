import { describe, expect, it } from 'vitest';
import type { NotificationItem, ONMEvent, WorkspaceAgent, WorkspaceFile } from '@/lib/types';
import {
  buildFlowGraph,
  buildSnapshotGroups,
  buildTaskNotifications,
  classifyCollabAction,
  computeLineDiff,
} from './collab-viz-data';

const makeAgent = (name: string, status: WorkspaceAgent['status'] = 'online'): WorkspaceAgent => ({
  agentName: name,
  displayName: null,
  role: 'member',
  agentType: 'codex',
  serverHost: null,
  enabledSkills: null,
  status,
  description: null,
  workingDir: null,
  model: null,
  builtin: false,
  lastHeartbeatAt: null,
  joinedAt: null,
});

const makeEvent = (overrides: Partial<ONMEvent> = {}): ONMEvent => ({
  id: 'ev-1',
  type: 'workspace.message.posted',
  source: 'openagents:task-01-pmo-lead',
  target: 'channel/collab-1',
  payload: { content: '同步 v1.8 当前口径', message_type: 'chat' },
  metadata: {},
  timestamp: 1796107355000,
  visibility: 'channel',
  ...overrides,
});

describe('collab-viz-data derivations', () => {
  it('classifies semantic actions from metadata, approval payloads, and Chinese prose', () => {
    expect(
      classifyCollabAction(makeEvent({ metadata: { bridge_event: 'INBOX_WAKEUP', conflict_id: 'CF-01' } })),
    ).toBe('immediate');
    expect(
      classifyCollabAction(makeEvent({ payload: { content: '明确驳回 EV-01 提案，不采纳', message_type: 'chat' } })),
    ).toBe('reject');
    expect(
      classifyCollabAction(makeEvent({ payload: { content: '已上传[修改预览](/v1/files/f1)', message_type: 'chat' } })),
    ).toBe('preview');
    expect(
      classifyCollabAction(makeEvent({ payload: { content: '已完成并发布定稿 PPTX [下载](/v1/files/f2)', message_type: 'chat' } })),
    ).toBe('merge');
    expect(
      classifyCollabAction(makeEvent({ payload: { content: '确认口径一致，同意合入', message_type: 'chat' } })),
    ).toBe('approve');
  });

  it('builds flow nodes (humans, agents, shared workspace) and chronological edges', () => {
    const agents = [
      makeAgent('task-01-pmo-lead', 'online'),
      makeAgent('task-01-data-lead', 'offline'),
    ];
    const events: ONMEvent[] = [
      makeEvent({
        id: 'e1',
        source: 'human:pmo_lead@local.test',
        target: 'openagents:task-01-pmo-lead',
        visibility: 'direct',
        payload: { content: '请处理 ROLE_BRIEF.md' },
        timestamp: 1000,
      }),
      makeEvent({
        id: 'e2',
        source: 'openagents:task-01-pmo-lead',
        target: 'channel/collab-1',
        payload: { content: '@task-01-data-lead 请确认 M-407 [预览](/v1/files/f1)' },
        metadata: { target_agents: ['task-01-data-lead'] },
        timestamp: 2000,
      }),
      // status/thinking noise must be filtered out
      makeEvent({
        id: 'e3',
        payload: { content: 'thinking...', message_type: 'thinking' },
        timestamp: 2500,
      }),
    ];

    const graph = buildFlowGraph(events, agents);
    expect(graph.nodes.some((n) => n.kind === 'workspace')).toBe(true);
    expect(graph.nodes.some((n) => n.kind === 'human' && n.label.includes('pmo_lead'))).toBe(true);
    expect(graph.nodes.filter((n) => n.kind === 'agent')).toHaveLength(2);
    expect(graph.edges).toHaveLength(2);
    expect(graph.edges[0].round).toBe(1);
    expect(graph.edges[1].round).toBe(2);
    expect(graph.edges[1].fileRefs).toEqual([{ label: '预览', fileId: 'f1' }]);
  });

  it('groups workspace files into versioned snapshot timelines with stage tags', () => {
    const files: WorkspaceFile[] = [
      {
        id: 'f1',
        filename: 'output/data_governance_preview.md',
        contentType: 'text/markdown',
        size: 1200,
        uploadedBy: 'task-01-data-lead',
        channelName: 'collab-1',
        status: 'active',
        createdAt: '2026-12-01T06:45:00Z',
        owner: 'openagents:task-01-data-lead',
        ownerLabel: 'Data Lead',
        visibility: 'public',
        effectiveVisibility: 'public',
        canManage: true,
      },
      {
        id: 'f2',
        filename: 'output/data_governance_preview.md',
        contentType: 'text/markdown',
        size: 1650,
        uploadedBy: 'task-01-data-lead',
        channelName: 'collab-1',
        status: 'active',
        createdAt: '2026-12-01T06:49:00Z',
        owner: 'openagents:task-01-data-lead',
        ownerLabel: 'Data Lead',
        visibility: 'public',
        effectiveVisibility: 'public',
        canManage: true,
      },
      {
        id: 'f3',
        filename: 'output/quarterly_governance_board_deck_revised.pptx',
        contentType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        size: 29305,
        uploadedBy: 'task-01-pmo-lead',
        channelName: 'collab-1',
        status: 'active',
        createdAt: '2026-12-01T06:52:00Z',
        owner: 'openagents:task-01-pmo-lead',
        ownerLabel: 'PMO Lead',
        visibility: 'public',
        effectiveVisibility: 'public',
        canManage: true,
      },
    ];

    const groups = buildSnapshotGroups(files);
    expect(groups).toHaveLength(2);
    const previewGroup = groups.find((g) => g.baseName === 'data_governance_preview.md')!;
    expect(previewGroup.versions).toHaveLength(2);
    expect(previewGroup.versions[0].versionLabel).toBe('v1');
    expect(previewGroup.versions[1].versionLabel).toBe('v2');
    expect(previewGroup.versions[0].stage).toBe('preview');
    expect(previewGroup.versions[0].isTextPreviewable).toBe(true);

    const pptGroup = groups.find((g) => g.baseName === 'quarterly_governance_board_deck_revised.pptx')!;
    expect(pptGroup.versions[0].stage).toBe('final');
    expect(pptGroup.versions[0].isTextPreviewable).toBe(false);
  });

  it('merges native notifications and derived event alerts into tri-tier task notifications', () => {
    const nativeNotifs: NotificationItem[] = [
      {
        id: 'n1',
        title: '审批待确认',
        message: 'CF-01 采购口径待确认',
        priority: 'high',
        isRead: false,
        createdBy: 'task-01-pmo-lead',
        channelName: 'collab-1',
        threadId: null,
        linkUrl: null,
        status: 'active',
        kind: 'approval',
        actionRef: 'ap-1',
        approvalStatus: 'pending',
        recipientEmail: null,
        createdAt: '2026-12-01T06:44:00Z',
        readAt: null,
      },
    ];
    const events: ONMEvent[] = [
      makeEvent({
        id: 'e-wake',
        metadata: { bridge_event: 'INBOX_WAKEUP', conflict_id: 'CF-02' },
        payload: { content: '收到新的补充材料' },
        timestamp: 1796107500000,
      }),
      makeEvent({
        id: 'e-handoff',
        payload: { content: '已上传[工作流 B 预览](/v1/files/f1)' },
        timestamp: 1796107600000,
      }),
    ];

    const list = buildTaskNotifications(nativeNotifs, events);
    expect(list.filter((i) => i.tier === 'immediate').length).toBeGreaterThanOrEqual(2);
    expect(list.some((i) => i.tier === 'handoff')).toBe(true);
  });

  it('computes line-by-line diff accurately', () => {
    const diff = computeLineDiff('line1\nold line\nline3', 'line1\nnew line\nline3\nline4');
    expect(diff).toEqual([
      { type: 'same', text: 'line1', leftLine: 1, rightLine: 1 },
      { type: 'removed', text: 'old line', leftLine: 2, rightLine: null },
      { type: 'added', text: 'new line', leftLine: null, rightLine: 2 },
      { type: 'same', text: 'line3', leftLine: 3, rightLine: 3 },
      { type: 'added', text: 'line4', leftLine: null, rightLine: 4 },
    ]);
  });
});
