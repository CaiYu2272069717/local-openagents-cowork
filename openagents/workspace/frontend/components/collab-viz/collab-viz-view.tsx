'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Bell, History, Network, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AppHeaderTitle, AppHeaderActions } from '@/components/layout/app-header';
import { useLayout } from '@/components/layout/layout-context';
import { useWorkspace } from '@/lib/workspace-context';
import { useLiveStream } from '@/lib/live-stream-context';
import { workspaceApi } from '@/lib/api';
import type { ONMEvent } from '@/lib/types';
import { cn } from '@/lib/utils';
import {
  buildFlowGraph,
  buildSnapshotGroups,
  buildTaskNotifications,
} from './collab-viz-data';
import { MessageFlowPanel } from './message-flow-panel';
import { SnapshotViewPanel } from './snapshot-view-panel';
import { TaskNotificationsPanel } from './task-notifications-panel';

export type CollabVizTab = 'flow' | 'snapshots' | 'notifications';

export function CollabVizView() {
  const {
    workspace,
    agents,
    files,
    notifications,
    setCurrentSessionId,
    refreshFiles,
    refreshNotifications,
    markNotificationRead,
    markAllNotificationsRead,
  } = useWorkspace();
  const { openView } = useLayout();
  const { stream } = useLiveStream();

  const [activeTab, setActiveTab] = useState<CollabVizTab>('flow');
  const [events, setEvents] = useState<ONMEvent[]>([]);
  const [loading, setLoading] = useState(false);

  const loadWorkspaceEvents = useCallback(async () => {
    if (!workspace?.workspaceId) return;
    setLoading(true);
    try {
      const collected: ONMEvent[] = [];
      let after: string | undefined;
      for (let page = 0; page < 4; page++) {
        const res = await workspaceApi.pollEvents({
          type: 'workspace.message',
          sort: 'asc',
          limit: 200,
          after,
          excludeMessageTypes: ['thinking', 'status', 'todos'],
        });
        if (!res.events.length) break;
        collected.push(...res.events);
        if (!res.has_more || res.events.length < 200) break;
        after = res.events[res.events.length - 1].id;
      }
      setEvents(collected);
    } catch {
      /* keep prior snapshot if offline */
    } finally {
      setLoading(false);
    }
  }, [workspace?.workspaceId]);

  useEffect(() => {
    void loadWorkspaceEvents();
    void refreshFiles();
    void refreshNotifications();
  }, [loadWorkspaceEvents, refreshFiles, refreshNotifications]);

  // Auto-refresh on live SSE events (or periodic 10s poll when SSE is off in SQLite mode)
  useEffect(() => {
    if (stream) {
      return stream.onEvent(() => {
        void loadWorkspaceEvents();
      });
    }
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadWorkspaceEvents();
      }
    }, 10_000);
    return () => clearInterval(timer);
  }, [stream, loadWorkspaceEvents]);

  const flowGraph = useMemo(() => buildFlowGraph(events, agents), [events, agents]);
  const snapshotGroups = useMemo(() => buildSnapshotGroups(files), [files]);
  const taskNotifications = useMemo(
    () => buildTaskNotifications(notifications, events),
    [notifications, events],
  );

  const immediateCount = useMemo(
    () => taskNotifications.filter((n) => n.tier === 'immediate').length,
    [taskNotifications],
  );

  const handleRefreshAll = () => {
    void loadWorkspaceEvents();
    void refreshFiles();
    void refreshNotifications();
  };

  const handleJumpToChannel = (channelName: string) => {
    setCurrentSessionId(channelName);
    openView('threads');
  };

  const tabs: { id: CollabVizTab; label: string; icon: typeof Network; badge?: number }[] = [
    { id: 'flow', label: 'Agent 信息流', icon: Network, badge: flowGraph.edges.length },
    { id: 'snapshots', label: '快照视图', icon: History, badge: snapshotGroups.length },
    { id: 'notifications', label: '任务通知', icon: Bell, badge: immediateCount || taskNotifications.length },
  ];

  return (
    <div className="flex h-full min-h-0 flex-col bg-background">
      <AppHeaderTitle>
        <div className="flex items-center gap-2.5">
          <span className="font-semibold text-foreground">协作过程可视化</span>
          <span className="hidden rounded-full bg-[#3370FF]/10 px-2 py-0.5 text-[11px] font-medium text-[#3370FF] sm:inline-block">
            {agents.filter((a) => a.status === 'online').length}/{agents.length} Agent 在线
          </span>
        </div>
      </AppHeaderTitle>

      <AppHeaderActions>
        <Button
          variant="ghost"
          size="sm"
          className="h-7 gap-1.5 text-xs text-muted-foreground"
          onClick={handleRefreshAll}
          disabled={loading}
        >
          <RefreshCw className={cn('size-3.5', loading && 'animate-spin')} />
          刷新数据
        </Button>
      </AppHeaderActions>

      {/* Feishu-style Segmented Sub-Navigation */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-card/70 px-5 py-2.5">
        <div className="inline-flex items-center gap-1 rounded-lg bg-muted/70 p-1">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-all',
                  active
                    ? 'bg-background text-[#3370FF] shadow-xs'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                <Icon className="size-3.5" />
                <span>{tab.label}</span>
                {typeof tab.badge === 'number' && tab.badge > 0 && (
                  <span
                    className={cn(
                      'rounded-full px-1.5 py-0.2 font-mono text-[10px] tabular-nums',
                      active ? 'bg-[#3370FF]/12 text-[#3370FF]' : 'bg-background/80 text-muted-foreground',
                    )}
                  >
                    {tab.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="hidden items-center gap-4 text-xs text-muted-foreground md:flex">
          <span>
            协作轮次：<strong className="font-mono text-foreground">{flowGraph.edges.length}</strong>
          </span>
          <span>
            文档快照：<strong className="font-mono text-foreground">{snapshotGroups.length}</strong>
          </span>
          <span>
            即时冲突提醒：<strong className="font-mono text-amber-600 dark:text-amber-400">{immediateCount}</strong>
          </span>
        </div>
      </div>

      {/* Active Visualization Panel */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {activeTab === 'flow' && (
          <MessageFlowPanel graph={flowGraph} onOpenFiles={() => setActiveTab('snapshots')} />
        )}
        {activeTab === 'snapshots' && <SnapshotViewPanel groups={snapshotGroups} />}
        {activeTab === 'notifications' && (
          <TaskNotificationsPanel
            entries={taskNotifications}
            onJumpToChannel={handleJumpToChannel}
            onOpenFiles={() => setActiveTab('snapshots')}
            onMarkRead={(id) => void markNotificationRead(id)}
            onMarkAllRead={() => void markAllNotificationsRead()}
          />
        )}
      </div>
    </div>
  );
}
