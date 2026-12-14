# -*- coding: utf-8 -*-
"""
RQ1 & RQ2 Core Collaboration Engine.

Deterministic logic (rules, sensitivity guard, dependency graph traversal,
dependency-driven S1 context routing, compound change aggregation,
idempotent confirmation & baseline freeze, conflict hold/resume,
anti-spam coordinator cooldown, and native OpenAgents EventRecord dispatch).
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections import deque
from datetime import timedelta
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Channel, EventRecord, WorkspaceMember, _now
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

# Cooldown window (seconds) to prevent spamming the coordinator with back-to-back triggers.
COORDINATOR_COOLDOWN_SECONDS = 75


def should_wake_coordinator_on_context(
    db: Session,
    workspace_id: str,
    new_ctx: RqContext,
) -> tuple[bool, str]:
    """Principled S3/S4 Coordinator wake policy: batch cross-role contexts instead of firing on every single publish.

    Wakes Coordinator once >=2 distinct specialist roles have published/updated `must_share`
    contexts since Coordinator's last trigger or reply, ensuring implicit cross-role plan/artifact
    conflicts are always inspected without waking Coordinator on every isolated single-role update.
    """
    if new_ctx.layer != "must_share":
        return False, ""

    coord = find_coordinator_agent(db, workspace_id)
    if not coord:
        return False, ""

    # Find timestamp of Coordinator's last trigger or last actual reply in this workspace.
    last_ev = db.execute(
        select(EventRecord)
        .where(
            EventRecord.network_id == str(workspace_id),
            EventRecord.source.in_(["system:rq-coordinator-trigger", f"openagents:{coord}"]),
        )
        .order_by(EventRecord.timestamp.desc())
        .limit(1)
    ).scalar_one_or_none()

    last_ms = int(last_ev.timestamp or 0) if last_ev is not None else 0

    # Collect distinct roles with must_share contexts created/updated after Coordinator's last activity.
    ctxs = db.execute(
        select(RqContext).where(
            RqContext.workspace_id == str(workspace_id),
            RqContext.layer == "must_share",
            RqContext.sensitivity_check == "passed",
        )
    ).scalars().all()

    fresh_roles: set[str] = set()
    for c in ctxs:
        ts_dt = c.updated_at or c.created_at
        ts_ms = int(ts_dt.timestamp() * 1000) if ts_dt is not None else 0
        if c.id == new_ctx.id or ts_ms > last_ms:
            if c.owner_role:
                fresh_roles.add(c.owner_role)

    if len(fresh_roles) >= 2:
        role_list = "、".join(sorted(fresh_roles))
        return True, f"跨角色批聚合巡检（{len(fresh_roles)} 个角色已更新共享摘要：{role_list}）"
    return False, ""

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
    force: bool = False,
) -> Optional[str]:
    """Wake the concurrent Coordinator Agent with anti-spam cooldown & unconsumed-trigger dedup."""
    coord = find_coordinator_agent(db, workspace_id)
    if not coord:
        return None

    if not force:
        now_ms = int(time.time() * 1000)
        last_trigger = db.execute(
            select(EventRecord)
            .where(
                EventRecord.network_id == str(workspace_id),
                EventRecord.source == "system:rq-coordinator-trigger",
            )
            .order_by(EventRecord.timestamp.desc())
            .limit(1)
        ).scalar_one_or_none()
        if last_trigger is not None:
            age_sec = (now_ms - int(last_trigger.timestamp or 0)) / 1000.0
            if age_sec < COORDINATOR_COOLDOWN_SECONDS:
                # Check whether coordinator already replied after last_trigger.
                coord_replied = db.execute(
                    select(EventRecord.id)
                    .where(
                        EventRecord.network_id == str(workspace_id),
                        EventRecord.source == f"openagents:{coord}",
                        EventRecord.timestamp > last_trigger.timestamp,
                    )
                    .limit(1)
                ).scalar_one_or_none()
                if coord_replied is None:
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
# Auto-Dependency Inference (helps weaker models keep dependency graph fresh)
# ---------------------------------------------------------------------------

def auto_infer_cowrite_dependencies(db: Session, workspace_id: str, task: RqTask) -> list[RqDependency]:
    """Automatically link tasks sharing the same expected_artifact as cowrite dependencies."""
    art = (task.expected_artifact or "").strip().lower()
    if not art:
        return []
    peers = db.execute(
        select(RqTask).where(RqTask.workspace_id == workspace_id, RqTask.id != task.id)
    ).scalars().all()
    created: list[RqDependency] = []
    for peer in peers:
        if (peer.expected_artifact or "").strip().lower() != art:
            continue
        exists = db.execute(
            select(RqDependency).where(
                RqDependency.workspace_id == workspace_id,
                RqDependency.kind == "cowrite",
                (
                    ((RqDependency.upstream_task_id == task.id) & (RqDependency.downstream_task_id == peer.id))
                    | ((RqDependency.upstream_task_id == peer.id) & (RqDependency.downstream_task_id == task.id))
                ),
            ).limit(1)
        ).scalar_one_or_none()
        if not exists:
            dep = RqDependency(
                workspace_id=workspace_id,
                upstream_task_id=peer.id,
                downstream_task_id=task.id,
                kind="cowrite",
                description=f"共同读写交付物：{task.expected_artifact}",
                created_by="system:auto-dep",
            )
            db.add(dep)
            created.append(dep)
    if created:
        db.flush()
    return created


# ---------------------------------------------------------------------------
# RQ1 S1: Sensitivity Boundary Check, Dependency-Driven Context Routing & Filtering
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

    for pat in DEFAULT_SENSITIVE_PATTERNS:
        m = pat.search(combined)
        if m:
            return False, f"检测到敏感边界标记或受限模式：{m.group(0)}"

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


def resolve_context_recipients(
    db: Session,
    workspace_id: str,
    *,
    owner_role: str,
    allowed_roles: list[str],
) -> dict[str, Any]:
    """Route S1 must_share context using the task dependency graph (direct / indirect / unaffected)."""
    tasks = db.execute(
        select(RqTask).where(RqTask.workspace_id == workspace_id)
    ).scalars().all()
    deps = db.execute(
        select(RqDependency).where(RqDependency.workspace_id == workspace_id)
    ).scalars().all()

    task_by_id = {t.id: t for t in tasks}
    role_to_agent = {t.owner_role: t.agent_name for t in tasks if t.owner_role and t.agent_name}
    peer_roles = sorted({t.owner_role for t in tasks if t.owner_role and t.owner_role != owner_role})
    allowed_set = set(allowed_roles) if allowed_roles else set(peer_roles)

    seed_ids = {t.id for t in tasks if t.owner_role == owner_role}
    direct_roles: set[str] = set()
    indirect_roles: set[str] = set()
    matched_deps: list[str] = []

    if seed_ids and deps:
        adj: dict[str, list[tuple[str, str, str]]] = {}
        for d in deps:
            adj.setdefault(d.upstream_task_id, []).append((d.downstream_task_id, d.kind, d.id))
            adj.setdefault(d.downstream_task_id, []).append((d.upstream_task_id, d.kind, d.id))

        visited: dict[str, int] = {sid: 0 for sid in seed_ids}
        queue: deque[tuple[str, int]] = deque((sid, 0) for sid in seed_ids)
        while queue:
            curr, dist = queue.popleft()
            for nxt, kind, dep_id in adj.get(curr, []):
                if nxt not in visited and nxt in task_by_id:
                    ndist = dist + 1
                    visited[nxt] = ndist
                    role = task_by_id[nxt].owner_role
                    if role and role != owner_role:
                        matched_deps.append(dep_id)
                        if ndist == 1:
                            direct_roles.add(role)
                        else:
                            indirect_roles.add(role)
                    queue.append((nxt, ndist))

    # Also include roles sharing the same expected_artifact as direct cowrite dependents.
    owner_arts = {(t.expected_artifact or "").strip().lower() for t in tasks if t.owner_role == owner_role and t.expected_artifact}
    if owner_arts:
        for t in tasks:
            if t.owner_role != owner_role and (t.expected_artifact or "").strip().lower() in owner_arts:
                direct_roles.add(t.owner_role)

    if direct_roles or indirect_roles:
        routed_by = "dependency_graph"
        direct_roles = direct_roles & allowed_set
        indirect_roles = (indirect_roles & allowed_set) - direct_roles
    else:
        # Cold-start fallback when no dependency edges have been registered yet.
        routed_by = "allowed_roles_fallback"
        direct_roles = set(peer_roles) & allowed_set
        indirect_roles = set()

    unaffected_roles = [r for r in peer_roles if r not in direct_roles and r not in indirect_roles]
    return {
        "routed_by": routed_by,
        "direct_roles": sorted(direct_roles),
        "indirect_roles": sorted(indirect_roles),
        "unaffected_roles": sorted(unaffected_roles),
        "direct_agents": [role_to_agent[r] for r in sorted(direct_roles) if role_to_agent.get(r)],
        "role_to_agent": role_to_agent,
        "matched_dependency_ids": sorted(set(matched_deps)),
    }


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
# RQ1 S2: Dependency-Based Impact Routing, Compound Aggregation & Idempotent Freeze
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

    if proposed_by in all_roles:
        direct_roles.add(proposed_by)

    if change_type == "core_goal":
        direct_roles.update(all_roles)
    else:
        seed_ids: set[str] = set()
        if source_task_id and source_task_id in task_by_id:
            seed_ids.add(source_task_id)
        else:
            for t in tasks:
                if t.owner_role == proposed_by:
                    seed_ids.add(t.id)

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

        if source_task_id and source_task_id in task_by_id:
            src_art = task_by_id[source_task_id].expected_artifact
            if src_art:
                for t in tasks:
                    if t.expected_artifact == src_art:
                        direct_roles.add(t.owner_role)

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
    """Create targeted notifications (immediate / digest / suppressed) and push ONLY direct non-proposer peers."""
    tasks = db.execute(
        select(RqTask).where(RqTask.workspace_id == workspace_id)
    ).scalars().all()
    role_to_agent: dict[str, Optional[str]] = {}
    for t in tasks:
        if t.owner_role and t.agent_name:
            role_to_agent[t.owner_role] = t.agent_name

    affected = change.affected_map or {}
    created: list[RqNotification] = []
    human_note = "（重大变更：需对应人类成员在页面显式确认后方可冻结生效）" if change.require_human else "（授权范围内可由角色 Agent 调用 `rq confirm-change` 确认）"

    for level, urgency in (("direct", "immediate"), ("indirect", "digest"), ("unaffected", "suppressed")):
        for role in affected.get(level, []):
            agent_name = role_to_agent.get(role)
            ev_id = None
            if level == "direct":
                already_confirmed = (change.confirmations or {}).get(role, {}).get("decision") == "agree"
                mention = f"@{agent_name} " if agent_name else ""
                body = (
                    f"{mention}[RQ1 立即通知 | 变更待确认 #{change.id[:8]}]\n"
                    f"标题：{change.title}（类型：{change.change_type}，提出方：{change.proposed_by}）\n"
                    f"影响说明：{change.summary}\n"
                    f"受影响方：{', '.join(affected.get('direct', []))}；必确认方：{', '.join(change.required_confirmers or [])}\n"
                    f"提示：请暂缓基于旧前提的最终提交。{human_note}"
                )
                # Do not wake the proposer who already confirmed, and do not wake agents if waiting purely for human click.
                if agent_name and not already_confirmed:
                    targets = ["__no_response__"] if change.require_human else [agent_name]
                    ev_id = push_channel_event(
                        db,
                        workspace_id,
                        source="system:rq-notification",
                        content=body,
                        target_agents=targets,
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
    """Idempotently freeze a new baseline version ONCE when all required confirmers agree."""
    # Hard idempotency guard: NEVER freeze the same change twice!
    if change.status == "confirmed" or change.effective_version is not None:
        return db.execute(
            select(RqBaselineVersion).where(
                RqBaselineVersion.workspace_id == workspace_id,
                RqBaselineVersion.change_id == change.id,
            ).limit(1)
        ).scalar_one_or_none()

    required = list(change.required_confirmers or [])
    confirmations = dict(change.confirmations or {})

    if not required:
        return None
    for role in required:
        rec = confirmations.get(role)
        if not rec or rec.get("decision") != "agree":
            return None

    max_ver = db.execute(
        select(func.max(RqBaselineVersion.version_no)).where(RqBaselineVersion.workspace_id == workspace_id)
    ).scalar() or 0
    next_ver = int(max_ver) + 1

    change.status = "confirmed"
    change.effective_version = next_ver
    change.confirmed_at = _now()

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
                f"请各方统一按基准版本 v{next_ver} 推进后续协作（无需重复回复确认）。"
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
    wake_peers: bool = False,
    wake_single_peer: bool = False,
) -> Optional[str]:
    """Emit a targeted cross-role confirmation record in the shared channel without ping-pong storms."""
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
    detail = f"\n意见说明：{comment}" if comment else ""

    if wake_peers:
        targets = list(peer_agents)
        mentions = " ".join(f"@{a}" for a in targets)
        header = f"{mentions} [{tag} | {sender_role} 已{decision_cn}]"
        footer = "（请相关方据此协商处理。）"
    elif wake_single_peer:
        targets = [peer_agents[0]]
        header = f"@{targets[0]} [{tag} | {sender_role} 已{decision_cn}·全员闭环]"
        footer = "（所有相关方已确认闭环，请静默核对最终交付物，无需再 @ 其他角色。）"
    else:
        # Silent cross-role record in #collab: peers observe it in RECENT THREAD MESSAGES on their next turn
        # without being woken up solely to send "收到/已知悉" chatter.
        targets = ["__no_response__"]
        header = f"[{tag} | {sender_role} 已{decision_cn}]"
        footer = "（静默确认留痕，无需回复寒暄。）"

    content = f"{header}\n事项：{title}{detail}\n{footer}"
    return push_channel_event(
        db,
        workspace_id,
        source=source,
        content=content,
        target_agents=targets,
        channel_name=channel_name,
        extra_metadata={
            "rq_sync_kind": tag,
            "rq_decision": decision,
            "rq_peer_agents": peer_agents,
            **(extra_metadata or {}),
        },
    )


# ---------------------------------------------------------------------------
# RQ2 Conflict Hold / Suspend & Human Ruling Resume (Stops Circular Chatter!)
# ---------------------------------------------------------------------------

def hold_tasks_for_conflict(
    db: Session,
    workspace_id: str,
    conflict: RqConflict,
    reason: str,
    channel_name: Optional[str] = None,
) -> list[str]:
    """Suspend tasks involved in an escalated conflict awaiting human ruling; do NOT wake agents."""
    tasks = db.execute(select(RqTask).where(RqTask.workspace_id == workspace_id)).scalars().all()
    held_roles: list[str] = []
    for t in tasks:
        if t.owner_role in (conflict.involved_roles or []):
            t.status = "blocked"
            t.hold_reason = reason
            t.held_by_id = conflict.id
            t.updated_at = _now()
            held_roles.append(t.owner_role)
    db.flush()

    # Post ONE silent notice for human visibility without waking the suspended agents.
    push_channel_event(
        db,
        workspace_id,
        source="system:rq-conflict-hold",
        content=(
            f"[RQ2 冲突升级待用户裁决 · 相关动作已挂起 | #{conflict.id[:8]}]\n"
            f"冲突：{conflict.title}\n"
            f"挂起角色：{', '.join(held_roles) or ', '.join(conflict.involved_roles or [])}\n"
            f"原因：{reason}\n"
            "涉事 Agent 已暂停依赖该决定的动作，请在「协调事项」页面输入或确认最终裁决，生效后系统将自动恢复执行。"
        ),
        target_agents=["__no_response__"],
        channel_name=channel_name,
        extra_metadata={"rq_conflict_id": conflict.id, "rq_hold": True},
    )
    return held_roles


def release_tasks_for_conflict(
    db: Session,
    workspace_id: str,
    conflict: RqConflict,
    ruling_summary: str,
    decided_by: str,
    channel_name: Optional[str] = None,
) -> list[str]:
    """Unblock tasks suspended by a conflict once the human ruling takes effect and wake involved agents."""
    tasks = db.execute(select(RqTask).where(RqTask.workspace_id == workspace_id)).scalars().all()
    resumed_agents: list[str] = []
    for t in tasks:
        if t.held_by_id == conflict.id or (t.status == "blocked" and t.owner_role in (conflict.involved_roles or [])):
            t.status = "in_progress"
            t.hold_reason = None
            t.held_by_id = None
            t.updated_at = _now()
            if t.agent_name:
                resumed_agents.append(t.agent_name)
    db.flush()

    if resumed_agents:
        mentions = " ".join(f"@{a}" for a in dict.fromkeys(resumed_agents))
        push_channel_event(
            db,
            workspace_id,
            source="system:rq-conflict-ruling",
            content=(
                f"{mentions} [RQ2 用户裁决已生效 · 恢复执行 | #{conflict.id[:8]}]\n"
                f"冲突：{conflict.title}\n"
                f"裁决人：{decided_by}\n"
                f"最终裁决：{ruling_summary}\n"
                "挂起已解除，请涉事角色严格按上述最终裁决继续执行后续调整。"
            ),
            target_agents=resumed_agents,
            channel_name=channel_name,
            extra_metadata={"rq_conflict_id": conflict.id, "rq_resumed": True},
        )
    return resumed_agents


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
