'use client';

import { useEffect, useMemo, useState } from 'react';
import {
  Clock,
  Download,
  FileCode2,
  FileSpreadsheet,
  FileText,
  GitCompareArrows,
  History,
  Presentation,
  User,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
import { cn } from '@/lib/utils';
import { workspaceApi } from '@/lib/api';
import {
  computeLineDiff,
  type SnapshotGroup,
  type SnapshotStage,
  type SnapshotVersion,
} from './collab-viz-data';

interface SnapshotViewPanelProps {
  groups: SnapshotGroup[];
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
    label: '协作附件',
    className: 'bg-muted text-muted-foreground border-border',
  },
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

function FileIcon({ filename }: { filename: string }) {
  const low = filename.toLowerCase();
  if (low.endsWith('.pptx')) return <Presentation className="size-4 text-orange-500" />;
  if (low.endsWith('.xlsx') || low.endsWith('.csv')) return <FileSpreadsheet className="size-4 text-emerald-600" />;
  if (low.endsWith('.json') || low.endsWith('.html')) return <FileCode2 className="size-4 text-indigo-500" />;
  return <FileText className="size-4 text-[#3370FF]" />;
}

export function SnapshotViewPanel({ groups }: SnapshotViewPanelProps) {
  const [selectedGroupKey, setSelectedGroupKey] = useState<string | null>(groups[0]?.key ?? null);
  const [selectedVersionId, setSelectedVersionId] = useState<string | null>(null);
  const [compareVersionId, setCompareVersionId] = useState<string | null>(null);
  const [diffMode, setDiffMode] = useState(false);

  const [contentCache, setContentCache] = useState<Record<string, string>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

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

  // Fetch text preview for active (and optional compare) snapshot
  useEffect(() => {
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
          const resp = await workspaceApi.fetchFile(ver.fileId);
          const text = await resp.text();
          if (!cancelled) {
            setContentCache((prev) => ({ ...prev, [ver.fileId]: text }));
          }
        } catch (err) {
          if (!cancelled) {
            setLoadError(err instanceof Error ? err.message : '无法加载快照内容');
          }
        } finally {
          if (!cancelled) setLoadingId(null);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [activeVersion, compareVersion, diffMode, contentCache]);

  const diffLines = useMemo(() => {
    if (!diffMode || !activeVersion || !compareVersion) return null;
    const before = contentCache[compareVersion.fileId];
    const after = contentCache[activeVersion.fileId];
    if (before === undefined || after === undefined) return null;
    return computeLineDiff(before, after);
  }, [diffMode, activeVersion, compareVersion, contentCache]);

  if (groups.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-8 text-center">
        <div className="flex size-12 items-center justify-center rounded-full bg-muted">
          <History className="size-5 text-muted-foreground" />
        </div>
        <p className="text-sm font-medium text-foreground">当前工作区还没有文档快照</p>
        <p className="max-w-sm text-xs text-muted-foreground">
          智能体上传修改预览（Markdown / JSON）或定稿交付物（PPTX / XLSX / DOCX）后，这里会自动构建版本时间轴与差异视图。
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-5 lg:flex-row">
      {/* Left rail: Document groups & version timeline */}
      <div className="flex w-full shrink-0 flex-col gap-3 lg:w-80">
        <div className="rounded-xl border border-border bg-card">
          <div className="flex items-center justify-between border-b border-border px-3.5 py-2.5">
            <span className="text-xs font-semibold text-foreground">交付物与提案列表</span>
            <span className="font-mono text-[11px] text-muted-foreground">{groups.length} 份</span>
          </div>
          <ScrollArea className="max-h-56 lg:max-h-64">
            <div className="divide-y divide-border/60 p-1.5">
              {groups.map((g) => {
                const selected = g.key === activeGroup?.key;
                const stageMeta = STAGE_META[g.latestStage];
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
                      <div className="mt-0.5 flex items-center gap-1.5">
                        <Badge variant="outline" className={cn('h-4 px-1 text-[10px]', stageMeta.className)}>
                          {stageMeta.label}
                        </Badge>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          {g.versions.length} 个快照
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
                  const stageMeta = STAGE_META[v.stage];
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
                          <Badge variant="outline" className={cn('h-4 px-1.5 text-[10px]', stageMeta.className)}>
                            {stageMeta.label}
                          </Badge>
                        </div>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          {formatBytes(v.size)}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                        <span className="inline-flex items-center gap-1 truncate">
                          <User className="size-3 shrink-0" />
                          {v.uploadedBy}
                        </span>
                        <span className="ms-auto inline-flex items-center gap-1 font-mono text-[10px] tabular-nums">
                          <Clock className="size-3 shrink-0" />
                          {formatDate(v.createdAt)}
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
                  <div className="text-[11px] text-muted-foreground">
                    提交者：{activeVersion.uploadedBy} · {formatBytes(activeVersion.size)} ·{' '}
                    {formatDate(activeVersion.createdAt)}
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
                  onClick={() => void workspaceApi.downloadFile(activeVersion.fileId, activeVersion.baseName)}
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
                      {v.versionLabel} ({v.uploadedBy} · {formatDate(v.createdAt)})
                    </option>
                  ))}
                </select>
                <span className="text-muted-foreground">→ 当前版本：</span>
                <span className="font-mono font-semibold text-foreground">{activeVersion.versionLabel}</span>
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
                      Office 二进制交付物（{formatBytes(activeVersion.size)}）· 版本 {activeVersion.versionLabel}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    className="mt-1 gap-1.5 bg-[#3370FF] text-white hover:bg-[#2860e0]"
                    onClick={() => void workspaceApi.downloadFile(activeVersion.fileId, activeVersion.baseName)}
                  >
                    <Download className="size-3.5" />
                    下载并在本地 Office 打开核验
                  </Button>
                </div>
              ) : loadError ? (
                <div className="p-6 text-xs text-destructive">{loadError}</div>
              ) : loadingId === activeVersion.fileId ? (
                <div className="p-6 text-xs text-muted-foreground">正在加载快照文本…</div>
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
                      <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">{line.text || ' '}</span>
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
  );
}
