'use client';

import * as React from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  GitBranch,
  Layers,
  Lock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Wrench,
} from 'lucide-react';
import { workspaceApi } from '@/lib/api';
import { useWorkspace } from '@/lib/workspace-context';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';

export type RqSection = 'tasks' | 'coord' | 'versions';

interface RqTaskItem {
  id: string;
  task_key: string;
  title: string;
  owner_role: string;
  agent_name?: string | null;
  goal: string;
  deadline?: string | null;
  constraints: string[];
  expected_artifact?: string | null;
  plan_summary: string;
  status: string;
  hold_reason?: string | null;
  held_by_id?: string | null;
  version: number;
  updated_at?: string | null;
}

interface RqDependencyItem {
  id: string;
  upstream_task_id: string;
  downstream_task_id: string;
  kind: string;
  description: string;
}

interface RqContextItem {
  id: string;
  layer: 'must_share' | 'subscribable' | 'isolated';
  title: string;
  owner_role: string;
  conclusion: string;
  applicability: string;
  constraints: string[];
  source_ref?: string | null;
  raw_content?: string | null;
  sensitivity_check: string;
  created_at?: string | null;
}

interface RqChangeItem {
  id: string;
  title: string;
  change_type: string;
  summary: string;
  proposed_by: string;
  urgency: string;
  status: string;
  required_confirmers: string[];
  confirmations: Record<string, { decision: string; actor?: string; actor_type?: string; comment?: string; at?: string }>;
  affected_map: { direct?: string[]; indirect?: string[]; unaffected?: string[] };
  effective_version?: number | null;
  require_human?: boolean;
  created_at?: string | null;
}

interface RqBaselineItem {
  id: string;
  version_no: number;
  summary: string;
  confirmed_by: string[];
  created_at?: string | null;
}

interface RqNotificationItem {
  id: string;
  target_role: string;
  target_agent?: string | null;
  impact_level: string;
  urgency: string;
  title: string;
  content: string;
  delivered_at?: string | null;
  acknowledged_at?: string | null;
  created_at?: string | null;
}

interface RqConflictItem {
  id: string;
  conflict_type: string;
  title: string;
  summary: string;
  involved_roles: string[];
  status: string;
  positions: Record<string, { constraint?: string; negotiable?: string; cost?: string }>;
  resolution_summary?: string | null;
  proposed_by?: string | null;
  required_confirmers: string[];
  confirmations: Record<string, { decision: string; actor?: string; actor_type?: string; comment?: string }>;
  verification_summary?: string | null;
  created_at?: string | null;
}

interface RqReworkItem {
  id: string;
  target_role: string;
  target_agent?: string | null;
  impact_level: string;
  strategy: string;
  invalidated_parts: string[];
  preserved_parts: string[];
  action_summary: string;
  status: string;
  verification_notes?: string | null;
}

interface RqSnapshot {
  current_baseline_version: number;
  tasks: RqTaskItem[];
  dependencies: RqDependencyItem[];
  contexts: RqContextItem[];
  changes: RqChangeItem[];
  baseline_versions: RqBaselineItem[];
  notifications: RqNotificationItem[];
  conflicts: RqConflictItem[];
  reworks: RqReworkItem[];
  metrics: {
    rq1: {
      total_notifications: number;
      direct_notifications: number;
      direct_delivered: number;
      suppressed_unaffected: number;
      disturbance_rate: number;
      total_changes: number;
      confirmed_changes: number;
      confirmation_closure_rate: number;
      isolated_entries: number;
      sensitivity_blocked_count: number;
    };
    rq2: {
      total_conflicts: number;
      resolved_conflicts: number;
      total_rework_plans: number;
      localized_rework_plans: number;
      verified_reworks: number;
    };
  };
}

function inferRoleFromEmail(email?: string | null): string {
  if (!email) return '';
  return email.split('@')[0].trim();
}

const STATUS_LABELS: Record<string, string> = {
  not_started: '未开始',
  in_progress: '进行中',
  blocked: '已阻塞',
  completed: '已完成',
  pending_confirmation: '待确认',
  confirmed: '已确认生效',
  rejected: '已驳回',
  superseded: '已被取代',
  detected: '已发现',
  negotiating: '协商中',
  proposed: '待确认方案',
  resolved: '已解决',
  dismissed: '非实质冲突',
  escalated: '已升级人工',
  pending: '待执行',
  verified: '已复核',
};

