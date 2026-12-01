'use client';

import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  CheckCheck,
  CheckCircle2,
  FileDiff,
  FileText,
  Layers,
  MessageSquareShare,
  ShieldAlert,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
import { cn } from '@/lib/utils';
import type { NotificationTier, TaskNotificationEntry } from './collab-viz-data';

type FilterMode = 'all' | NotificationTier | 'unread';

interface TaskNotificationsPanelProps {
  entries: TaskNotificationEntry[];
  onJumpToChannel: (channelName: string) => void;
  onOpenFiles: () => void;
  onMarkRead: (nativeId: string) => void;
  onMarkAllRead: () => void;
}

const TIER_META: Record<
  NotificationTier,
  {
    label: string;
    desc: string;
    badgeClass: string;
    accentBorder: string;
    iconBg: string;
  }
> = {
  immediate: {
    label: '即时冲突 / 待确认',
    desc: '需要立即介入裁决或响应的冲突、审批与中途补充材料',
    badgeClass: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25',
    accentBorder: 'border-s-amber-500',
    iconBg: 'bg-amber-500/12 text-amber-600 dark:text-amber-400',
  },
  handoff: {
    label: '交接与预览动态',
    desc: '角色间口径同步、非冲突修改预览与最终交付物提交',
    badgeClass: 'bg-[#3370FF]/10 text-[#3370FF] dark:text-blue-300 border-[#3370FF]/25',
    accentBorder: 'border-s-[#3370FF]',
    iconBg: 'bg-[#3370FF]/10 text-[#3370FF] dark:text-blue-400',
  },
  digest: {
    label: '汇总与状态更新',
    desc: '非阻塞进度汇总与常规协作状态播报',
    badgeClass: 'bg-muted text-muted-foreground border-border',
    accentBorder: 'border-s-muted-foreground/40',
    iconBg: 'bg-muted text-muted-foreground',
  },
};

