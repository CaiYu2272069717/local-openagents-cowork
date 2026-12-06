'use client';

import { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Bot,
  FileText,
  FolderSync,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  User,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
import { cn } from '@/lib/utils';
import type { CollabActionKind, FlowEdge, FlowGraph, FlowNode } from './collab-viz-data';

interface MessageFlowPanelProps {
  graph: FlowGraph;
  onOpenFileHistory: (fileId?: string) => void;
}

const ACTION_STYLE: Record<
  CollabActionKind,
  { label: string; stroke: string; badgeClass: string }
> = {
  handoff: {
    label: '口径交接',
    stroke: '#3370FF',
    badgeClass: 'bg-[#3370FF]/10 text-[#3370FF] border-[#3370FF]/25',
  },
  preview: {
    label: '修改预览',
    stroke: '#6366F1',
    badgeClass: 'bg-indigo-500/10 text-indigo-600 dark:text-indigo-300 border-indigo-500/25',
  },
  approve: {
    label: '确认通过',
    stroke: '#10B981',
    badgeClass: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/25',
  },
  reject: {
    label: '异议驳回',
    stroke: '#F43F5E',
    badgeClass: 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/25',
  },
  immediate: {
    label: '即时提醒',
    stroke: '#F59E0B',
    badgeClass: 'bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25',
  },
  digest: {
    label: '状态汇总',
    stroke: '#64748B',
    badgeClass: 'bg-muted text-muted-foreground border-border',
  },
  merge: {
    label: '定稿合入',
    stroke: '#059669',
    badgeClass: 'bg-emerald-600/15 text-emerald-700 dark:text-emerald-300 border-emerald-600/30',
  },
  overwrite: {
    label: '直接覆写',
    stroke: '#DC2626',
    badgeClass: 'bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30',
  },
};

interface PositionedNode extends FlowNode {
  x: number;
  y: number;
}

const SVG_W = 860;
const SVG_H = 440;

function layoutNodes(nodes: FlowNode[]): PositionedNode[] {
  const humans = nodes.filter((n) => n.kind === 'human');
  const agents = nodes.filter((n) => n.kind === 'agent');
  const workspace = nodes.find((n) => n.kind === 'workspace');

  const placed: PositionedNode[] = [];

  const spreadX = (count: number, idx: number, margin = 130) => {
    if (count <= 1) return SVG_W / 2;
    const usable = SVG_W - margin * 2;
    return margin + (usable * idx) / (count - 1);
  };

  humans.forEach((n, i) => {
    placed.push({ ...n, x: spreadX(humans.length, i, 150), y: 66 });
  });

  agents.forEach((n, i) => {
    placed.push({ ...n, x: spreadX(agents.length, i, 150), y: 215 });
  });

  if (workspace) {
    placed.push({ ...workspace, x: SVG_W / 2, y: 368 });
  }

  return placed;
}

function curvedPath(x1: number, y1: number, x2: number, y2: number, bend: number): string {
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const nx = -dy / len;
  const ny = dx / len;
  const cx = mx + nx * bend;
  const cy = my + ny * bend;
  return `M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`;
}

export function MessageFlowPanel({ graph, onOpenFileHistory }: MessageFlowPanelProps) {
  const totalRounds = graph.edges.length;
  const [currentRound, setCurrentRound] = useState<number>(totalRounds);
  const [showAll, setShowAll] = useState<boolean>(false);
  const [playing, setPlaying] = useState<boolean>(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  useEffect(() => {
    setCurrentRound((prev) => (prev === 0 || prev > totalRounds ? totalRounds : prev));
  }, [totalRounds]);

  useEffect(() => {
    if (!playing || totalRounds === 0) return;
    const timer = setInterval(() => {
      setCurrentRound((prev) => {
        if (prev >= totalRounds) {
          setPlaying(false);
          return totalRounds;
        }
        return prev + 1;
      });
    }, 1500);
    return () => clearInterval(timer);
  }, [playing, totalRounds]);

  const placedNodes = useMemo(() => layoutNodes(graph.nodes), [graph.nodes]);
  const nodePos = useMemo(() => new Map(placedNodes.map((n) => [n.id, n])), [placedNodes]);

  const visibleEdges = useMemo(() => {
    const base = showAll ? graph.edges : graph.edges.slice(0, Math.max(0, currentRound));
    if (!selectedNodeId) return base;
    return base.filter((e) => e.fromId === selectedNodeId || e.toIds.includes(selectedNodeId));
  }, [graph.edges, showAll, currentRound, selectedNodeId]);

  const activeEdge: FlowEdge | null = useMemo(() => {
    if (totalRounds === 0) return null;
    return graph.edges[Math.max(0, Math.min(currentRound - 1, totalRounds - 1))] ?? null;
  }, [graph.edges, currentRound, totalRounds]);

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-5 xl:flex-row">
      {/* Main Interactive Topology Canvas + Scrubber */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col rounded-xl border border-border bg-card">
        {/* Legend bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-muted-foreground">
            {(['handoff', 'preview', 'approve', 'reject', 'immediate', 'merge'] as const).map((k) => (
              <span key={k} className="inline-flex items-center gap-1.5">
                <span className="size-2 rounded-full" style={{ backgroundColor: ACTION_STYLE[k].stroke }} />
                {ACTION_STYLE[k].label}
              </span>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <span className="rounded-full border border-[#3370FF]/25 bg-[#3370FF]/8 px-2 py-0.5 text-[10px] font-medium text-[#3370FF]">
              全局视角 · 频道 + 全员私聊
            </span>
            {selectedNodeId && (
              <Button
                variant="ghost"
                size="sm"
                className="h-6 px-2 text-[11px] text-[#3370FF]"
                onClick={() => setSelectedNodeId(null)}
              >
                清除节点筛选
              </Button>
            )}
          </div>
        </div>

        {/* SVG Topology Stage */}
        <div className="relative flex min-h-[300px] flex-1 items-center justify-center overflow-hidden bg-muted/20 p-3">
          {placedNodes.length <= 1 ? (
            <div className="text-center text-xs text-muted-foreground">
              暂无协作节点，接入 Agent 并发起对话后此处自动绘制信息流拓扑。
            </div>
          ) : (
            <svg
              viewBox={`0 0 ${SVG_W} ${SVG_H}`}
              className="h-full max-h-[440px] w-full max-w-[880px] select-none"
            >
              <defs>
                {(Object.keys(ACTION_STYLE) as CollabActionKind[]).map((k) => (
                  <marker
                    key={k}
                    id={`arrow-${k}`}
                    viewBox="0 0 10 10"
                    refX="8"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1.5 L 10 5 L 0 8.5 z" fill={ACTION_STYLE[k].stroke} />
                  </marker>
                ))}
              </defs>

              {/* Layer tier subtle guide bands */}
              <text x="16" y="34" className="fill-muted-foreground/60 text-[11px] font-medium">
                人类角色层
              </text>
              <text x="16" y="182" className="fill-muted-foreground/60 text-[11px] font-medium">
                智能体执行层
              </text>
              <text x="16" y="344" className="fill-muted-foreground/60 text-[11px] font-medium">
                共享文档与频道层
              </text>

              {/* Directed message edges */}
              {visibleEdges.map((edge) => {
                const src = nodePos.get(edge.fromId);
                if (!src) return null;
                const isLatest = activeEdge?.eventId === edge.eventId && !showAll;
                const style = ACTION_STYLE[edge.action];

                return edge.toIds.map((tid, tIdx) => {
                  const dst = nodePos.get(tid);
                  if (!dst) return null;
                  const bend = ((edge.round % 5) - 2) * 18 + tIdx * 12;
                  const d = curvedPath(src.x, src.y, dst.x, dst.y, bend);
                  return (
                    <g key={`${edge.eventId}-${tid}`}>
                      <path
                        d={d}
                        fill="none"
                        stroke={style.stroke}
                        strokeWidth={isLatest ? 3 : 1.5}
                        strokeOpacity={isLatest ? 0.95 : 0.25}
                        strokeDasharray={isLatest ? '6 4' : undefined}
                        markerEnd={`url(#arrow-${edge.action})`}
                        className="cursor-pointer transition-all"
                        onClick={() => {
                          setShowAll(false);
                          setPlaying(false);
                          setCurrentRound(edge.round);
                        }}
                      />
                      {isLatest && (
                        <circle r="4.5" fill={style.stroke}>
                          <animateMotion dur="1.4s" repeatCount="indefinite" path={d} />
                        </circle>
                      )}
                    </g>
                  );
                });
              })}

              {/* Nodes */}
              {placedNodes.map((node) => {
                const isSelected = selectedNodeId === node.id;
                const isActiveParticipant =
                  activeEdge && (activeEdge.fromId === node.id || activeEdge.toIds.includes(node.id));
                const boxW = node.kind === 'workspace' ? 210 : 178;
                const boxH = 54;
                return (
                  <g
                    key={node.id}
                    transform={`translate(${node.x - boxW / 2}, ${node.y - boxH / 2})`}
                    className="cursor-pointer"
                    onClick={() => setSelectedNodeId((prev) => (prev === node.id ? null : node.id))}
                  >
                    <rect
                      width={boxW}
                      height={boxH}
                      rx={12}
                      className={cn(
                        'fill-card transition-all',
                        isSelected
                          ? 'stroke-[#3370FF] stroke-2'
                          : isActiveParticipant
                            ? 'stroke-[#3370FF]/70 stroke-[1.75]'
                            : 'stroke-border stroke-1',
                      )}
                    />
                    <foreignObject width={boxW} height={boxH}>
                      <div className="flex h-full items-center gap-2.5 px-3">
                        <div
                          className={cn(
                            'flex size-8 shrink-0 items-center justify-center rounded-lg',
                            node.kind === 'human'
                              ? 'bg-sky-500/12 text-sky-600 dark:text-sky-400'
                              : node.kind === 'workspace'
                                ? 'bg-emerald-500/12 text-emerald-600 dark:text-emerald-400'
                                : 'bg-[#3370FF]/12 text-[#3370FF] dark:text-blue-400',
                          )}
                        >
                          {node.kind === 'human' ? (
                            <User className="size-4" />
                          ) : node.kind === 'workspace' ? (
                            <FolderSync className="size-4" />
                          ) : (
                            <Bot className="size-4" />
                          )}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="truncate text-xs font-semibold text-foreground">{node.label}</span>
                            {node.kind === 'agent' && (
                              <span
                                className={cn(
                                  'size-2 shrink-0 rounded-full',
                                  node.status === 'online' ? 'bg-emerald-500' : 'bg-muted-foreground/40',
                                )}
                              />
                            )}
                          </div>
                          <div className="truncate font-mono text-[10px] text-muted-foreground">
                            {node.kind === 'agent'
                              ? `${node.agentType || 'agent'} · ${node.status === 'online' ? '在线' : '离线'}`
                              : node.kind === 'human'
                                ? '人类角色'
                                : '共享文件与频道'}
                          </div>
                        </div>
                      </div>
                    </foreignObject>
                  </g>
                );
              })}
            </svg>
          )}
        </div>

        {/* Bottom Playback Scrubber */}
        <div className="flex flex-wrap items-center gap-3 border-t border-border bg-muted/30 px-4 py-2.5">
          <div className="flex items-center gap-1">
            <Button
              variant="outline"
              size="icon"
              className="size-7"
              disabled={totalRounds === 0}
              onClick={() => {
                setShowAll(false);
                setPlaying(false);
                setCurrentRound(1);
              }}
              title="回到第 1 轮"
            >
              <RotateCcw className="size-3.5" />
            </Button>
            <Button
              variant="outline"
              size="icon"
              className="size-7"
              disabled={totalRounds === 0 || currentRound <= 1}
              onClick={() => {
                setShowAll(false);
                setPlaying(false);
                setCurrentRound((r) => Math.max(1, r - 1));
              }}
              title="上一轮"
            >
              <SkipBack className="size-3.5" />
            </Button>
            <Button
              size="icon"
              className="size-7 bg-[#3370FF] text-white hover:bg-[#2860e0]"
              disabled={totalRounds === 0}
              onClick={() => {
                setShowAll(false);
                if (!playing && currentRound >= totalRounds) setCurrentRound(1);
                setPlaying((p) => !p);
              }}
              title={playing ? '暂停回放' : '自动回放'}
            >
              {playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
            </Button>
            <Button
              variant="outline"
              size="icon"
              className="size-7"
              disabled={totalRounds === 0 || currentRound >= totalRounds}
              onClick={() => {
                setShowAll(false);
                setPlaying(false);
                setCurrentRound((r) => Math.min(totalRounds, r + 1));
              }}
              title="下一轮"
            >
              <SkipForward className="size-3.5" />
            </Button>
          </div>

          <input
            type="range"
            min={totalRounds > 0 ? 1 : 0}
            max={totalRounds}
            value={Math.min(currentRound, totalRounds)}
            disabled={totalRounds === 0}
            onChange={(e) => {
              setShowAll(false);
              setPlaying(false);
              setCurrentRound(Number(e.target.value));
            }}
            className="h-1.5 min-w-[140px] flex-1 accent-[#3370FF]"
          />

          <span className="font-mono text-xs tabular-nums text-foreground">
            {totalRounds === 0 ? '0 / 0' : `R${currentRound} / ${totalRounds}`}
          </span>

          <Button
            variant={showAll ? 'default' : 'outline'}
            size="sm"
            className={cn('h-7 text-xs', showAll && 'bg-[#3370FF] text-white hover:bg-[#2860e0]')}
            onClick={() => {
              setPlaying(false);
              setShowAll((s) => !s);
            }}
          >
            {showAll ? '全部连线中' : '显示全部轨迹'}
          </Button>
        </div>
      </div>

      {/* Right side: Round Inspector & Timeline List */}
      <div className="flex w-full shrink-0 flex-col gap-3 xl:w-96">
        {/* Selected Round Detail Card */}
        <div className="rounded-xl border border-border bg-card p-4">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold text-foreground">当前轮次详情</span>
            {activeEdge && (
              <Badge variant="outline" className={cn('h-5 px-1.5 text-[10px]', ACTION_STYLE[activeEdge.action].badgeClass)}>
                {ACTION_STYLE[activeEdge.action].label}
              </Badge>
            )}
          </div>
          {!activeEdge ? (
            <p className="text-xs text-muted-foreground">暂无可检查的交互轮次。</p>
          ) : (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <span className="rounded bg-muted px-1.5 py-0.5 font-mono font-medium">
                  R{activeEdge.round}
                </span>
                <span className="font-medium text-foreground">{activeEdge.fromLabel}</span>
                <ArrowRight className="size-3 text-muted-foreground" />
                <span className="font-medium text-foreground">{activeEdge.toLabels.join('、')}</span>
                <span className="rounded bg-muted/80 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                  {activeEdge.isDirect ? '私聊' : `#${activeEdge.channelName || 'shared'}`}
                </span>
                {activeEdge.conflictId && (
                  <Badge variant="outline" className="ms-auto h-5 border-rose-500/30 bg-rose-500/10 px-1.5 font-mono text-[10px] text-rose-700 dark:text-rose-300">
                    {activeEdge.conflictId}
                  </Badge>
                )}
              </div>
              <div className="max-h-36 overflow-y-auto whitespace-pre-wrap rounded-lg bg-muted/40 p-2.5 text-xs leading-relaxed text-foreground/90">
                {activeEdge.content}
              </div>
              {activeEdge.fileRefs.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {activeEdge.fileRefs.map((ref) => (
                    <button
                      key={ref.fileId}
                      type="button"
                      onClick={() => onOpenFileHistory(ref.fileId)}
                      className="inline-flex items-center gap-1 rounded border border-border bg-background px-2 py-0.5 text-[11px] text-[#3370FF] hover:bg-[#3370FF]/5"
                    >
                      <FileText className="size-3" />
                      {ref.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Compact Chronological Round List */}
        <div className="flex min-h-0 flex-1 flex-col rounded-xl border border-border bg-card">
          <div className="flex items-center justify-between border-b border-border px-3.5 py-2.5">
            <span className="text-xs font-semibold text-foreground">消息传递时序</span>
            <span className="font-mono text-[11px] text-muted-foreground">{graph.edges.length} 条</span>
          </div>
          <ScrollArea className="min-h-0 flex-1">
            <div className="divide-y divide-border/60 p-1.5">
              {graph.edges.map((edge) => {
                const isSelected = activeEdge?.eventId === edge.eventId && !showAll;
                const style = ACTION_STYLE[edge.action];
                return (
                  <button
                    key={edge.eventId}
                    type="button"
                    onClick={() => {
                      setShowAll(false);
                      setPlaying(false);
                      setCurrentRound(edge.round);
                    }}
                    className={cn(
                      'flex w-full flex-col gap-1 rounded-lg px-2.5 py-2 text-left transition-colors',
                      isSelected ? 'bg-[#3370FF]/10' : 'hover:bg-muted/50',
                    )}
                  >
                    <div className="flex items-center gap-1.5 text-[11px]">
                      <span className="font-mono font-semibold text-muted-foreground">R{edge.round}</span>
                      <span className="truncate font-medium text-foreground">{edge.fromLabel}</span>
                      <ArrowRight className="size-2.5 shrink-0 text-muted-foreground" />
                      <span className="truncate text-muted-foreground">{edge.toLabels.join(', ')}</span>
                      <span className="ms-auto shrink-0 rounded bg-muted px-1 py-0.2 font-mono text-[9px] text-muted-foreground">
                        {edge.isDirect ? '私聊' : '频道'}
                      </span>
                      <span
                        className="size-2 shrink-0 rounded-full"
                        style={{ backgroundColor: style.stroke }}
                        title={style.label}
                      />
                    </div>
                    <p className="line-clamp-1 text-[11px] text-muted-foreground">{edge.summary}</p>
                  </button>
                );
              })}
            </div>
          </ScrollArea>
        </div>
      </div>
    </div>
  );
}
