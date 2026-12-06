'use client';

import { useEffect, useMemo, useState } from 'react';
import {
  Bot,
  Clock,
  Download,
  FileCode2,
  FileDiff,
  FilePlus2,
  FileSpreadsheet,
  FileText,
  GitCompareArrows,
  History,
  ListFilter,
  PencilLine,
  Presentation,
  RotateCcw,
  Search,
  Trash2,
  User,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
import { cn } from '@/lib/utils';
import { workspaceApi } from '@/lib/api';
import {
  computeLineDiff,
  type ActorKind,
  type FileModificationAction,
  type FileModificationEntry,
  type SnapshotGroup,
  type SnapshotStage,
  type SnapshotVersion,
} from './collab-viz-data';

type SubMode = 'timeline' | 'versions';
type ActorFilter = 'all' | 'human' | 'agent';

interface FileHistoryPanelProps {
  groups: SnapshotGroup[];
  entries: FileModificationEntry[];
  focusedFileId?: string | null;
  onClearFocus?: () => void;
}

const STAGE_META: Record<SnapshotStage, { label: string; className: string }> = {
  final: {
    label: '定稿交付',
    className: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/25',
  },
  preview: {
    label: '修改预览',
    className: 'bg-[#3370FF]/10 text-[#3370FF] dark:text-blue-300 border-[#3370FF]/25',
  },
  baseline: {
    label: '共享底稿',
    className: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25',
  },
  attachment: {
    label: '协作文件',
    className: 'bg-muted text-muted-foreground border-border',
  },
};

const ACTION_META: Record<
  FileModificationAction,
  { label: string; badgeClass: string; icon: typeof FilePlus2 }
> = {
  created: {
    label: '新建文件',
    badgeClass: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/25',
    icon: FilePlus2,
  },
  new_version: {
    label: '更新版本',
    badgeClass: 'bg-[#3370FF]/10 text-[#3370FF] dark:text-blue-300 border-[#3370FF]/25',
    icon: FileDiff,
  },
  updated: {
    label: '在线编辑',
    badgeClass: 'bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25',
    icon: PencilLine,
  },
  deleted: {
    label: '移入回收站',
    badgeClass: 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/25',
    icon: Trash2,
  },
  restored: {
    label: '恢复文件',
    badgeClass: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25',
    icon: RotateCcw,
  },
};

function formatBytes(bytes: number | null): string {
  if (bytes === null || Number.isNaN(bytes)) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatSizeDelta(delta: number | null): string | null {
  if (delta === null || delta === 0) return null;
  const sign = delta > 0 ? '+' : '-';
  return `${sign}${formatBytes(Math.abs(delta))}`;
}

function formatTimestamp(input: string | number | null): string {
  if (!input) return '—';
  const d = typeof input === 'number' ? new Date(input) : new Date(input);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function formatChannelBadge(channelName: string | null): string | null {
  if (!channelName) return null;
  if (channelName.startsWith('dm:')) {
    const body = channelName.slice(3);
    const humanPart = body
      .split(',')
      .map((s) => s.trim())
      .find((s) => s.startsWith('human:'));
    if (humanPart) {
      const email = humanPart.slice('human:'.length);
      return `私聊 · ${email.includes('@') ? email.split('@')[0] : email}`;
    }
    return '私聊';
  }
  return `#${channelName}`;
}

function FileIcon({ filename }: { filename: string }) {
  const low = filename.toLowerCase();
  if (low.endsWith('.pptx')) return <Presentation className="size-4 text-orange-500" />;
  if (low.endsWith('.xlsx') || low.endsWith('.csv')) return <FileSpreadsheet className="size-4 text-emerald-600" />;
  if (low.endsWith('.json') || low.endsWith('.html')) return <FileCode2 className="size-4 text-indigo-500" />;
  return <FileText className="size-4 text-[#3370FF]" />;
}

function ActorBadge({ kind, label }: { kind: ActorKind; label: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium',
        kind === 'human'
          ? 'bg-sky-500/12 text-sky-700 dark:text-sky-300'
          : kind === 'agent'
            ? 'bg-[#3370FF]/10 text-[#3370FF] dark:text-blue-300'
            : 'bg-muted text-muted-foreground',
      )}
    >
      {kind === 'human' ? <User className="size-3 shrink-0" /> : <Bot className="size-3 shrink-0" />}
      <span className="truncate max-w-[160px]">{label}</span>
    </span>
  );
}

export function FileHistoryPanel({
  groups,
  entries,
  focusedFileId,
  onClearFocus,
}: FileHistoryPanelProps) {
  const [subMode, setSubMode] = useState<SubMode>('timeline');
  const [actorFilter, setActorFilter] = useState<ActorFilter>('all');
  const [searchQuery, setSearchQuery] = useState('');

  const [selectedGroupKey, setSelectedGroupKey] = useState<string | null>(groups[0]?.key ?? null);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [compareVersionId, setCompareVersionId] = useState<string | null>(null);
  const [diffMode, setDiffMode] = useState(false);

  const [contentCache, setContentCache] = useState<Record<string, string>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const groupByFileId = useMemo(() => {
    const map = new Map<string, SnapshotGroup>();
    for (const g of groups) {
      for (const v of g.versions) {
        map.set(v.fileId, g);
      }
    }
    return map;
  }, [groups]);

  // Jump directly to a specific file when triggered from Global Message Flow
  useEffect(() => {
    if (!focusedFileId) return;
    const targetGroup = groupByFileId.get(focusedFileId);
    if (targetGroup) {
      setSelectedGroupKey(targetGroup.key);
      setSelectedVersionId(focusedFileId);
      setCompareVersionId(null);
      setDiffMode(false);
      setSubMode('versions');
    }
    onClearFocus?.();
  }, [focusedFileId, groupByFileId, onClearFocus]);

  const activeGroup = useMemo(
    () => groups.find((g) => g.key === selectedGroupKey) ?? groups[0] ?? null,
    [groups, selectedGroupKey],
  );

  const activeVersion: SnapshotVersion | null = useMemo(() => {
    if (!activeGroup) return null;
    return (
      activeGroup.versions.find((v) => v.id === selectedVersionId) ??
      activeGroup.versions[activeGroup.versions.length - 1] ??
      null
    );
  }, [activeGroup, selectedVersionId]);

  const compareVersion: SnapshotVersion | null = useMemo(() => {
    if (!activeGroup || activeGroup.versions.length < 2) return null;
    if (compareVersionId) {
      const found = activeGroup.versions.find((v) => v.id === compareVersionId);
      if (found) return found;
    }
    const idx = activeGroup.versions.findIndex((v) => v.id === activeVersion?.id);
    if (idx > 0) return activeGroup.versions[idx - 1];
    return activeGroup.versions[0];
  }, [activeGroup, activeVersion, compareVersionId]);

  // Fetch text preview/diff via workspace-wide read-only collab endpoint
  useEffect(() => {
    if (subMode !== 'versions') return;
    const toFetch = [activeVersion, diffMode ? compareVersion : null].filter(
      (v): v is SnapshotVersion => Boolean(v && v.isTextPreviewable && contentCache[v.fileId] === undefined),
    );
    if (toFetch.length === 0) return;

    let cancelled = false;
    setLoadError(null);

    (async () => {
      for (const ver of toFetch) {
        if (cancelled) return;
        setLoadingId(ver.fileId);
        try {
          const resp = await workspaceApi.fetchCollabFile(ver.fileId);
          const text = await resp.text();
          if (!cancelled) {
            setContentCache((prev) => ({ ...prev, [ver.fileId]: text }));
          }
        } catch (err) {
          if (!cancelled) {
            setLoadError(err instanceof Error ? err.message : '无法加载文件内容');
          }
        } finally {
          if (!cancelled) setLoadingId(null);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [subMode, activeVersion, compareVersion, diffMode, contentCache]);

  const diffLines = useMemo(() => {
    if (!diffMode || !activeVersion || !compareVersion) return null;
    const before = contentCache[compareVersion.fileId];
    const after = contentCache[activeVersion.fileId];
    if (before === undefined || after === undefined) return null;
    return computeLineDiff(before, after);
  }, [diffMode, activeVersion, compareVersion, contentCache]);

  const actorCounts = useMemo(() => {
    let human = 0;
    let agent = 0;
    for (const e of entries) {
      if (e.actorKind === 'human') human += 1;
      else if (e.actorKind === 'agent') agent += 1;
    }
    return { all: entries.length, human, agent };
  }, [entries]);

  const filteredEntries = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return entries.filter((e) => {
      if (actorFilter !== 'all' && e.actorKind !== actorFilter) return false;
      if (!q) return true;
      return (
        e.logicalName.toLowerCase().includes(q) ||
        e.actorLabel.toLowerCase().includes(q) ||
        (e.channelName || '').toLowerCase().includes(q)
      );
    });
  }, [entries, actorFilter, searchQuery]);

  const openEntryVersion = (entry: FileModificationEntry, enableDiff = false) => {
    const group = (entry.fileId && groupByFileId.get(entry.fileId)) || groups.find((g) => g.baseName === entry.logicalName);
    if (!group) return;
    setSelectedGroupKey(group.key);
    setSelectedVersionId(entry.fileId || group.versions[group.versions.length - 1]?.id || null);
    setCompareVersionId(null);
    setDiffMode(enableDiff && group.versions.length >= 2 && entry.isTextPreviewable);
    setSubMode('versions');
  };

  if (groups.length === 0 && entries.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-8 text-center">
        <div className="flex size-12 items-center justify-center rounded-full bg-muted">
          <History className="size-5 text-muted-foreground" />
        </div>
        <p className="text-sm font-medium text-foreground">当前工作区还没有文件修改记录</p>
        <p className="max-w-sm text-xs text-muted-foreground">
          当任意成员或智能体上传、更新、在线编辑或删除文件后，这里会面向全员实时展示修改时间线与版本差异。
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-5">
      {/* Top toolbar: mode switch + summary */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="inline-flex items-center gap-1 rounded-lg border border-border bg-card p-1">
          <button
            type="button"
            onClick={() => setSubMode('timeline')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition-colors',
              subMode === 'timeline'
                ? 'bg-[#3370FF] text-white shadow-xs'
                : 'text-muted-foreground hover:text-foreground',
            )}
          >
            <Clock className="size-3.5" />
            全局修改时间线
            <span className="font-mono text-[10px] opacity-85">{entries.length}</span>
          </button>
          <button
            type="button"
            onClick={() => setSubMode('versions')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-xs font-medium transition-colors',
              subMode === 'versions'
                ? 'bg-[#3370FF] text-white shadow-xs'
                : 'text-muted-foreground hover:text-foreground',
            )}
          >
            <GitCompareArrows className="size-3.5" />
            按文件版本与 Diff
            <span className="font-mono text-[10px] opacity-85">{groups.length}</span>
          </button>
        </div>

        <span className="rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
          全局可见 · 汇总所有用户与 Agent 的文件变更
        </span>
      </div>

      {subMode === 'timeline' ? (
        <div className="flex min-h-0 flex-1 flex-col gap-3">
          {/* Filter bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-card px-3.5 py-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <ListFilter className="me-1 size-3.5 text-muted-foreground" />
              {(
                [
                  { id: 'all', label: `全部记录 (${actorCounts.all})` },
                  { id: 'human', label: `用户修改 (${actorCounts.human})` },
                  { id: 'agent', label: `Agent 修改 (${actorCounts.agent})` },
                ] as const
              ).map((pill) => (
                <button
                  key={pill.id}
                  type="button"
                  onClick={() => setActorFilter(pill.id)}
                  className={cn(
                    'rounded-full px-2.5 py-1 text-xs font-medium transition-colors',
                    actorFilter === pill.id
                      ? 'bg-[#3370FF] text-white'
                      : 'bg-muted/70 text-muted-foreground hover:bg-muted hover:text-foreground',
                  )}
                >
                  {pill.label}
                </button>
              ))}
            </div>

            <div className="relative w-full sm:w-64">
              <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="按文件名、修改人或会话筛选…"
                className="h-7 w-full rounded-md border border-border bg-background ps-8 pe-2.5 text-xs text-foreground placeholder:text-muted-foreground focus:border-[#3370FF] focus:outline-none"
              />
            </div>
          </div>

          {/* Global chronological audit log */}
          <ScrollArea className="min-h-0 flex-1 rounded-xl border border-border bg-card">
            {filteredEntries.length === 0 ? (
              <div className="py-16 text-center text-xs text-muted-foreground">
                没有匹配当前筛选条件的文件修改记录。
              </div>
            ) : (
              <div className="divide-y divide-border/70">
                {filteredEntries.map((entry) => {
                  const actionMeta = ACTION_META[entry.action];
                  const ActionIcon = actionMeta.icon;
                  const stageMeta = STAGE_META[entry.stage];
                  const deltaLabel = formatSizeDelta(entry.sizeDelta);
                  const channelLabel = formatChannelBadge(entry.channelName);
                  const group =
                    (entry.fileId && groupByFileId.get(entry.fileId)) ||
                    groups.find((g) => g.baseName === entry.logicalName);
                  const canDiff = Boolean(group && group.versions.length >= 2 && entry.isTextPreviewable);

                  return (
                    <div
                      key={entry.id}
                      className="flex flex-wrap items-center gap-3 px-4 py-3 transition-colors hover:bg-muted/35"
                    >
                      <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted/70">
                        <FileIcon filename={entry.logicalName} />
                      </div>

                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate text-xs font-semibold text-foreground">
                            {entry.logicalName}
                          </span>
                          {entry.versionLabel && (
                            <span className="rounded bg-foreground/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold">
                              {entry.versionLabel}
                            </span>
                          )}
                          <Badge
                            variant="outline"
                            className={cn('h-5 gap-1 px-1.5 text-[10px] font-medium', actionMeta.badgeClass)}
                          >
                            <ActionIcon className="size-3" />
                            {actionMeta.label}
                          </Badge>
                          <Badge variant="outline" className={cn('h-5 px-1.5 text-[10px]', stageMeta.className)}>
                            {stageMeta.label}
                          </Badge>
                        </div>

                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                          <ActorBadge kind={entry.actorKind} label={entry.actorLabel} />
                          <span className="inline-flex items-center gap-1 font-mono text-[11px] tabular-nums">
                            <Clock className="size-3 shrink-0" />
                            {formatTimestamp(entry.timestamp)}
                          </span>
                          <span>· {formatBytes(entry.size)}</span>
                          {deltaLabel && (
                            <span
                              className={cn(
                                'font-mono text-[10px] font-medium',
                                (entry.sizeDelta ?? 0) > 0
                                  ? 'text-emerald-600 dark:text-emerald-400'
                                  : 'text-rose-600 dark:text-rose-400',
                              )}
                            >
                              ({deltaLabel})
                            </span>
                          )}
                          {channelLabel && (
                            <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px]">
                              {channelLabel}
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="ms-auto flex items-center gap-1.5">
                        {group && (
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 px-2.5 text-[11px]"
                            onClick={() => openEntryVersion(entry, false)}
                          >
                            查看版本
                          </Button>
                        )}
                        {canDiff && (
                          <Button
                            variant="outline"
                            size="sm"
                            className="h-7 gap-1 px-2.5 text-[11px] text-[#3370FF] hover:bg-[#3370FF]/10 hover:text-[#3370FF]"
                            onClick={() => openEntryVersion(entry, true)}
                          >
                            <GitCompareArrows className="size-3" />
                            对比差异
                          </Button>
                        )}
                        {entry.fileId && entry.action !== 'deleted' && (
                          <Button
                            variant="ghost"
                            size="icon"
                            className="size-7 text-muted-foreground hover:text-foreground"
                            title="下载该版本"
                            onClick={() => void workspaceApi.downloadCollabFile(entry.fileId, entry.logicalName)}
                          >
                            <Download className="size-3.5" />
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </ScrollArea>
        </div>
      ) : (
        /* Per-file versions & diff workspace */
        <div className="flex min-h-0 flex-1 flex-col gap-4 lg:flex-row">
          {/* Left rail: Document groups & version timeline */}
          <div className="flex w-full shrink-0 flex-col gap-3 lg:w-80">
            <div className="rounded-xl border border-border bg-card">
              <div className="flex items-center justify-between border-b border-border px-3.5 py-2.5">
                <span className="text-xs font-semibold text-foreground">工作区文件列表</span>
                <span className="font-mono text-[11px] text-muted-foreground">{groups.length} 份</span>
              </div>
              <ScrollArea className="max-h-56 lg:max-h-64">
                <div className="divide-y divide-border/60 p-1.5">
                  {groups.map((g) => {
                    const selected = g.key === activeGroup?.key;
                    const stageMeta = STAGE_META[g.latestStage];
                    const latest = g.versions[g.versions.length - 1];
                    return (
                      <button
                        key={g.key}
                        type="button"
                        onClick={() => {
                          setSelectedGroupKey(g.key);
                          setSelectedVersionId(null);
                          setCompareVersionId(null);
                          setDiffMode(false);
                        }}
                        className={cn(
                          'flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors',
                          selected ? 'bg-[#3370FF]/10 text-foreground' : 'hover:bg-muted/60',
                        )}
                      >
                        <FileIcon filename={g.baseName} />
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-medium">{g.baseName}</div>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline" className={cn('h-4 px-1 text-[10px]', stageMeta.className)}>
                              {stageMeta.label}
                            </Badge>
                            <span className="font-mono text-[10px] text-muted-foreground">
                              {g.versions.length} 版本
                            </span>
                            <span className="truncate text-[10px] text-muted-foreground">
                              · {latest.uploadedBy}
                            </span>
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </ScrollArea>
            </div>

            {/* Version Timeline for selected document */}
            {activeGroup && (
              <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-border bg-card">
                <div className="flex items-center justify-between border-b border-border px-3.5 py-2.5">
                  <span className="text-xs font-semibold text-foreground">版本演进时间轴</span>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {activeGroup.versions.length} 版本
                  </span>
                </div>
                <ScrollArea className="min-h-0 flex-1">
                  <div className="relative space-y-2 p-3">
                    {[...activeGroup.versions].reverse().map((v) => {
                      const isSelected = v.id === activeVersion?.id;
                      const deltaLabel = formatSizeDelta(v.sizeDelta);
                      const channelLabel = formatChannelBadge(v.channelName);
                      return (
                        <button
                          key={v.id}
                          type="button"
                          onClick={() => setSelectedVersionId(v.id)}
                          className={cn(
                            'flex w-full flex-col gap-1.5 rounded-lg border p-2.5 text-left transition-all',
                            isSelected
                              ? 'border-[#3370FF] bg-[#3370FF]/5 shadow-xs'
                              : 'border-border/70 hover:border-foreground/20 hover:bg-muted/40',
                          )}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5">
                              <span className="rounded bg-foreground/10 px-1.5 py-0.5 font-mono text-[11px] font-semibold">
                                {v.versionLabel}
                              </span>
                              <ActorBadge kind={v.actorKind} label={v.uploadedBy} />
                            </div>
                            <span className="font-mono text-[10px] text-muted-foreground">
                              {formatBytes(v.size)}
                            </span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-muted-foreground">
                            {channelLabel && (
                              <span className="rounded bg-muted px-1 py-0.2 font-mono">{channelLabel}</span>
                            )}
                            {deltaLabel && (
                              <span
                                className={cn(
                                  'font-mono font-medium',
                                  (v.sizeDelta ?? 0) > 0
                                    ? 'text-emerald-600 dark:text-emerald-400'
                                    : 'text-rose-600 dark:text-rose-400',
                                )}
                              >
                                {deltaLabel}
                              </span>
                            )}
                            <span className="ms-auto inline-flex items-center gap-1 font-mono tabular-nums">
                              <Clock className="size-3 shrink-0" />
                              {formatTimestamp(v.createdAt)}
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </ScrollArea>
              </div>
            )}
          </div>

          {/* Right detail pane: Live content preview or Diff */}
          <div className="flex min-h-0 min-w-0 flex-1 flex-col rounded-xl border border-border bg-card">
            {activeVersion && (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
                  <div className="flex min-w-0 items-center gap-2.5">
                    <FileIcon filename={activeVersion.baseName} />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-sm font-semibold text-foreground">
                          {activeVersion.baseName}
                        </span>
                        <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] font-medium">
                          {activeVersion.versionLabel}
                        </span>
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
                        <ActorBadge kind={activeVersion.actorKind} label={activeVersion.uploadedBy} />
                        <span>· {formatBytes(activeVersion.size)}</span>
                        <span>· {formatTimestamp(activeVersion.createdAt)}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    {activeVersion.isTextPreviewable && activeGroup && activeGroup.versions.length >= 2 && (
                      <Button
                        variant={diffMode ? 'default' : 'outline'}
                        size="sm"
                        className={cn('h-7 gap-1.5 text-xs', diffMode && 'bg-[#3370FF] hover:bg-[#2860e0]')}
                        onClick={() => setDiffMode((d) => !d)}
                      >
                        <GitCompareArrows className="size-3.5" />
                        {diffMode ? '返回全文预览' : '对比版本差异'}
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-7 gap-1.5 text-xs"
                      onClick={() =>
                        void workspaceApi.downloadCollabFile(activeVersion.fileId, activeVersion.baseName)
                      }
                    >
                      <Download className="size-3.5" />
                      下载文件
                    </Button>
                  </div>
                </div>

                {diffMode && activeGroup && activeGroup.versions.length >= 2 && (
                  <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/40 px-4 py-2 text-xs">
                    <span className="text-muted-foreground">基线版本：</span>
                    <select
                      className="rounded border border-border bg-background px-2 py-0.5 font-mono text-xs"
                      value={compareVersion?.id ?? ''}
                      onChange={(e) => setCompareVersionId(e.target.value)}
                    >
                      {activeGroup.versions.map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.versionLabel} ({v.uploadedBy} · {formatTimestamp(v.createdAt)})
                        </option>
                      ))}
                    </select>
                    <span className="text-muted-foreground">→ 当前版本：</span>
                    <span className="font-mono font-semibold text-foreground">
                      {activeVersion.versionLabel}
                    </span>
                  </div>
                )}

                <ScrollArea className="min-h-0 flex-1">
                  {!activeVersion.isTextPreviewable ? (
                    <div className="flex flex-col items-center justify-center gap-3 p-12 text-center">
                      <div className="flex size-14 items-center justify-center rounded-2xl bg-muted/70">
                        <FileIcon filename={activeVersion.baseName} />
                      </div>
                      <div className="space-y-1">
                        <p className="text-sm font-semibold text-foreground">{activeVersion.baseName}</p>
                        <p className="text-xs text-muted-foreground">
                          Office / 二进制交付物（{formatBytes(activeVersion.size)}）· 版本{' '}
                          {activeVersion.versionLabel}
                        </p>
                      </div>
                      <Button
                        size="sm"
                        className="mt-1 gap-1.5 bg-[#3370FF] text-white hover:bg-[#2860e0]"
                        onClick={() =>
                          void workspaceApi.downloadCollabFile(activeVersion.fileId, activeVersion.baseName)
                        }
                      >
                        <Download className="size-3.5" />
                        下载并在本地核验
                      </Button>
                    </div>
                  ) : loadError ? (
                    <div className="p-6 text-xs text-destructive">{loadError}</div>
                  ) : loadingId === activeVersion.fileId ? (
                    <div className="p-6 text-xs text-muted-foreground">正在加载文件内容…</div>
                  ) : diffMode && diffLines ? (
                    <div className="font-mono text-xs leading-relaxed">
                      {diffLines.map((line, idx) => (
                        <div
                          key={idx}
                          className={cn(
                            'flex border-b border-border/20 px-3 py-0.5',
                            line.type === 'added' && 'bg-emerald-500/12 text-emerald-900 dark:text-emerald-200',
                            line.type === 'removed' && 'bg-rose-500/12 text-rose-900 dark:text-rose-200',
                          )}
                        >
                          <span className="w-8 shrink-0 select-none text-right text-[10px] text-muted-foreground/70">
                            {line.leftLine ?? ''}
                          </span>
                          <span className="w-8 shrink-0 select-none pe-2 text-right text-[10px] text-muted-foreground/70">
                            {line.rightLine ?? ''}
                          </span>
                          <span className="w-4 shrink-0 select-none font-bold">
                            {line.type === 'added' ? '+' : line.type === 'removed' ? '-' : ' '}
                          </span>
                          <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                            {line.text || ' '}
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <pre className="whitespace-pre-wrap break-words p-5 font-mono text-xs leading-relaxed text-foreground/90">
                      {contentCache[activeVersion.fileId] ?? ''}
                    </pre>
                  )}
                </ScrollArea>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
