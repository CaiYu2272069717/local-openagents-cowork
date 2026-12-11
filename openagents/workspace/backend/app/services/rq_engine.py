# -*- coding: utf-8 -*-
"""
RQ1 & RQ2 Core Collaboration Engine.

Deterministic logic (rules, sensitivity guard, dependency graph traversal,
compound change aggregation, confirmation state machine, CAS version checks,
and native OpenAgents EventRecord dispatch) lives here.
Semantic reasoning (conflict detection, negotiation, rework scoping) is
performed by the concurrent Coordinator Agent & Specialist Agents via LLM.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Channel, EventRecord, Workspace, WorkspaceMember, _now
from app.models_rq import (
    RqBaselineVersion,
    RqChange,
    RqConflict,
    RqContext,
    RqDependency,
    RqNotification,
    RqReworkPlan,
    RqTask,
)

# Default sensitive patterns blocked from entering shared (must_share / subscribable) layers.
DEFAULT_SENSITIVE_PATTERNS = (
    re.compile(r"\bPRIVATE_ONLY\b", re.IGNORECASE),
    re.compile(r"\bDO_NOT_SHARE\b", re.IGNORECASE),
    re.compile(r"严禁外泄|绝密底表|未公开底价|内部报价明细|个人身份证号|银行卡号"),
    # Chinese 18-digit resident ID pattern
    re.compile(r"\b[1-9]\d{5}(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b"),
)

# Debounce window (seconds) for aggregating compound changes in the same workspace.
COMPOUND_WINDOW_SECONDS = 30

# Map RQ2 S5 impact level -> recommended rework strategy.
IMPACT_TO_STRATEGY = {
    "unaffected": "keep",
    "not_started": "update_input",
    "in_progress": "adjust_plan",
    "partial_invalid": "local_patch",
    "core_invalid": "replan",
}


# ---------------------------------------------------------------------------
# Helpers: Channel resolution & native OpenAgents message dispatch
# ---------------------------------------------------------------------------

def resolve_shared_channel(db: Session, workspace_id: str, preferred: Optional[str] = None) -> str:
    """Pick an active workspace channel (preferring the requested or main shared channel)."""
    if preferred:
        return preferred
    ch = db.execute(
        select(Channel)
        .where(Channel.workspace_id == workspace_id, Channel.status == "active")
        .order_by(Channel.created_at.asc())
        .limit(1)
    ).scalar_one_or_none()
    if ch:
        return ch.name
    # Create a default channel if none exists yet.
    name = "session-main"
    db.add(Channel(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        name=name,
        title="协作主频道",
        status="active",
        last_event_at=int(time.time() * 1000),
    ))
    db.flush()
    return name


def find_coordinator_agent(db: Session, workspace_id: str) -> Optional[str]:
    """Find a connected/registered coordinator agent in the workspace, if any."""
    members = db.execute(
        select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
    ).scalars().all()
    for m in members:
        name = (m.agent_name or "").lower()
        if "coordinator" in name or "coord" in name:
            return m.agent_name
    return None


def push_channel_event(
    db: Session,
    workspace_id: str,
    *,
    source: str,
    content: str,
    target_agents: list[str],
    channel_name: Optional[str] = None,
    extra_payload: Optional[dict[str, Any]] = None,
    extra_metadata: Optional[dict[str, Any]] = None,
) -> Optional[str]:
    """Post a standard OpenAgents EventRecord so native agent-connector wakes ONLY target_agents."""
    if not target_agents:
        return None
    ch_name = resolve_shared_channel(db, workspace_id, preferred=channel_name)
    now_ms = int(time.time() * 1000)
    ev_id = str(uuid.uuid4())
    payload = {
        "content": content,
        "message_type": "chat",
        **(extra_payload or {}),
    }
    metadata = {
        "target_agents": list(dict.fromkeys(target_agents)),
        **(extra_metadata or {}),
    }
    ev = EventRecord(
        id=ev_id,
        network_id=str(workspace_id),
        type="workspace.message.posted",
        source=source,
        target=f"channel/{ch_name}",
        visibility="channel",
        payload=payload,
        metadata_=metadata,
        timestamp=now_ms,
    )
    db.add(ev)
    ch = db.execute(
        select(Channel).where(Channel.workspace_id == workspace_id, Channel.name == ch_name)
    ).scalar_one_or_none()
    if ch is not None:
        ch.last_event_at = now_ms
    db.flush()

    # Notify live SSE subscribers and invalidate poll cache (best-effort, non-blocking).
    try:
        from app.routers.events import _invalidate_poll_cache
        from app import cache

        _invalidate_poll_cache(str(workspace_id), "workspace.message.posted")
        snapshot = {
            "id": ev_id,
            "type": ev.type,
            "source": ev.source,
            "target": ev.target,
            "payload": ev.payload,
            "metadata": ev.metadata_,
            "timestamp": ev.timestamp,
        }
        cache.publish_event(f"ws:{workspace_id}:events", json.dumps(snapshot, default=str).encode())
    except Exception:
        pass
    return ev_id


def ping_coordinator(
    db: Session,
    workspace_id: str,
    *,
    trigger_kind: str,
    summary: str,
    channel_name: Optional[str] = None,
) -> Optional[str]:
    """Wake the concurrent Coordinator Agent (if present) when plans/contexts/changes update."""
    coord = find_coordinator_agent(db, workspace_id)
    if not coord:
        return None
    content = (
        f"@{coord} [RQ2 协调触发 | {trigger_kind}]\n"
        f"{summary}\n"
        "请调用 `rq snapshot` 检查当前任务池、依赖关系与共享摘要，判断是否存在计划/成果冲突或局部返工需求。"
    )
    return push_channel_event(
        db,
        workspace_id,
        source="system:rq-coordinator-trigger",
        content=content,
        target_agents=[coord],
        channel_name=channel_name,
        extra_metadata={"rq_trigger_kind": trigger_kind},
    )


# ---------------------------------------------------------------------------
# RQ1 S1: Sensitivity Boundary Check & Context Filtering
# ---------------------------------------------------------------------------

def check_sensitivity(
    db: Session,
    workspace_id: str,
    text_parts: list[str],
) -> tuple[bool, Optional[str]]:
    """Verify a shareable summary does not leak isolated sensitive markers or raw secrets."""
    combined = "\n".join(p for p in text_parts if p)
    if not combined.strip():
        return True, None

    # 1. Check built-in sensitive patterns.
    for pat in DEFAULT_SENSITIVE_PATTERNS:
        m = pat.search(combined)
        if m:
            return False, f"检测到敏感边界标记或受限模式：{m.group(0)}"

    # 2. Check custom sensitive markers registered on isolated contexts in this workspace.
    isolated_rows = db.execute(
        select(RqContext).where(
            RqContext.workspace_id == workspace_id,
            RqContext.layer == "isolated",
        )
    ).scalars().all()
    for row in isolated_rows:
        for marker in (row.sensitive_markers or []):
            if isinstance(marker, str) and len(marker.strip()) >= 3:
                if marker.strip() in combined:
                    return False, f"检测到与隔离资料 [{row.title}] 冲突的敏感标记：{marker.strip()}"
    return True, None


def serialize_context(row: RqContext, viewer_role: Optional[str]) -> dict[str, Any]:
    """Serialize context entry with strict isolated-layer enforcement."""
    is_owner = bool(viewer_role and viewer_role == row.owner_role)
    data = {
        "id": row.id,
        "workspace_id": str(row.workspace_id),
        "layer": row.layer,
        "title": row.title,
        "owner_role": row.owner_role,
        "owner_agent": row.owner_agent,
        "allowed_roles": row.allowed_roles or [],
        "conclusion": row.conclusion or "",
        "applicability": row.applicability or "",
        "constraints": row.constraints or [],
        "source_ref": row.source_ref,
        "sensitivity_check": row.sensitivity_check,
        "sensitivity_notes": row.sensitivity_notes,
        "version": row.version,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if row.layer == "isolated" and is_owner:
        data["raw_content"] = row.raw_content
        data["sensitive_markers"] = row.sensitive_markers or []
    return data


def is_context_visible(row: RqContext, viewer_role: Optional[str]) -> bool:
    """Enforce S1 three-layer visibility rules."""
    if row.layer == "isolated":
        # Strictly owner-only; coordinator & other roles NEVER see isolated items.
        return bool(viewer_role and viewer_role == row.owner_role)
    if row.sensitivity_check == "blocked":
        return bool(viewer_role and viewer_role == row.owner_role)
    allowed = row.allowed_roles or []
    if not allowed:
        return True
    if not viewer_role:
        return True
    if viewer_role == row.owner_role or viewer_role == "coordinator":
        return True
    return viewer_role in allowed


# ---------------------------------------------------------------------------
# RQ1 S2: Dependency-Based Impact Routing & Compound Change Aggregation
# ---------------------------------------------------------------------------

def compute_impact_routing(
    db: Session,
    workspace_id: str,
    *,
    source_task_id: Optional[str],
    proposed_by: str,
    change_type: str,
    explicit_direct_roles: Optional[list[str]] = None,
    explicit_indirect_roles: Optional[list[str]] = None,
) -> dict[str, list[str]]:
    """Expand task dependency graph into {direct, indirect, unaffected} roles."""
    tasks = db.execute(
        select(RqTask).where(RqTask.workspace_id == workspace_id)
    ).scalars().all()
    deps = db.execute(
        select(RqDependency).where(RqDependency.workspace_id == workspace_id)
    ).scalars().all()

    task_by_id = {t.id: t for t in tasks}
    all_roles = sorted({t.owner_role for t in tasks if t.owner_role})

    direct_roles: set[str] = set(explicit_direct_roles or [])
    indirect_roles: set[str] = set(explicit_indirect_roles or [])

    # Always include the proposer if they own a task.
    if proposed_by in all_roles:
        direct_roles.add(proposed_by)

    # Global core_goal changes directly affect all task owners.
    if change_type == "core_goal":
        direct_roles.update(all_roles)
    else:
        # Find seed task IDs from source_task_id or proposed_by.
        seed_ids: set[str] = set()
        if source_task_id and source_task_id in task_by_id:
            seed_ids.add(source_task_id)
        else:
            for t in tasks:
                if t.owner_role == proposed_by:
                    seed_ids.add(t.id)

        # Build adjacency (directed + cowrite bidirectional) with hop distance.
        # Hop 1 (direct upstream/downstream/cowrite) -> direct; Hop >= 2 -> indirect.
        adj: dict[str, list[tuple[str, str]]] = {}
        for d in deps:
            adj.setdefault(d.upstream_task_id, []).append((d.downstream_task_id, d.kind))
            adj.setdefault(d.downstream_task_id, []).append((d.upstream_task_id, d.kind))

        visited: dict[str, int] = {sid: 0 for sid in seed_ids}
        queue: deque[tuple[str, int]] = deque((sid, 0) for sid in seed_ids)
        while queue:
            curr, dist = queue.popleft()
            for nxt, kind in adj.get(curr, []):
                if nxt not in visited and nxt in task_by_id:
                    ndist = dist + 1
                    visited[nxt] = ndist
                    role = task_by_id[nxt].owner_role
                    if ndist == 1 or kind == "cowrite":
                        direct_roles.add(role)
                    else:
                        indirect_roles.add(role)
                    queue.append((nxt, ndist))

        # Deadline or review_requirement changes without explicit graph edges still
        # affect roles that share the same expected_artifact.
        if source_task_id and source_task_id in task_by_id:
            src_art = task_by_id[source_task_id].expected_artifact
            if src_art:
                for t in tasks:
                    if t.expected_artifact == src_art:
                        direct_roles.add(t.owner_role)

    # Ensure disjoint sets: direct > indirect > unaffected.
    indirect_roles -= direct_roles
    unaffected_roles = [r for r in all_roles if r not in direct_roles and r not in indirect_roles]

    return {
        "direct": sorted(direct_roles),
        "indirect": sorted(indirect_roles),
        "unaffected": sorted(unaffected_roles),
    }


def find_aggregatable_change(db: Session, workspace_id: str) -> Optional[RqChange]:
    """Find a recent pending change within the compound debounce window."""
    cutoff = _now() - timedelta(seconds=COMPOUND_WINDOW_SECONDS)
    return db.execute(
        select(RqChange)
        .where(
            RqChange.workspace_id == workspace_id,
            RqChange.status == "pending_confirmation",
            RqChange.created_at >= cutoff,
        )
        .order_by(RqChange.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def dispatch_change_notifications(
    db: Session,
    workspace_id: str,
    change: RqChange,
    channel_name: Optional[str] = None,
) -> list[RqNotification]:
    """Create targeted notifications (immediate / digest / suppressed) and push ONLY direct ones."""
    tasks = db.execute(
        select(RqTask).where(RqTask.workspace_id == workspace_id)
    ).scalars().all()
    role_to_agent: dict[str, Optional[str]] = {}
    for t in tasks:
        if t.owner_role and t.agent_name:
            role_to_agent[t.owner_role] = t.agent_name

    affected = change.affected_map or {}
    created: list[RqNotification] = []

    for level, urgency in (("direct", "immediate"), ("indirect", "digest"), ("unaffected", "suppressed")):
        for role in affected.get(level, []):
            agent_name = role_to_agent.get(role)
            ev_id = None
            if level == "direct":
                mention = f"@{agent_name} " if agent_name else ""
                body = (
                    f"{mention}[RQ1 立即通知 | 变更待确认 #{change.id[:8]}]\n"
                    f"标题：{change.title}（类型：{change.change_type}，提出方：{change.proposed_by}）\n"
                    f"影响说明：{change.summary}\n"
                    f"受影响方：{', '.join(affected.get('direct', []))}；必确认方：{', '.join(change.required_confirmers or [])}\n"
                    "提示：请暂缓基于旧前提的最终提交，核对影响后调用 `rq confirm` 明确同意或提出异议。"
                )
                if agent_name:
                    ev_id = push_channel_event(
                        db,
                        workspace_id,
                        source="system:rq-notification",
                        content=body,
                        target_agents=[agent_name],
                        channel_name=channel_name,
                        extra_metadata={"rq_change_id": change.id, "rq_impact_level": "direct"},
                    )
            elif level == "indirect":
                body = f"[RQ1 阶段摘要] 变更「{change.title}」对角色 {role} 存在间接影响：{change.summary}（不中断当前步骤，阶段汇总时参考）"
            else:
                body = f"[RQ1 已抑制无关通知] 变更「{change.title}」与角色 {role} 无依赖关系，未发送打扰消息。"

            notif = RqNotification(
                workspace_id=workspace_id,
                change_id=change.id,
                target_role=role,
                target_agent=agent_name,
                impact_level=level,
                urgency=urgency,
                title=f"{'【立即确认】' if level == 'direct' else '【阶段摘要】' if level == 'indirect' else '【已抑制】'}{change.title}",
                content=body,
                channel_event_id=ev_id,
            )
            db.add(notif)
            created.append(notif)

    db.flush()
    return created


def try_freeze_baseline_version(
    db: Session,
    workspace_id: str,
    change: RqChange,
    channel_name: Optional[str] = None,
) -> Optional[RqBaselineVersion]:
    """If all required confirmers agreed, freeze a new baseline version and notify direct roles."""
    required = list(change.required_confirmers or [])
    confirmations = dict(change.confirmations or {})

    if not required:
        return None
    for role in required:
        rec = confirmations.get(role)
        if not rec or rec.get("decision") != "agree":
            return None

    # All required confirmers agreed -> assign next version_no.
    max_ver = db.execute(
        select(func.max(RqBaselineVersion.version_no)).where(RqBaselineVersion.workspace_id == workspace_id)
    ).scalar() or 0
    next_ver = int(max_ver) + 1

    change.status = "confirmed"
    change.effective_version = next_ver
    change.confirmed_at = _now()

    # Capture compact baseline snapshot.
    tasks = db.execute(select(RqTask).where(RqTask.workspace_id == workspace_id)).scalars().all()
    must_share = db.execute(
        select(RqContext).where(
            RqContext.workspace_id == workspace_id,
            RqContext.layer == "must_share",
            RqContext.sensitivity_check == "passed",
        )
    ).scalars().all()

    bv = RqBaselineVersion(
        workspace_id=workspace_id,
        version_no=next_ver,
        change_id=change.id,
        summary=f"v{next_ver}: {change.title} — {change.summary}",
        snapshot={
            "change_title": change.title,
            "change_type": change.change_type,
            "details": change.details or {},
            "deadlines": {t.owner_role: t.deadline for t in tasks if t.deadline},
            "must_share_titles": [c.title for c in must_share],
        },
        confirmed_by=required,
    )
    db.add(bv)
    db.flush()

    # Notify direct agents that the new baseline version is now frozen and effective.
    role_to_agent = {t.owner_role: t.agent_name for t in tasks if t.owner_role and t.agent_name}
    direct_agents = [role_to_agent[r] for r in (change.affected_map or {}).get("direct", []) if role_to_agent.get(r)]
    if direct_agents:
        mentions = " ".join(f"@{a}" for a in direct_agents)
        push_channel_event(
            db,
            workspace_id,
            source="system:rq-baseline",
            content=(
                f"{mentions} [RQ1 基准版本已冻结 v{next_ver}]\n"
                f"变更「{change.title}」已获全部必确认方（{', '.join(required)}）确认生效。\n"
                f"请各方统一按基准版本 v{next_ver} 推进后续协作。"
            ),
            target_agents=direct_agents,
            channel_name=channel_name,
            extra_metadata={"rq_baseline_version": next_ver, "rq_change_id": change.id},
        )
    return bv


def broadcast_confirmation_sync(
    db: Session,
    workspace_id: str,
    *,
    sender_role: str,
    sender_actor: str,
    peer_roles: list[str],
    tag: str,
    title: str,
    decision: str,
    comment: str = "",
    channel_name: Optional[str] = None,
    extra_metadata: Optional[dict[str, Any]] = None,
) -> Optional[str]:
    """Emit a targeted cross-role confirmation receipt message ONLY to involved/direct peer agents."""
    tasks = db.execute(select(RqTask).where(RqTask.workspace_id == workspace_id)).scalars().all()
    role_to_agent = {t.owner_role: t.agent_name for t in tasks if t.owner_role and t.agent_name}

    peer_agents = [
        role_to_agent[r]
        for r in dict.fromkeys(peer_roles)
        if r != sender_role and role_to_agent.get(r)
    ]
    if not peer_agents:
        return None

    sender_agent = role_to_agent.get(sender_role)
    if sender_agent:
        source = f"openagents:{sender_agent}"
    elif sender_actor and ":" in sender_actor:
        source = sender_actor
    elif sender_actor:
        source = f"openagents:{sender_actor}"
    else:
        source = f"role:{sender_role}"

    decision_cn = "同意" if decision == "agree" else "提出异议"
    mentions = " ".join(f"@{a}" for a in peer_agents)
    detail = f"\n意见说明：{comment}" if comment else ""
    content = (
        f"{mentions} [{tag} | {sender_role} 已{decision_cn}]\n"
        f"事项：{title}{detail}\n"
        "（跨角色确认同步回执：如无新增异议，请按已确认口径推进，无需重复寒暄回复。）"
    )
    return push_channel_event(
        db,
        workspace_id,
        source=source,
        content=content,
        target_agents=peer_agents,
        channel_name=channel_name,
        extra_metadata={"rq_sync_kind": tag, "rq_decision": decision, **(extra_metadata or {})},
    )


# ---------------------------------------------------------------------------
# Metrics Computation (RQ1 & RQ2 Quantitative Indicators)
# ---------------------------------------------------------------------------

def compute_workspace_metrics(db: Session, workspace_id: str) -> dict[str, Any]:
    """Compute real-time RQ1 (漏传/打扰/确认/隔离) and RQ2 (冲突/局部返工) metrics."""
    notifs = db.execute(
        select(RqNotification).where(RqNotification.workspace_id == workspace_id)
    ).scalars().all()
    changes = db.execute(
        select(RqChange).where(RqChange.workspace_id == workspace_id)
    ).scalars().all()
    contexts = db.execute(
        select(RqContext).where(RqContext.workspace_id == workspace_id)
    ).scalars().all()
    conflicts = db.execute(
        select(RqConflict).where(RqConflict.workspace_id == workspace_id)
    ).scalars().all()
    reworks = db.execute(
        select(RqReworkPlan).where(RqReworkPlan.workspace_id == workspace_id)
    ).scalars().all()

    direct_notifs = [n for n in notifs if n.impact_level == "direct"]
    direct_delivered = [n for n in direct_notifs if n.delivered_at is not None]
    non_direct = [n for n in notifs if n.impact_level in ("indirect", "unaffected")]
    non_direct_immediate = [n for n in non_direct if n.urgency == "immediate"]
    suppressed_count = sum(1 for n in notifs if n.urgency == "suppressed")

    confirmed_changes = [c for c in changes if c.status == "confirmed"]
    confirm_durations = [
        (c.confirmed_at - c.created_at).total_seconds()
        for c in confirmed_changes
        if c.confirmed_at and c.created_at
    ]

    isolated_count = sum(1 for c in contexts if c.layer == "isolated")
    blocked_leaks = sum(1 for c in contexts if c.sensitivity_check == "blocked")
    resolved_conflicts = [c for c in conflicts if c.status == "resolved"]
    local_patch_reworks = [r for r in reworks if r.strategy in ("keep", "update_input", "adjust_plan", "local_patch")]

    return {
        "rq1": {
            "total_notifications": len(notifs),
            "direct_notifications": len(direct_notifs),
            "direct_delivered": len(direct_delivered),
            "suppressed_unaffected": suppressed_count,
            "disturbance_rate": round(len(non_direct_immediate) / len(non_direct), 4) if non_direct else 0.0,
            "total_changes": len(changes),
            "confirmed_changes": len(confirmed_changes),
            "confirmation_closure_rate": round(len(confirmed_changes) / len(changes), 4) if changes else 0.0,
            "avg_confirmation_seconds": round(sum(confirm_durations) / len(confirm_durations), 2) if confirm_durations else None,
            "isolated_entries": isolated_count,
            "sensitivity_blocked_count": blocked_leaks,
        },
        "rq2": {
            "total_conflicts": len(conflicts),
            "resolved_conflicts": len(resolved_conflicts),
            "total_rework_plans": len(reworks),
            "localized_rework_plans": len(local_patch_reworks),
            "verified_reworks": sum(1 for r in reworks if r.status == "verified"),
        },
    }