const KIND_LABELS: Record<string, string> = {
  data: '数据依赖',
  temporal: '时序依赖',
  cowrite: '同写依赖',
  business_object: '对象关联',
  deadline: '交付期限变更',
  review_requirement: '审核要求变更',
  core_goal: '核心目标变更',
  constraint: '约束变更',
  artifact: '成果变更',
  compound: '复合变更',
  keep: '保持原任务',
  update_input: '更新任务输入',
  adjust_plan: '调整执行计划',
  local_patch: '局部修复',
  replan: '重新规划',
};

const labelOf = (map: Record<string, string>, key: string) => map[key] || key;

export function RqCollabView({ section }: { section: RqSection }) {
  const { workspace, currentUser } = useWorkspace();
  const viewerRole = inferRoleFromEmail(currentUser?.id) || currentUser?.name || '';
  const [snapshot, setSnapshot] = React.useState<RqSnapshot | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [busyId, setBusyId] = React.useState<string | null>(null);
  const [rulingDrafts, setRulingDrafts] = React.useState<Record<string, string>>({});
  const [contextFilter, setContextFilter] = React.useState<'all' | 'must_share' | 'subscribable' | 'isolated'>('all');

  const refresh = React.useCallback(async () => {
    if (!workspace?.workspaceId) return;
    setLoading(true);
    setError(null);
    try {
      const data = (await workspaceApi.getRqSnapshot(viewerRole || undefined)) as unknown as RqSnapshot;
      setSnapshot(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载协作状态失败');
    } finally {
      setLoading(false);
    }
  }, [workspace?.workspaceId, viewerRole]);

  React.useEffect(() => {
    void refresh();
    const timer = setInterval(() => {
      void refresh();
    }, 5000);
    return () => clearInterval(timer);
  }, [refresh]);

  const handleConfirmChange = async (changeId: string, decision: 'agree' | 'object') => {
    if (!viewerRole) return;
    setBusyId(changeId);
    try {
      await workspaceApi.rqPost(`changes/${changeId}/confirm`, {
        role: viewerRole,
        actor: currentUser?.id || viewerRole,
        actor_type: 'human',
        decision,
        comment: decision === 'agree' ? '成员页面确认同意' : '成员页面提出异议',
      });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : '提交确认失败');
    } finally {
      setBusyId(null);
    }
  };

  const handleConfirmConflict = async (conflictId: string, decision: 'agree' | 'object') => {
    if (!viewerRole) return;
    setBusyId(conflictId);
    try {
      await workspaceApi.rqPost(`conflicts/${conflictId}/confirm`, {
        role: viewerRole,
        actor: currentUser?.id || viewerRole,
        actor_type: 'human',
        decision,
        comment: decision === 'agree' ? '成员页面确认兼容方案' : '成员页面提出异议',
      });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : '提交冲突确认失败');
    } finally {
      setBusyId(null);
    }
  };

  const handleHumanRuling = async (conflict: RqConflictItem) => {
    const text = (rulingDrafts[conflict.id] ?? conflict.resolution_summary ?? '').trim();
    if (!text) {
      setError('请先填写最终裁决方案内容');
      return;
    }
    setBusyId(conflict.id);
    try {
      await workspaceApi.rqPost(`conflicts/${conflict.id}/human-decide`, {
        decided_by: currentUser?.id || viewerRole || 'human',
        ruling_summary: text,
      });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : '提交用户裁决失败');
    } finally {
      setBusyId(null);
    }
  };

  const taskById = React.useMemo(() => {
    const map = new Map<string, RqTaskItem>();
    for (const t of snapshot?.tasks || []) map.set(t.id, t);
    return map;
  }, [snapshot?.tasks]);

  const titles: Record<RqSection, { title: string; subtitle: string }> = {
    tasks: {
      title: '任务依赖与共享任务池',
      subtitle: '实时展示各角色并发任务、截止时间、硬约束、版本与上下游依赖关系（RQ1/RQ2 底座）',
    },
    coord: {
      title: '协调事项（定向通知 · 冲突协商 · 局部返工）',
      subtitle: '区分强受影响立即通知、弱受影响摘要与无关抑制；展示 S3/S4 冲突协商与 S5 局部返工范围',
    },
    versions: {
      title: '版本与交接（分层上下文 · 基准版本 · 协作指标）',
      subtitle: 'S1 三层上下文权限边界（隔离资料仅本人可见）、冻结基准版本与 RQ1/RQ2 量化指标',
    },
  };

  return (
    <div className="flex h-full flex-col overflow-hidden bg-background">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-6 py-4">
        <div className="min-w-0">
          <h1 className="text-lg font-semibold tracking-tight">{titles[section].title}</h1>
          <p className="text-xs text-muted-foreground mt-0.5">{titles[section].subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <Badge variant="outline" className="text-xs">
            当前视角：{viewerRole || '未识别角色'}
          </Badge>
          <Badge variant="secondary" className="text-xs">
            基准版本：v{snapshot?.current_baseline_version ?? 0}
          </Badge>
          <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={loading}>
            <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            刷新
          </Button>
        </div>
      </div>

      {error && (
        <div className="mx-6 mt-3 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {error}
        </div>
      )}

      {/* Body */}
      <div className="flex-1 overflow-y-auto p-6 space-y-6">
        {!snapshot ? (
          <div className="text-sm text-muted-foreground">正在加载工作区协作状态...</div>
        ) : section === 'tasks' ? (
          <>
            {/* Shared Task Pool */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-semibold">共享任务池（{snapshot.tasks.length}）</h2>
              </div>
              {snapshot.tasks.length === 0 ? (
                <div className="rounded-lg border border-dashed p-6 text-center text-xs text-muted-foreground">
                  暂无已登记任务。专业 Agent 开工后调用 <code>upsert-task</code> 将自动同步到这里。
                </div>
              ) : (
                <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                  {snapshot.tasks.map((t) => (
                    <div key={t.id} className="rounded-lg border bg-card p-4 space-y-2 shadow-xs">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-medium text-sm">{t.title}</div>
                          <div className="text-xs text-muted-foreground">
                            角色：{t.owner_role} {t.agent_name ? `· Agent：${t.agent_name}` : ''}
                          </div>
                        </div>
                        <div className="flex items-center gap-1">
                          <Badge variant="outline" className="text-[11px]">v{t.version}</Badge>
                          <Badge variant={t.status === 'completed' ? 'default' : t.status === 'blocked' ? 'destructive' : 'secondary'} className="text-[11px]">
                            {labelOf(STATUS_LABELS, t.status)}
                          </Badge>
                        </div>
                      </div>
                      {t.deadline && (
                        <div className="text-xs text-amber-600 dark:text-amber-400 font-medium">
                          截止时间：{t.deadline}
                        </div>
                      )}
                      {t.hold_reason && (
                        <div className="rounded border border-destructive/40 bg-destructive/10 px-2.5 py-1.5 text-[11px] text-destructive">
                          已挂起等待裁决：{t.hold_reason}
                        </div>
                      )}
                      {t.plan_summary && (
                        <p className="text-xs text-foreground/90 leading-relaxed">{t.plan_summary}</p>
                      )}
                      {t.constraints.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-1">
                          {t.constraints.map((c, idx) => (
                            <Badge key={idx} variant="outline" className="text-[10px] font-normal">
                              {c}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Dependency Graph */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <GitBranch className="h-4 w-4 text-primary" />
                <h2 className="text-sm font-semibold">任务依赖关系（{snapshot.dependencies.length}）</h2>
              </div>
              {snapshot.dependencies.length === 0 ? (
                <div className="rounded-lg border border-dashed p-5 text-center text-xs text-muted-foreground">
                  暂无显式任务依赖边。
                </div>
              ) : (
                <div className="space-y-2">
                  {snapshot.dependencies.map((d) => {
                    const up = taskById.get(d.upstream_task_id);
                    const down = taskById.get(d.downstream_task_id);
                    return (
                      <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-card px-4 py-3 text-xs">
                        <div className="flex items-center gap-2">
                          <Badge variant="secondary">{up ? `${up.owner_role} · ${up.title}` : d.upstream_task_id}</Badge>
                          <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" />
                          <Badge variant="secondary">{down ? `${down.owner_role} · ${down.title}` : d.downstream_task_id}</Badge>
                          <Badge variant="outline">{labelOf(KIND_LABELS, d.kind)}</Badge>
                        </div>
                        {d.description && <span className="text-muted-foreground">{d.description}</span>}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          </>
        ) : section === 'coord' ? (
          <>
            {/* RQ1 Changes & Confirmations */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-amber-500" />
                <h2 className="text-sm font-semibold">RQ1 变更定向通知与确认闭环（{snapshot.changes.length}）</h2>
              </div>
              {snapshot.changes.length === 0 ? (
                <div className="rounded-lg border border-dashed p-5 text-center text-xs text-muted-foreground">
                  暂无变更记录。
                </div>
              ) : (
                <div className="space-y-3">
                  {snapshot.changes.map((c) => {
                    const confEntries = Object.entries(c.confirmations || {});
                    const confCount = confEntries.filter(([, x]) => x.decision === 'agree').length;
                    const reqTotal = c.required_confirmers.length;
                    const isRequiredForMe = !viewerRole ? false : c.required_confirmers.includes(viewerRole);
                    const myConf = viewerRole ? (c.confirmations || {})[viewerRole] : undefined;
                    const alreadyAgreedByMe = myConf?.decision === 'agree';
                    const canHumanAct = c.status !== 'confirmed' && Boolean(viewerRole) && isRequiredForMe && !alreadyAgreedByMe;
                    return (
                      <div key={c.id} className="rounded-lg border bg-card p-4 space-y-2.5">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="font-medium text-sm flex flex-wrap items-center gap-2">
                              {c.title}
                              <Badge variant="outline" className="text-[11px]">{labelOf(KIND_LABELS, c.change_type)}</Badge>
                              <Badge variant={c.require_human ? 'destructive' : 'secondary'} className="text-[11px]">
                                {c.require_human ? '需人类确认' : '授权内 Agent 可确认'}
                              </Badge>
                              {c.effective_version ? <Badge className="text-[11px]">已冻结 v{c.effective_version}（锁定）</Badge> : null}
                            </div>
                            <p className="text-xs text-muted-foreground mt-1">{c.summary}</p>
                          </div>
                          <Badge variant={c.status === 'confirmed' ? 'default' : 'secondary'}>
                            {labelOf(STATUS_LABELS, c.status)} ({confCount}/{reqTotal})
                          </Badge>
                        </div>
                        <div className="flex flex-wrap gap-2 text-[11px]">
                          <span className="text-red-600 dark:text-red-400">
                            强受影响（立即通知）：{(c.affected_map.direct || []).join('、') || '无'}
                          </span>
                          <span className="text-amber-600 dark:text-amber-400">
                            弱受影响（阶段摘要）：{(c.affected_map.indirect || []).join('、') || '无'}
                          </span>
                          <span className="text-emerald-600 dark:text-emerald-400">
                            无关方（已抑制打扰）：{(c.affected_map.unaffected || []).join('、') || '无'}
                          </span>
                        </div>
                        {confEntries.length > 0 && (
                          <div className="flex flex-wrap gap-1.5 pt-0.5">
                            {confEntries.map(([role, rec]) => (
                              <Badge key={role} variant={rec.decision === 'agree' ? 'outline' : 'destructive'} className="text-[10px] font-normal">
                                {role}（{rec.actor_type === 'human' ? '人类' : 'Agent'}·{rec.decision === 'agree' ? '已同意' : '有异议'}）
                              </Badge>
                            ))}
                          </div>
                        )}
                        {canHumanAct ? (
                          <div className="flex items-center gap-2 pt-1">
                            <Button
                              size="sm"
                              variant="default"
                              disabled={busyId === c.id}
                              onClick={() => void handleConfirmChange(c.id, 'agree')}
                            >
                              <CheckCircle2 className="mr-1 h-3.5 w-3.5" />
                              确认同意
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={busyId === c.id}
                              onClick={() => void handleConfirmChange(c.id, 'object')}
                            >
                              提出异议
                            </Button>
                          </div>
                        ) : (
                          <div className="text-[11px] text-muted-foreground">
                            {c.status === 'confirmed'
                              ? `已冻结为基准版本 v${c.effective_version}，无需再次确认。`
                              : alreadyAgreedByMe
                                ? `角色 ${viewerRole} 已确认（${myConf?.actor_type === 'human' ? '人类' : 'Agent'}），等待其余必确认方完成。`
                                : !isRequiredForMe
                                  ? '当前角色不在必确认责任人名单中，无需操作。'
                                  : null}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            {/* RQ2 S3/S4 Conflicts */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-rose-500" />
                <h2 className="text-sm font-semibold">RQ2 跨任务冲突协调（S3 计划 / S4 成果，共 {snapshot.conflicts.length}）</h2>
              </div>
              {snapshot.conflicts.length === 0 ? (
                <div className="rounded-lg border border-dashed p-5 text-center text-xs text-muted-foreground">
                  暂无检测到冲突。协调 Agent 发现跨任务计划或成果不兼容后会自动在此发起协商。
                </div>
              ) : (
                <div className="space-y-3">
                  {snapshot.conflicts.map((cf) => {
                    const confEntries = Object.entries(cf.confirmations || {});
                    const myConf = viewerRole ? (cf.confirmations || {})[viewerRole] : undefined;
                    const alreadyAgreedByMe = myConf?.decision === 'agree';
                    const isRequiredForMe = Boolean(viewerRole && (cf.required_confirmers || cf.involved_roles).includes(viewerRole));
                    return (
                    <div key={cf.id} className="rounded-lg border bg-card p-4 space-y-2.5">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <div className="font-medium text-sm flex flex-wrap items-center gap-2">
                            {cf.title}
                            <Badge variant="outline" className="text-[11px]">
                              {cf.conflict_type === 'plan' ? 'S3 计划冲突' : 'S4 成果冲突'}
                            </Badge>
                            {cf.proposed_by && (
                              <Badge variant="secondary" className="text-[10px]">方案提出方：{cf.proposed_by}</Badge>
                            )}
                          </div>
                          <p className="text-xs text-muted-foreground mt-1">{cf.summary}</p>
                        </div>
                        <Badge variant={cf.status === 'resolved' ? 'default' : cf.status === 'escalated' ? 'destructive' : 'secondary'}>
                          {labelOf(STATUS_LABELS, cf.status)}
                        </Badge>
                      </div>
                      {Object.keys(cf.positions || {}).length > 0 && (
                        <div className="grid gap-2 md:grid-cols-2">
                          {Object.entries(cf.positions).map(([role, pos]) => (
                            <div key={role} className="rounded border bg-muted/40 p-2.5 text-xs space-y-0.5">
                              <div className="font-medium">{role} 反馈</div>
                              {pos.constraint && <div>硬约束：{pos.constraint}</div>}
                              {pos.negotiable && <div>可协商：{pos.negotiable}</div>}
                              {pos.cost && <div>调整代价：{pos.cost}</div>}
                            </div>
                          ))}
                        </div>
                      )}
                      {cf.resolution_summary && (
                        <div className="rounded border border-primary/30 bg-primary/5 p-2.5 text-xs">
                          <span className="font-medium">兼容协调方案：</span>
                          {cf.resolution_summary}
                        </div>
                      )}
                      {confEntries.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {confEntries.map(([role, rec]) => (
                            <Badge key={role} variant={rec.decision === 'agree' ? 'outline' : 'destructive'} className="text-[10px] font-normal">
                              {role}（{rec.actor_type === 'human' ? '人类' : 'Agent'}·{rec.decision === 'agree' ? '已同意' : '有异议'}）
                            </Badge>
                          ))}
                        </div>
                      )}
                      {cf.status === 'escalated' ? (
                        <div className="rounded-md border border-destructive/40 bg-destructive/5 p-3 space-y-2">
                          <div className="text-xs font-medium text-destructive">
                            等待用户裁决（涉事 Agent 已自动挂起，避免反复争论）
                          </div>
                          <textarea
                            className="w-full rounded-md border bg-background px-2.5 py-1.5 text-xs min-h-[60px]"
                            placeholder="输入你的最终取舍方案，生效后系统将自动解除挂起并通知相关 Agent 继续执行..."
                            value={rulingDrafts[cf.id] ?? cf.resolution_summary ?? ''}
                            onChange={(e) => setRulingDrafts((prev) => ({ ...prev, [cf.id]: e.target.value }))}
                          />
                          <Button
                            size="sm"
                            disabled={busyId === cf.id}
                            onClick={() => void handleHumanRuling(cf)}
                          >
                            生效用户裁决并恢复 Agent 执行
                          </Button>
                        </div>
                      ) : cf.status !== 'resolved' && isRequiredForMe && !alreadyAgreedByMe ? (
                        <div className="flex items-center gap-2">
                          <Button
                            size="sm"
                            disabled={busyId === cf.id}
                            onClick={() => void handleConfirmConflict(cf.id, 'agree')}
                          >
                            同意协调方案
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyId === cf.id}
                            onClick={() => void handleConfirmConflict(cf.id, 'object')}
                          >
                            提出异议（升级人工并挂起）
                          </Button>
                        </div>
                      ) : (
                        <div className="text-[11px] text-muted-foreground">
                          {cf.status === 'resolved'
                            ? '冲突已解决并闭环，无需重复操作。'
                            : alreadyAgreedByMe
                              ? `角色 ${viewerRole} 已确认方案，等待其余相关方确认。`
                              : null}
                        </div>
                      )}
                    </div>
                  );})}
                </div>
              )}
            </section>

            {/* RQ2 S5 Localized Rework */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <Wrench className="h-4 w-4 text-blue-500" />
                <h2 className="text-sm font-semibold">RQ2 变更影响与局部返工控制（S5，共 {snapshot.reworks.length}）</h2>
              </div>
              {snapshot.reworks.length === 0 ? (
                <div className="rounded-lg border border-dashed p-5 text-center text-xs text-muted-foreground">
                  暂无局部返工计划。
                </div>
              ) : (
                <div className="space-y-2.5">
                  {snapshot.reworks.map((rw) => (
                    <div key={rw.id} className="rounded-lg border bg-card p-4 space-y-2 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="font-medium">
                          目标角色：{rw.target_role} · 策略：<Badge variant="outline">{labelOf(KIND_LABELS, rw.strategy)}</Badge>
                        </div>
                        <Badge variant={rw.status === 'verified' ? 'default' : 'secondary'}>{labelOf(STATUS_LABELS, rw.status)}</Badge>
                      </div>
                      <p>{rw.action_summary}</p>
                      <div className="flex flex-wrap gap-3">
                        <span className="text-rose-600 dark:text-rose-400">
                          失效范围：{rw.invalidated_parts.join('、') || '无'}
                        </span>
                        <span className="text-emerald-600 dark:text-emerald-400">
                          保留有效成果：{rw.preserved_parts.join('、') || '其余未受影响内容'}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        ) : (
          <>
            {/* Metrics Strip */}
            <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border bg-card p-3.5">
                <div className="text-xs text-muted-foreground">RQ1 通知打扰率 / 无关抑制</div>
                <div className="text-xl font-semibold mt-1">
                  {(snapshot.metrics.rq1.disturbance_rate * 100).toFixed(1)}%
                  <span className="text-xs font-normal text-muted-foreground ml-2">
                    抑制 {snapshot.metrics.rq1.suppressed_unaffected} 次
                  </span>
                </div>
              </div>
              <div className="rounded-lg border bg-card p-3.5">
                <div className="text-xs text-muted-foreground">RQ1 变更确认闭环</div>
                <div className="text-xl font-semibold mt-1">
                  {snapshot.metrics.rq1.confirmed_changes} / {snapshot.metrics.rq1.total_changes}
                </div>
              </div>
              <div className="rounded-lg border bg-card p-3.5">
                <div className="text-xs text-muted-foreground">S1 隔离资料 / 敏感拦截</div>
                <div className="text-xl font-semibold mt-1">
                  {snapshot.metrics.rq1.isolated_entries} / {snapshot.metrics.rq1.sensitivity_blocked_count}
                </div>
              </div>
              <div className="rounded-lg border bg-card p-3.5">
                <div className="text-xs text-muted-foreground">RQ2 冲突解决 / 局部返工</div>
                <div className="text-xl font-semibold mt-1">
                  {snapshot.metrics.rq2.resolved_conflicts}/{snapshot.metrics.rq2.total_conflicts}
                  <span className="text-xs font-normal text-muted-foreground ml-2">
                    局部返工 {snapshot.metrics.rq2.localized_rework_plans}
                  </span>
                </div>
              </div>
            </section>

            {/* Frozen Baseline Versions */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-emerald-500" />
                <h2 className="text-sm font-semibold">已冻结基准版本（{snapshot.baseline_versions.length}）</h2>
              </div>
              {snapshot.baseline_versions.length === 0 ? (
                <div className="rounded-lg border border-dashed p-5 text-center text-xs text-muted-foreground">
                  尚无已冻结基准版本。变更获全部必确认方同意后将自动冻结新版本。
                </div>
              ) : (
                <div className="space-y-2">
                  {snapshot.baseline_versions.map((bv) => (
                    <div key={bv.id} className="rounded-lg border bg-card px-4 py-3 text-xs flex items-center justify-between gap-2">
                      <div>
                        <Badge className="mr-2">v{bv.version_no}</Badge>
                        <span className="font-medium">{bv.summary.replace(/^v\d+:\s*/, '')}</span>
                      </div>
                      <span className="text-muted-foreground">确认方：{bv.confirmed_by.join('、')}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* S1 Three-Layer Contexts */}
            <section className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Lock className="h-4 w-4 text-primary" />
                  <h2 className="text-sm font-semibold">S1 分层上下文目录（当前视角可见 {snapshot.contexts.length} 条）</h2>
                </div>
                <div className="flex flex-wrap gap-1">
                  {(['all', 'must_share', 'subscribable', 'isolated'] as const).map((layer) => (
                    <Button
                      key={layer}
                      size="sm"
                      variant={contextFilter === layer ? 'default' : 'outline'}
                      className="h-7 px-2 text-xs"
                      onClick={() => setContextFilter(layer)}
                    >
                      {layer === 'all' ? '全部' : layer === 'must_share' ? '必须共享' : layer === 'subscribable' ? '可订阅' : '隔离(仅本人)'}
                    </Button>
                  ))}
                </div>
              </div>
              <div className="space-y-2.5">
                {snapshot.contexts
                  .filter((c) => contextFilter === 'all' || c.layer === contextFilter)
                  .map((c) => (
                    <div key={c.id} className="rounded-lg border bg-card p-4 space-y-1.5 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="font-medium text-sm flex flex-wrap items-center gap-2">
                          {c.title}
                          <Badge variant={c.layer === 'must_share' ? 'default' : c.layer === 'isolated' ? 'destructive' : 'secondary'}>
                            {c.layer === 'must_share' ? '必须共享' : c.layer === 'subscribable' ? '可订阅' : '隔离'}
                          </Badge>
                        </div>
                        <span className="text-muted-foreground">
                          来源角色：{c.owner_role} {c.source_ref ? `· ${c.source_ref}` : ''}
                        </span>
                      </div>
                      {c.conclusion && <p className="text-foreground/90">结论：{c.conclusion}</p>}
                      {c.applicability && <p className="text-muted-foreground">适用范围：{c.applicability}</p>}
                      {c.constraints.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {c.constraints.map((k, i) => (
                            <Badge key={i} variant="outline" className="text-[10px]">{k}</Badge>
                          ))}
                        </div>
                      )}
                      {c.raw_content && (
                        <div className="mt-1.5 rounded border border-destructive/30 bg-destructive/5 p-2 text-[11px]">
                          <span className="font-medium text-destructive">隔离原件（仅本人可见）：</span>
                          {c.raw_content}
                        </div>
                      )}
                    </div>
                  ))}
              </div>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
