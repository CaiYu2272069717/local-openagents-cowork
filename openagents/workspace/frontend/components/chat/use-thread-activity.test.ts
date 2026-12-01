import { describe, expect, it } from 'vitest';
import type { WorkspaceAgent, WorkspaceMessage } from '@/lib/types';
import { isMessageActivelyWorking } from './use-thread-activity';

const makeMsg = (overrides: Partial<WorkspaceMessage> = {}): WorkspaceMessage => ({
  messageId: 'm1',
  sessionId: 's1',
  senderName: 'task-01-pmo-lead-99ad',
  senderType: 'agent',
  content: 'thinking...',
  mentions: [],
  targetAgents: null,
  messageType: 'status',
  metadata: {},
  createdAt: new Date().toISOString(),
  ...overrides,
});

const makeAgent = (status: WorkspaceAgent['status']): WorkspaceAgent => ({
  agentName: 'task-01-pmo-lead-99ad',
  displayName: null,
  agentType: 'codex',
  model: null,
  serverHost: null,
  workingDir: null,
  enabledSkills: null,
  description: null,
  lastHeartbeatAt: null,
  joinedAt: null,
  status,
  role: 'member',
});

describe('isMessageActivelyWorking', () => {
  it('returns true when an online agent has a non-terminal status/thinking message', () => {
    expect(isMessageActivelyWorking(makeMsg(), [makeAgent('online')])).toBe(true);
    expect(
      isMessageActivelyWorking(makeMsg({ messageType: 'thinking', content: 'analyzing...' }), [makeAgent('online')]),
    ).toBe(true);
  });

  it('returns false when the agent is offline even if the last event was thinking...', () => {
    expect(isMessageActivelyWorking(makeMsg(), [makeAgent('offline')])).toBe(false);
    expect(
      isMessageActivelyWorking(makeMsg({ messageType: 'thinking', content: 'still thinking' }), [makeAgent('offline')]),
    ).toBe(false);
  });

  it('returns false for terminal status messages or regular chat messages', () => {
    expect(isMessageActivelyWorking(makeMsg({ content: 'Stopped' }), [makeAgent('online')])).toBe(false);
    expect(isMessageActivelyWorking(makeMsg({ messageType: 'chat', content: 'Done' }), [makeAgent('online')])).toBe(false);
  });
});
