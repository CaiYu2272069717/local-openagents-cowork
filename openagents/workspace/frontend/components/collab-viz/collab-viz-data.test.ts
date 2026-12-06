import { describe, expect, it } from 'vitest';
import type { ONMEvent, WorkspaceAgent, WorkspaceFile } from '@/lib/types';
import {
  buildFileModificationHistory,
  buildFlowGraph,
  buildSnapshotGroups,
  classifyCollabAction,
  computeLineDiff,
  normalizeLogicalFilename,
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

const makeFile = (overrides: Partial<WorkspaceFile> = {}): WorkspaceFile => ({
  id: 'f1',
  filename: 'people/pmo_lead@local.test/20261201_114559_quarterly_governance_board_deck_revised.pptx',
  contentType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  size: 29899,
  uploadedBy: 'openagents:task-01-pmo-lead-9c4c',
  channelName: 'dm:human:pmo_lead@local.test',
  status: 'active',
  createdAt: '2026-12-01T11:45:59Z',
  owner: 'openagents:task-01-pmo-lead-9c4c',
  ownerLabel: null,
  visibility: 'private',
  effectiveVisibility: 'private',
  canManage: false,
  ...overrides,
});

describe('collab-viz-data derivations', () => {
  it('normalizes logical filenames by stripping folder paths and YYYYMMDD_HHMMSS_ prefixes', () => {
    expect(
      normalizeLogicalFilename(
        'people/pmo_lead@local.test/20261201_114559_quarterly_governance_board_deck_revised.pptx',
      ),
    ).toBe('quarterly_governance_board_deck_revised.pptx');
    expect(
      normalizeLogicalFilename('uploaded_files/20261201_140416_2026-W21_ops_report.md'),
    ).toBe('2026-W21_ops_report.md');
    expect(normalizeLogicalFilename('Week 21 状态看板.webproject.zip')).toBe(
      'Week 21 状态看板.webproject.zip',
    );
    expect(normalizeLogicalFilename('output/data_governance_preview.md')).toBe(
      'data_governance_preview.md',
    );
  });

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

  it('builds global flow nodes across multiple humans, agents, and shared workspace', () => {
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
        source: 'human:data_governance_lead@local.test',
        target: 'openagents:task-01-data-lead',
        visibility: 'direct',
        payload: { content: '请核对 M-407' },
        timestamp: 1500,
      }),
      makeEvent({
        id: 'e3',
        source: 'openagents:task-01-pmo-lead',
        target: 'channel/collab-1',
        payload: { content: '@task-01-data-lead 请确认 M-407 [预览](/v1/files/f1)' },
        metadata: { target_agents: ['task-01-data-lead'] },
        timestamp: 2000,
      }),
      makeEvent({
        id: 'e4',
        payload: { content: 'thinking...', message_type: 'thinking' },
        timestamp: 2500,
      }),
    ];

    const graph = buildFlowGraph(events, agents);
    expect(graph.nodes.some((n) => n.kind === 'workspace')).toBe(true);
    expect(graph.nodes.filter((n) => n.kind === 'human')).toHaveLength(2);
    expect(graph.nodes.filter((n) => n.kind === 'agent')).toHaveLength(2);
    expect(graph.edges).toHaveLength(3);
    expect(graph.edges[0].isDirect).toBe(true);
    expect(graph.edges[1].isDirect).toBe(true);
    expect(graph.edges[2].isDirect).toBe(false);
    expect(graph.edges[2].fileRefs).toEqual([{ label: '预览', fileId: 'f1' }]);
  });

  it('groups timestamped uploads into version chains with size deltas and actor kinds', () => {
    const files: WorkspaceFile[] = [
      makeFile({
        id: 'f1',
        filename: 'people/finance@local.test/20261201_113824_finance_risk_preview.md',
        contentType: 'text/markdown',
        size: 7666,
        uploadedBy: 'openagents:task-01-finance-procurement-lead-9c4c',
        createdAt: '2026-12-01T11:38:24Z',
      }),
      makeFile({
        id: 'f2',
        filename: 'people/finance@local.test/20261201_114312_finance_risk_preview.md',
        contentType: 'text/markdown',
        size: 8649,
        uploadedBy: 'human:finance@local.test',
        createdAt: '2026-12-01T11:43:12Z',
      }),
      makeFile({
        id: 'f3',
        filename: 'people/pmo_lead@local.test/20261201_114559_quarterly_governance_board_deck_revised.pptx',
        size: 29899,
        uploadedBy: 'openagents:task-01-pmo-lead-9c4c',
        createdAt: '2026-12-01T11:45:59Z',
      }),
      makeFile({
        id: 'f4',
        filename: 'people/pmo_lead@local.test/20261201_115052_quarterly_governance_board_deck_revised.pptx',
        size: 29926,
        uploadedBy: 'openagents:task-01-pmo-lead-9c4c',
        createdAt: '2026-12-01T11:50:52Z',
      }),
    ];

    const groups = buildSnapshotGroups(files);
    expect(groups).toHaveLength(2);

    const mdGroup = groups.find((g) => g.baseName === 'finance_risk_preview.md')!;
    expect(mdGroup.versions).toHaveLength(2);
    expect(mdGroup.versions[0].versionLabel).toBe('v1');
    expect(mdGroup.versions[0].sizeDelta).toBeNull();
    expect(mdGroup.versions[0].actorKind).toBe('agent');
    expect(mdGroup.versions[1].versionLabel).toBe('v2');
    expect(mdGroup.versions[1].sizeDelta).toBe(983);
    expect(mdGroup.versions[1].actorKind).toBe('human');
    expect(mdGroup.versions[1].uploadedBy).toBe('finance');

    const pptGroup = groups.find((g) => g.baseName === 'quarterly_governance_board_deck_revised.pptx')!;
    expect(pptGroup.versions).toHaveLength(2);
    expect(pptGroup.versions[1].sizeDelta).toBe(27);
    expect(pptGroup.versions[1].stage).toBe('final');
    expect(pptGroup.versions[1].isTextPreviewable).toBe(false);
  });

  it('builds deduplicated global file modification history across uploads, edits, deletes, and restores', () => {
    const files: WorkspaceFile[] = [
      makeFile({
        id: 'f1',
        filename: 'people/alice@local.test/20261201_100000_plan.md',
        contentType: 'text/markdown',
        size: 1000,
        uploadedBy: 'openagents:task-01-pmo-lead-9c4c',
        channelName: 'dm:human:alice@local.test',
        createdAt: '2026-12-01T10:00:00Z',
      }),
      makeFile({
        id: 'f2',
        filename: 'people/alice@local.test/20261201_101000_plan.md',
        contentType: 'text/markdown',
        size: 1500,
        uploadedBy: 'human:alice@local.test',
        channelName: 'collab-9c4c',
        createdAt: '2026-12-01T10:10:00Z',
      }),
    ];

    const fileEvents: ONMEvent[] = [
      // Upload event for f1 must be deduplicated against FileRecord f1
      makeEvent({
        id: 'ev-up-1',
        type: 'workspace.file.uploaded',
        source: 'openagents:task-01-pmo-lead-9c4c',
        target: 'channel/dm:human:alice@local.test',
        payload: {
          file_id: 'f1',
          filename: 'people/alice@local.test/20261201_100000_plan.md',
          size: 1000,
        },
        timestamp: new Date('2026-12-01T10:00:00Z').getTime(),
      }),
      // In-place markdown edit on f1
      makeEvent({
        id: 'ev-edit-1',
        type: 'workspace.file.updated',
        source: 'human:bob@local.test',
        target: 'channel/collab-9c4c',
        payload: {
          file_id: 'f1',
          filename: 'people/alice@local.test/20261201_100000_plan.md',
          size: 1250,
        },
        timestamp: new Date('2026-12-01T10:05:00Z').getTime(),
      }),
      // Soft delete on f1
      makeEvent({
        id: 'ev-del-1',
        type: 'workspace.file.deleted',
        source: 'human:alice@local.test',
        target: 'core',
        payload: {
          file_id: 'f1',
          filename: 'people/alice@local.test/20261201_100000_plan.md',
        },
        timestamp: new Date('2026-12-01T10:15:00Z').getTime(),
      }),
    ];

    const history = buildFileModificationHistory(files, fileEvents);
    // 2 uploads (f1 created, f2 new_version) + 1 in-place update + 1 delete = 4 entries (not 5!)
    expect(history).toHaveLength(4);
    // Newest first
    expect(history.map((h) => h.action)).toEqual(['deleted', 'new_version', 'updated', 'created']);
    expect(history[0].actorKind).toBe('human');
    expect(history[0].actorLabel).toBe('alice');
    expect(history[1].versionLabel).toBe('v2');
    expect(history[1].sizeDelta).toBe(500);
    expect(history[2].actorLabel).toBe('bob');
    expect(history[2].logicalName).toBe('plan.md');
    expect(history[3].actorKind).toBe('agent');
    expect(history[3].versionLabel).toBe('v1');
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