function formatTime(ts: number): string {
  if (!ts) return '—';
  return new Date(ts).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function ActionIcon({ entry }: { entry: TaskNotificationEntry }) {
  if (entry.action === 'reject' || entry.action === 'overwrite') return <ShieldAlert className="size-4" />;
  if (entry.tier === 'immediate') return <AlertTriangle className="size-4" />;
  if (entry.action === 'preview' || entry.action === 'merge') return <FileDiff className="size-4" />;
  if (entry.action === 'approve') return <CheckCircle2 className="size-4" />;
  if (entry.tier === 'handoff') return <MessageSquareShare className="size-4" />;
  return <Layers className="size-4" />;
}

export function TaskNotificationsPanel({
  entries,
  onJumpToChannel,
  onOpenFiles,
  onMarkRead,
  onMarkAllRead,
}: TaskNotificationsPanelProps) {
  const [filter, setFilter] = useState<FilterMode>('all');

  const counts = useMemo(() => {
    let immediate = 0;
    let handoff = 0;
    let digest = 0;
    let unread = 0;
    for (const e of entries) {
      if (e.tier === 'immediate') immediate += 1;
      else if (e.tier === 'handoff') handoff += 1;
      else digest += 1;
      if (!e.isRead) unread += 1;
    }
    return { all: entries.length, immediate, handoff, digest, unread };
  }, [entries]);

  const filtered = useMemo(() => {
    if (filter === 'all') return entries;
    if (filter === 'unread') return entries.filter((e) => !e.isRead);
    return entries.filter((e) => e.tier === filter);
  }, [entries, filter]);

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-5">
      {/* Top Feishu-style KPI summary cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {(['immediate', 'handoff', 'digest'] as const).map((tier) => {
          const meta = TIER_META[tier];
          const count = counts[tier];
          const active = filter === tier;
          return (
            <button
              key={tier}
              type="button"
              onClick={() => setFilter(active ? 'all' : tier)}
              className={cn(
                'group flex items-start justify-between rounded-xl border bg-card p-4 text-left transition-all',
                active
                  ? 'border-[#3370FF] ring-1 ring-[#3370FF]/30 shadow-xs'
                  : 'border-border hover:border-foreground/20 hover:bg-muted/30',
              )}
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium text-muted-foreground">{meta.label}</span>
                </div>
                <div className="text-2xl font-semibold tracking-tight tabular-nums text-foreground">
                  {count}
                </div>
                <p className="line-clamp-1 text-[11px] text-muted-foreground">{meta.desc}</p>
              </div>
              <span className={cn('flex size-9 shrink-0 items-center justify-center rounded-lg', meta.iconBg)}>
                {tier === 'immediate' ? (
                  <AlertTriangle className="size-4" />
                ) : tier === 'handoff' ? (
                  <MessageSquareShare className="size-4" />
                ) : (
                  <Layers className="size-4" />
                )}
              </span>
            </button>
          );
        })}
      </div>

      {/* Filter pills & bulk actions */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { id: 'all', label: `全部 (${counts.all})` },
              { id: 'immediate', label: `即时冲突 (${counts.immediate})` },
              { id: 'handoff', label: `交接预览 (${counts.handoff})` },
              { id: 'digest', label: `汇总更新 (${counts.digest})` },
              { id: 'unread', label: `未读 (${counts.unread})` },
            ] as const
          ).map((pill) => (
            <button
              key={pill.id}
              type="button"
              onClick={() => setFilter(pill.id)}
              className={cn(
                'rounded-full px-3 py-1 text-xs font-medium transition-colors',
                filter === pill.id
                  ? 'bg-[#3370FF] text-white'
                  : 'bg-muted/70 text-muted-foreground hover:bg-muted hover:text-foreground',
              )}
            >
              {pill.label}
            </button>
          ))}
        </div>

        <Button variant="outline" size="sm" className="h-7 gap-1.5 text-xs" onClick={onMarkAllRead}>
          <CheckCheck className="size-3.5" />
          全部标为已读
        </Button>
      </div>

      {/* Notification Stream */}
      <ScrollArea className="min-h-0 flex-1 rounded-xl border border-border bg-card">
        {filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2 py-20 text-center">
            <div className="flex size-11 items-center justify-center rounded-full bg-muted">
              <Bell className="size-5 text-muted-foreground" />
            </div>
            <p className="text-sm font-medium text-foreground">暂无该分类的任务通知</p>
            <p className="max-w-sm text-xs text-muted-foreground">
              当智能体提交修改预览、触发冲突提醒或收到中途补充材料时，这里会按优先级实时分组呈现。
            </p>
          </div>
        ) : (
          <div className="divide-y divide-border/70">
            {filtered.map((entry) => {
              const meta = TIER_META[entry.tier];
              return (
                <div
                  key={entry.id}
                  className={cn(
                    'flex items-start gap-3.5 border-s-[3px] px-4 py-3.5 transition-colors hover:bg-muted/35',
                    meta.accentBorder,
                  )}
                >
                  <div className={cn('mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg', meta.iconBg)}>
                    <ActionIcon entry={entry} />
                  </div>

                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-foreground">{entry.title}</span>
                      <Badge variant="outline" className={cn('h-5 px-1.5 text-[10px] font-medium', meta.badgeClass)}>
                        {meta.label}
                      </Badge>
                      {entry.conflictId && (
                        <Badge
                          variant="outline"
                          className="h-5 border-rose-500/30 bg-rose-500/10 px-1.5 font-mono text-[10px] text-rose-700 dark:text-rose-300"
                        >
                          {entry.conflictId}
                        </Badge>
                      )}
                      <span className="ms-auto font-mono text-[11px] tabular-nums text-muted-foreground">
                        {formatTime(entry.timestamp)}
                      </span>
                    </div>

                    <p className="whitespace-pre-wrap text-xs leading-relaxed text-muted-foreground">
                      {entry.message}
                    </p>

                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground/80">
                        {entry.sender}
                      </span>
                      {entry.channelName && (
                        <span className="font-mono text-[11px] text-muted-foreground">
                          #{entry.channelName}
                        </span>
                      )}
                      {entry.fileRefs.map((f) => (
                        <button
                          key={f.fileId}
                          type="button"
                          onClick={onOpenFiles}
                          className="inline-flex items-center gap-1 rounded border border-border bg-background px-2 py-0.5 text-[11px] text-[#3370FF] transition hover:bg-[#3370FF]/5"
                        >
                          <FileText className="size-3" />
                          {f.label}
                        </button>
                      ))}

                      <div className="ms-auto flex items-center gap-1.5">
                        {entry.nativeNotificationId && !entry.isRead && (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-6 px-2 text-[11px] text-muted-foreground"
                            onClick={() => onMarkRead(entry.nativeNotificationId!)}
                          >
                            标为已读
                          </Button>
                        )}
                        {entry.channelName && (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-6 gap-1 px-2 text-[11px] text-[#3370FF] hover:bg-[#3370FF]/10 hover:text-[#3370FF]"
                            onClick={() => onJumpToChannel(entry.channelName!)}
                          >
                            定位会话
                            <ArrowUpRight className="size-3" />
                          </Button>
                        )}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </ScrollArea>
    </div>
  );
}
