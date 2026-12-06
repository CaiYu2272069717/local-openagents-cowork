'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { History, Network, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AppHeaderTitle, AppHeaderActions } from '@/components/layout/app-header';
import { useLayout } from '@/components/layout/layout-context';
import { useWorkspace } from '@/lib/workspace-context';
import { useLiveStream } from '@/lib/live-stream-context';
import { workspaceApi } from '@/lib/api';
import type { ONMEvent, WorkspaceFile } from '@/lib/types';
import { cn } from '@/lib/utils';
import {
  buildFileModificationHistory,
  buildFlowGraph,
  buildSnapshotGroups,
} from './collab-viz-data';
import { MessageFlowPanel } from './message-flow-panel';
import { FileHistoryPanel } from './file-history-panel';

export type CollabVizTab = 'flow' | 'history';

export function CollabVizView() {
  const { workspace, agents } = useWorkspace();
  const { collabTabPending, consumeCollabTab } = useLayout();
  const { stream } = useLiveStream();

  const [activeTab, setActiveTab] = useState<CollabVizTab>('flow');
  const [focusedFileId, setFocusedFileId] = useState<string | null>(null);
  const [events, setEvents] = useState<ONMEvent[]>([]);
  const [fileEvents, setFileEvents] = useState<ONMEvent[]>([]);
  const [globalFiles, setGlobalFiles] = useState<WorkspaceFile[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!collabTabPending) return;
    setActiveTab(collabTabPending);
    consumeCollabTab();
  }, [collabTabPending, consumeCollabTab]);

  const loadGlobalOverview = useCallback(async () => {
    if (!workspace?.workspaceId) return;
    setLoading(true);
    try {
      const data = await workspaceApi.getCollabOverview(500);
      setEvents(data.events);
      setFileEvents(data.fileEvents);
      setGlobalFiles(data.files);
    } catch {
      /* keep prior snapshot if offline */
    } finally {
      setLoading(false);
    }
  }, [workspace?.workspaceId]);

  useEffect(() => {
    void loadGlobalOverview();
  }, [loadGlobalOverview]);

  // Auto-refresh on live SSE events (or periodic 10s poll when SSE is off in SQLite mode)
  useEffect(() => {
    if (stream) {
      return stream.onEvent(() => {
        void loadGlobalOverview();
      });
    }
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadGlobalOverview();
      }
    }, 10_000);
    return () => clearInterval(timer);
  }, [stream, loadGlobalOverview]);

  const flowGraph = useMemo(() => buildFlowGraph(events, agents), [events, agents]);
  const snapshotGroups = useMemo(() => buildSnapshotGroups(globalFiles), [globalFiles]);
  const historyEntries = useMemo(
    () => buildFileModificationHistory(globalFiles, fileEvents),
    [globalFiles, fileEvents],
  );

  const handleOpenFileHistory = useCallback((fileId?: string) => {
    if (fileId) setFocusedFileId(fileId);
    setActiveTab('history');
  }, []);

  const tabs: { id: CollabVizTab; label: string; icon: typeof Network; badge?: number }[] = [
    { id: 'flow', label: '全局信息流', icon: Network, badge: flowGraph.edges.length },
    { id: 'history', label: '文件修改历史', icon: History, badge: historyEntries.length },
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
          onClick={() => void loadGlobalOverview()}
          disabled={loading}
        >
          <RefreshCw className={cn('size-3.5', loading && 'animate-spin')} />
          刷新数据
        </Button>
      </AppHeaderActions>

      {/* Segmented Sub-Navigation */}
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
            全局协作轮次：<strong className="font-mono text-foreground">{flowGraph.edges.length}</strong>
          </span>
          <span>
            追踪文件：<strong className="font-mono text-foreground">{snapshotGroups.length}</strong>
          </span>
          <span>
            修改记录：<strong className="font-mono text-[#3370FF]">{historyEntries.length}</strong>
          </span>
        </div>
      </div>

      {/* Active Visualization Panel */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {activeTab === 'flow' && (
          <MessageFlowPanel graph={flowGraph} onOpenFileHistory={handleOpenFileHistory} />
        )}
        {activeTab === 'history' && (
          <FileHistoryPanel
            groups={snapshotGroups}
            entries={historyEntries}
            focusedFileId={focusedFileId}
            onClearFocus={() => setFocusedFileId(null)}
          />
        )}
      </div>
    </div>
  );
}
