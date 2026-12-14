# -*- coding: utf-8 -*-
"""
RQ1 & RQ2 Collaboration REST API (`/v1/rq/*`).

Incremental extension on top of OpenAgents Workspace:
- Uses the exact same workspace authentication (`_resolve_workspace` + `_verify_workspace_access`).
- Bridges directly to OpenAgents native channels (`EventRecord`) so concurrent
  specialist Agents and the Coordinator Agent wake up naturally via `@mention`
  and `target_agents` without any serial runner or parallel auth universe.
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import _now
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
from app.response import ResponseCode, json_response, success_response
from app.routers.network import _resolve_workspace, _verify_workspace_access
from app.services import rq_engine as eng

router = APIRouter(prefix="/v1/rq", tags=["rq-collab"])


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------

def _ser_task(t: RqTask) -> dict[str, Any]:
    return {
        "id": t.id,
        "workspace_id": str(t.workspace_id),
        "task_key": t.task_key,
        "title": t.title,
        "owner_role": t.owner_role,
        "owner_email": t.owner_email,
        "agent_name": t.agent_name,
        "goal": t.goal or "",
        "deadline": t.deadline,
        "constraints": t.constraints or [],
        "expected_artifact": t.expected_artifact,
        "plan_summary": t.plan_summary or "",
        "status": t.status,
        "hold_reason": t.hold_reason,
        "held_by_id": t.held_by_id,
        "version": t.version,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def _ser_dep(d: RqDependency) -> dict[str, Any]:
    return {
        "id": d.id,
        "workspace_id": str(d.workspace_id),
        "upstream_task_id": d.upstream_task_id,
        "downstream_task_id": d.downstream_task_id,
        "kind": d.kind,
        "description": d.description or "",
        "created_by": d.created_by,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


def _ser_change(c: RqChange) -> dict[str, Any]:
    return {
        "id": c.id,
        "workspace_id": str(c.workspace_id),
        "title": c.title,
        "change_type": c.change_type,
        "summary": c.summary or "",
        "details": c.details or {},
        "proposed_by": c.proposed_by,
        "source_task_id": c.source_task_id,
        "urgency": c.urgency,
        "status": c.status,
        "required_confirmers": c.required_confirmers or [],
        "confirmations": c.confirmations or {},
        "affected_map": c.affected_map or {},
        "effective_version": c.effective_version,
        "require_human": bool(c.require_human),
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "confirmed_at": c.confirmed_at.isoformat() if c.confirmed_at else None,
    }


def _ser_baseline(b: RqBaselineVersion) -> dict[str, Any]:
    return {
        "id": b.id,
        "workspace_id": str(b.workspace_id),
        "version_no": b.version_no,
        "change_id": b.change_id,
        "summary": b.summary or "",
        "snapshot": b.snapshot or {},
        "confirmed_by": b.confirmed_by or [],
        "created_at": b.created_at.isoformat() if b.created_at else None,
    }


def _ser_notif(n: RqNotification) -> dict[str, Any]:
    return {
        "id": n.id,
        "workspace_id": str(n.workspace_id),
        "change_id": n.change_id,
        "conflict_id": n.conflict_id,
        "rework_id": n.rework_id,
        "target_role": n.target_role,
        "target_agent": n.target_agent,
        "impact_level": n.impact_level,
        "urgency": n.urgency,
        "title": n.title,
        "content": n.content or "",
        "channel_event_id": n.channel_event_id,
        "delivered_at": n.delivered_at.isoformat() if n.delivered_at else None,
        "acknowledged_at": n.acknowledged_at.isoformat() if n.acknowledged_at else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


def _ser_conflict(c: RqConflict) -> dict[str, Any]:
    return {
        "id": c.id,
        "workspace_id": str(c.workspace_id),
        "conflict_type": c.conflict_type,
        "title": c.title,
        "summary": c.summary or "",
        "involved_roles": c.involved_roles or [],
        "involved_task_ids": c.involved_task_ids or [],
        "evidence": c.evidence or [],
        "status": c.status,
        "positions": c.positions or {},
        "resolution_summary": c.resolution_summary,
        "proposed_by": c.proposed_by,
        "required_confirmers": c.required_confirmers or [],
        "confirmations": c.confirmations or {},
        "verification_summary": c.verification_summary,
        "detected_by": c.detected_by,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
    }


def _ser_rework(r: RqReworkPlan) -> dict[str, Any]:
    return {
        "id": r.id,
        "workspace_id": str(r.workspace_id),
        "trigger_type": r.trigger_type,
        "trigger_id": r.trigger_id,
        "task_id": r.task_id,
        "target_role": r.target_role,
        "target_agent": r.target_agent,
        "impact_level": r.impact_level,
        "strategy": r.strategy,
        "invalidated_parts": r.invalidated_parts or [],
        "preserved_parts": r.preserved_parts or [],
        "action_summary": r.action_summary or "",
        "status": r.status,
        "verification_notes": r.verification_notes,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _auth_workspace(db: Session, network: str, x_workspace_token: Optional[str], authorization: Optional[str]):
    ws = _resolve_workspace(db, network)
    if not ws:
        return None, json_response(ResponseCode.NOT_FOUND, "Network not found")
    if not _verify_workspace_access(ws, x_workspace_token, authorization):
        return None, json_response(ResponseCode.UNAUTHORIZED, "Invalid workspace credentials")
    return ws, None


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class TaskUpsertReq(BaseModel):
    network: str
    task_key: str
    title: str
    owner_role: str
    owner_email: Optional[str] = None
    agent_name: Optional[str] = None
    goal: str = ""
    deadline: Optional[str] = None
    constraints: list[str] = Field(default_factory=list)
    expected_artifact: Optional[str] = None
    plan_summary: str = ""
    status: str = "in_progress"
    expected_version: Optional[int] = None
    notify_coordinator: bool = False


class DependencyCreateReq(BaseModel):
    network: str
    upstream_task_id: str
    downstream_task_id: str
    kind: str = "data"  # data | temporal | cowrite | business_object
    description: str = ""
    created_by: Optional[str] = None


class ContextPublishReq(BaseModel):
    network: str
    layer: str = "must_share"  # must_share | subscribable | isolated
    title: str
    owner_role: str
    owner_agent: Optional[str] = None
    allowed_roles: list[str] = Field(default_factory=list)
    conclusion: str = ""
    applicability: str = ""
    constraints: list[str] = Field(default_factory=list)
    source_ref: Optional[str] = None
    raw_content: Optional[str] = None
    sensitive_markers: list[str] = Field(default_factory=list)
    notify_peers: bool = True
    notify_coordinator: bool = False


class ChangeProposeReq(BaseModel):
    network: str
    title: str
    change_type: str = "constraint"  # deadline | review_requirement | core_goal | constraint | artifact
    summary: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    proposed_by: str
    source_task_id: Optional[str] = None
    direct_roles: list[str] = Field(default_factory=list)
    indirect_roles: list[str] = Field(default_factory=list)
    required_confirmers: list[str] = Field(default_factory=list)
    require_human: bool = False
    aggregate_compound: bool = True
    channel_name: Optional[str] = None


class ConfirmReq(BaseModel):
    network: str
    role: str
    actor: str = ""
    actor_type: str = "agent"  # agent | human
    decision: str = "agree"    # agree | object
    comment: str = ""


class ReceiptReq(BaseModel):
    network: str
    kind: str = "delivered"    # delivered | acknowledged


class ConflictCreateReq(BaseModel):
    network: str
    conflict_type: str = "plan"  # plan | artifact
    title: str
    summary: str = ""
    involved_roles: list[str] = Field(default_factory=list)
    involved_task_ids: list[str] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    detected_by: str = "coordinator"
    channel_name: Optional[str] = None


class ConflictRespondReq(BaseModel):
    network: str
    role: str
    constraint: str = ""
    negotiable: str = ""
    cost: str = ""
    channel_name: Optional[str] = None


class ConflictProposeReq(BaseModel):
    network: str
    resolution_summary: str
    proposed_by: str = "coordinator"
    required_confirmers: list[str] = Field(default_factory=list)
    escalate_to_human: bool = False
    channel_name: Optional[str] = None


class ConflictHumanDecideReq(BaseModel):
    network: str
    decided_by: str
    ruling_summary: str
    channel_name: Optional[str] = None


class ConflictVerifyReq(BaseModel):
    network: str
    verification_summary: str
    passed: bool = True


class ReworkCreateReq(BaseModel):
    network: str
    trigger_type: str = "change"  # change | conflict
    trigger_id: Optional[str] = None
    task_id: Optional[str] = None
    target_role: str
    target_agent: Optional[str] = None
    impact_level: str = "partial_invalid"  # unaffected | not_started | in_progress | partial_invalid | core_invalid
    strategy: Optional[str] = None
    invalidated_parts: list[str] = Field(default_factory=list)
    preserved_parts: list[str] = Field(default_factory=list)
    action_summary: str = ""
    channel_name: Optional[str] = None


class ReworkUpdateReq(BaseModel):
    network: str
    status: str  # pending | in_progress | completed | verified
    verification_notes: Optional[str] = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

def _trim(val: Optional[str], limit: int) -> str:
    s = (val or "").strip()
    return s if len(s) <= limit else s[:limit] + "…"


@router.get("/snapshot")
def get_rq_snapshot(
    network: str = Query(...),
    viewer_role: Optional[str] = Query(None, description="Caller role for S1 isolated-layer filtering"),
    compact: bool = Query(False, description="Return token-efficient digest for Agent CLI tool calls"),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Unified role-filtered snapshot of tasks, dependencies, contexts, changes, notifications, conflicts, reworks, and metrics."""
    ws, err = _auth_workspace(db, network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    tasks = db.execute(select(RqTask).where(RqTask.workspace_id == ws_id).order_by(RqTask.created_at.asc())).scalars().all()
    deps = db.execute(select(RqDependency).where(RqDependency.workspace_id == ws_id).order_by(RqDependency.created_at.asc())).scalars().all()
    all_contexts = db.execute(select(RqContext).where(RqContext.workspace_id == ws_id).order_by(RqContext.updated_at.desc(), RqContext.created_at.desc())).scalars().all()
    visible_contexts = [eng.serialize_context(c, viewer_role) for c in all_contexts if eng.is_context_visible(c, viewer_role)]
    changes = db.execute(select(RqChange).where(RqChange.workspace_id == ws_id).order_by(RqChange.created_at.desc())).scalars().all()
    baselines = db.execute(select(RqBaselineVersion).where(RqBaselineVersion.workspace_id == ws_id).order_by(RqBaselineVersion.version_no.desc())).scalars().all()
    notifs = db.execute(select(RqNotification).where(RqNotification.workspace_id == ws_id).order_by(RqNotification.created_at.desc())).scalars().all()
    conflicts = db.execute(select(RqConflict).where(RqConflict.workspace_id == ws_id).order_by(RqConflict.created_at.desc())).scalars().all()
    reworks = db.execute(select(RqReworkPlan).where(RqReworkPlan.workspace_id == ws_id).order_by(RqReworkPlan.created_at.desc())).scalars().all()

    if compact:
        active_changes = [_ser_change(c) for c in changes if c.status not in ("confirmed", "rejected")]
        confirmed_changes = [c for c in changes if c.status == "confirmed"]
        active_conflicts = [_ser_conflict(c) for c in conflicts if c.status != "resolved"]
        resolved_conflicts = [c for c in conflicts if c.status == "resolved"]
        active_reworks = [_ser_rework(r) for r in reworks if r.status != "verified"]
        verified_reworks = [r for r in reworks if r.status == "verified"]
        return success_response({
            "workspace_id": ws_id,
            "viewer_role": viewer_role,
            "compact": True,
            "current_baseline_version": baselines[0].version_no if baselines else 0,
            "tasks": [
                {
                    "id": t.id,
                    "task_key": t.task_key,
                    "title": t.title,
                    "owner_role": t.owner_role,
                    "status": t.status,
                    "deadline": t.deadline,
                    "expected_artifact": t.expected_artifact,
                    "hold_reason": t.hold_reason,
                    "version": t.version,
                    "plan_summary": _trim(t.plan_summary or t.goal, 160),
                }
                for t in tasks
            ],
            "dependencies": [
                {
                    "id": d.id,
                    "upstream_task_id": d.upstream_task_id,
                    "downstream_task_id": d.downstream_task_id,
                    "kind": d.kind,
                }
                for d in deps
            ],
            "contexts_total": len(visible_contexts),
            "contexts": [
                {
                    "id": c["id"],
                    "layer": c["layer"],
                    "title": c["title"],
                    "owner_role": c["owner_role"],
                    "version": c.get("version", 1),
                    "conclusion": _trim(c.get("conclusion"), 220),
                    "constraints": c.get("constraints") or [],
                    "source_ref": c.get("source_ref"),
                }
                for c in visible_contexts[:12]
            ],
            "active_changes": active_changes,
            "confirmed_changes_count": len(confirmed_changes),
            "active_conflicts": active_conflicts,
            "resolved_conflicts_count": len(resolved_conflicts),
            "active_reworks": active_reworks,
            "verified_reworks_count": len(verified_reworks),
            "latest_baselines": [
                {"version_no": b.version_no, "title": b.title, "confirmed_by": b.confirmed_by or []}
                for b in baselines[:2]
            ],
            "notifications_summary": {
                "total": len(notifs),
                "direct": sum(1 for n in notifs if n.impact_level == "direct"),
                "indirect": sum(1 for n in notifs if n.impact_level == "indirect"),
                "suppressed": sum(1 for n in notifs if n.impact_level == "unaffected"),
                "unacknowledged": sum(1 for n in notifs if n.acknowledged_at is None and n.impact_level != "unaffected"),
            },
        })

    return success_response({
        "workspace_id": ws_id,
        "viewer_role": viewer_role,
        "current_baseline_version": baselines[0].version_no if baselines else 0,
        "tasks": [_ser_task(t) for t in tasks],
        "dependencies": [_ser_dep(d) for d in deps],
        "contexts": visible_contexts,
        "changes": [_ser_change(c) for c in changes],
        "baseline_versions": [_ser_baseline(b) for b in baselines],
        "notifications": [_ser_notif(n) for n in notifs],
        "conflicts": [_ser_conflict(c) for c in conflicts],
        "reworks": [_ser_rework(r) for r in reworks],
        "metrics": eng.compute_workspace_metrics(db, ws_id),
    })


@router.get("/metrics")
def get_rq_metrics(
    network: str = Query(...),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    ws, err = _auth_workspace(db, network, x_workspace_token, authorization)
    if err:
        return err
    return success_response(eng.compute_workspace_metrics(db, str(ws.id)))


@router.post("/tasks")
def upsert_rq_task(
    body: TaskUpsertReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Create or update a task in the shared task pool with optional optimistic version CAS."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    existing = db.execute(
        select(RqTask).where(RqTask.workspace_id == ws_id, RqTask.task_key == body.task_key)
    ).scalar_one_or_none()

    if existing is not None:
        if body.expected_version is not None and existing.version != body.expected_version:
            return json_response(
                ResponseCode.CONFLICT,
                f"Version conflict on task '{body.task_key}': expected v{body.expected_version}, current v{existing.version}",
                data={"current_version": existing.version, "task": _ser_task(existing)},
            )
        existing.title = body.title
        existing.owner_role = body.owner_role
        if body.owner_email is not None:
            existing.owner_email = body.owner_email
        if body.agent_name is not None:
            existing.agent_name = body.agent_name
        existing.goal = body.goal
        existing.deadline = body.deadline
        existing.constraints = list(body.constraints)
        existing.expected_artifact = body.expected_artifact
        existing.plan_summary = body.plan_summary
        existing.status = body.status
        existing.version += 1
        existing.updated_at = _now()
        task = existing
        action = "updated"
    else:
        task = RqTask(
            workspace_id=ws_id,
            task_key=body.task_key,
            title=body.title,
            owner_role=body.owner_role,
            owner_email=body.owner_email,
            agent_name=body.agent_name,
            goal=body.goal,
            deadline=body.deadline,
            constraints=list(body.constraints),
            expected_artifact=body.expected_artifact,
            plan_summary=body.plan_summary,
            status=body.status,
            version=1,
        )
        db.add(task)
        action = "created"

    db.flush()
    inferred_deps = eng.auto_infer_cowrite_dependencies(db, ws_id, task)
    if body.notify_coordinator or task.status == "blocked":
        eng.ping_coordinator(
            db,
            ws_id,
            trigger_kind=f"task.{action}",
            summary=f"角色 {task.owner_role} {action} 任务「{task.title}」(v{task.version}, 状态={task.status}, 截止={task.deadline or '未定'})：{task.plan_summary or task.goal}",
            force=(task.status == "blocked"),
        )
    db.commit()
    db.refresh(task)
    return success_response({
        "action": action,
        "task": _ser_task(task),
        "inferred_dependencies": [_ser_dep(d) for d in inferred_deps],
    })


@router.post("/dependencies")
def add_rq_dependency(
    body: DependencyCreateReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Add or update a directed dependency edge in the task dependency graph."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    if body.upstream_task_id == body.downstream_task_id:
        return json_response(ResponseCode.BAD_REQUEST, "A task cannot depend on itself")

    existing = db.execute(
        select(RqDependency).where(
            RqDependency.workspace_id == ws_id,
            RqDependency.upstream_task_id == body.upstream_task_id,
            RqDependency.downstream_task_id == body.downstream_task_id,
            RqDependency.kind == body.kind,
        )
    ).scalar_one_or_none()
    if existing:
        existing.description = body.description
        db.commit()
        db.refresh(existing)
        return success_response({"dependency": _ser_dep(existing), "existed": True})

    dep = RqDependency(
        workspace_id=ws_id,
        upstream_task_id=body.upstream_task_id,
        downstream_task_id=body.downstream_task_id,
        kind=body.kind,
        description=body.description,
        created_by=body.created_by,
    )
    db.add(dep)
    db.commit()
    db.refresh(dep)
    return success_response({"dependency": _ser_dep(dep), "existed": False})


@router.post("/contexts")
def publish_rq_context(
    body: ContextPublishReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """S1: Publish a must_share/subscribable summary (with automatic sensitivity guard) or save an isolated record."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    if body.layer not in ("must_share", "subscribable", "isolated"):
        return json_response(ResponseCode.BAD_REQUEST, "layer must be must_share, subscribable, or isolated")

    sensitivity_check = "passed"
    sensitivity_notes = None
    allowed_roles = list(body.allowed_roles)

    if body.layer == "isolated":
        # Isolated items are strictly owner-only.
        allowed_roles = [body.owner_role]
    else:
        # Shared layers NEVER accept raw_content and MUST pass sensitivity guard.
        ok, reason = eng.check_sensitivity(
            db,
            ws_id,
            [body.title, body.conclusion, body.applicability, *(body.constraints or [])],
        )
        if not ok:
            sensitivity_check = "blocked"
            sensitivity_notes = reason

    # Deduplicate or update in-place when the same role re-publishes the same (layer, title).
    existing_ctx = db.execute(
        select(RqContext)
        .where(
            RqContext.workspace_id == ws_id,
            RqContext.owner_role == body.owner_role,
            RqContext.layer == body.layer,
            RqContext.title == body.title,
        )
        .order_by(RqContext.updated_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    if existing_ctx is not None and sensitivity_check == "passed":
        same_payload = (
            (existing_ctx.conclusion or "").strip() == (body.conclusion or "").strip()
            and (existing_ctx.applicability or "").strip() == (body.applicability or "").strip()
            and list(existing_ctx.constraints or []) == list(body.constraints or [])
            and (existing_ctx.source_ref or "") == (body.source_ref or "")
        )
        if same_payload:
            return success_response({
                "context": eng.serialize_context(existing_ctx, body.owner_role),
                "notified_agents": [],
                "routing": {"routed_by": "deduplicated", "direct_roles": [], "indirect_roles": [], "unaffected_roles": []},
                "deduplicated": True,
            })
        existing_ctx.owner_agent = body.owner_agent or existing_ctx.owner_agent
        existing_ctx.allowed_roles = allowed_roles
        existing_ctx.conclusion = body.conclusion
        existing_ctx.applicability = body.applicability
        existing_ctx.constraints = list(body.constraints)
        existing_ctx.source_ref = body.source_ref
        if body.layer == "isolated":
            existing_ctx.raw_content = body.raw_content
            existing_ctx.sensitive_markers = list(body.sensitive_markers)
        existing_ctx.sensitivity_check = sensitivity_check
        existing_ctx.sensitivity_notes = sensitivity_notes
        existing_ctx.version = int(existing_ctx.version or 1) + 1
        existing_ctx.updated_at = _now()
        ctx = existing_ctx
    else:
        ctx = RqContext(
            workspace_id=ws_id,
            layer=body.layer,
            title=body.title,
            owner_role=body.owner_role,
            owner_agent=body.owner_agent,
            allowed_roles=allowed_roles,
            conclusion=body.conclusion,
            applicability=body.applicability,
            constraints=list(body.constraints),
            source_ref=body.source_ref,
            raw_content=body.raw_content if body.layer == "isolated" else None,
            sensitive_markers=list(body.sensitive_markers) if body.layer == "isolated" else [],
            sensitivity_check=sensitivity_check,
            sensitivity_notes=sensitivity_notes,
            version=1,
        )
        db.add(ctx)
    db.flush()

    notified_agents: list[str] = []
    routing_info: dict[str, Any] = {"routed_by": "none", "direct_roles": [], "indirect_roles": [], "unaffected_roles": []}
    if body.layer == "must_share" and sensitivity_check == "passed" and body.notify_peers:
        # S1 Dependency-driven routing: route strictly along task dependency graph, suppressing unrelated roles.
        routing_info = eng.resolve_context_recipients(
            db,
            ws_id,
            owner_role=body.owner_role,
            allowed_roles=allowed_roles,
        )
        notified_agents = routing_info["direct_agents"]
        role_to_agent = routing_info["role_to_agent"]
        ev_id = None
        if notified_agents:
            mentions = " ".join(f"@{a}" for a in dict.fromkeys(notified_agents))
            constraints_txt = "；".join(body.constraints) if body.constraints else "无额外硬约束"
            route_label = "按任务依赖定向共享" if routing_info["routed_by"] == "dependency_graph" else "共享摘要同步"
            ev_id = eng.push_channel_event(
                db,
                ws_id,
                source=f"openagents:{body.owner_agent}" if body.owner_agent else f"role:{body.owner_role}",
                content=(
                    f"{mentions} [RQ1 必须共享摘要·{route_label} | 来源：{body.owner_role}]\n"
                    f"标题：{body.title}\n"
                    f"结论：{body.conclusion}\n"
                    f"适用范围：{body.applicability or '本项目相关任务'}\n"
                    f"硬约束：{constraints_txt}\n"
                    f"来源编号：{body.source_ref or '无'}"
                ),
                target_agents=notified_agents,
                extra_metadata={
                    "rq_context_id": ctx.id,
                    "rq_layer": "must_share",
                    "rq_routed_by": routing_info["routed_by"],
                },
            )
        # Record targeted / digest / suppressed notification audit rows for S1 metrics.
        for level, urgency, r_list in (
            ("direct", "immediate", routing_info["direct_roles"]),
            ("indirect", "digest", routing_info["indirect_roles"]),
            ("unaffected", "suppressed", routing_info["unaffected_roles"]),
        ):
            for r in r_list:
                db.add(RqNotification(
                    workspace_id=ws_id,
                    target_role=r,
                    target_agent=role_to_agent.get(r),
                    impact_level=level,
                    urgency=urgency,
                    title=f"{'【依赖共享】' if level == 'direct' else '【间接摘要】' if level == 'indirect' else '【无关抑制】'}{body.title}",
                    content=body.conclusion if level != "unaffected" else f"与角色 {body.owner_role} 无任务依赖，已抑制推送。",
                    channel_event_id=ev_id if level == "direct" else None,
                ))
        # Principled S3/S4 trigger: wake Coordinator when explicitly requested OR once >=2 distinct roles
        # have published new shared contexts since Coordinator's last inspection (batched cross-role check).
        should_wake, wake_reason = (True, f"显式触发：{body.title}") if body.notify_coordinator else eng.should_wake_coordinator_on_context(db, ws_id, ctx)
        if should_wake:
            eng.ping_coordinator(
                db,
                ws_id,
                trigger_kind="context.cross_role_batch",
                summary=f"{wake_reason}；最新摘要来自 {body.owner_role}「{body.title}」：{body.conclusion[:160]}",
                force=bool(body.notify_coordinator),
            )

    db.commit()
    db.refresh(ctx)

    if sensitivity_check == "blocked":
        return json_response(
            ResponseCode.CONFLICT,
            f"敏感边界检查拦截：{sensitivity_notes}",
            data={"context": eng.serialize_context(ctx, body.owner_role), "blocked": True},
        )
    return success_response({
        "context": eng.serialize_context(ctx, body.owner_role),
        "notified_agents": notified_agents,
        "routing": {
            "routed_by": routing_info["routed_by"],
            "direct_roles": routing_info["direct_roles"],
            "indirect_roles": routing_info["indirect_roles"],
            "unaffected_roles": routing_info["unaffected_roles"],
        },
    })


@router.get("/contexts")
def list_rq_contexts(
    network: str = Query(...),
    viewer_role: Optional[str] = Query(None),
    layer: Optional[str] = Query(None),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    ws, err = _auth_workspace(db, network, x_workspace_token, authorization)
    if err:
        return err
    q = select(RqContext).where(RqContext.workspace_id == str(ws.id)).order_by(RqContext.created_at.desc())
    if layer:
        q = q.where(RqContext.layer == layer)
    rows = db.execute(q).scalars().all()
    visible = [eng.serialize_context(r, viewer_role) for r in rows if eng.is_context_visible(r, viewer_role)]
    return success_response({"contexts": visible})


@router.post("/changes")
def propose_rq_change(
    body: ChangeProposeReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """S2: Propose a change with compound aggregation, dependency-based impact routing, and targeted push."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    # Sensitivity check on change description.
    ok, reason = eng.check_sensitivity(db, ws_id, [body.title, body.summary])
    if not ok:
        return json_response(ResponseCode.CONFLICT, f"变更内容未通过敏感边界检查：{reason}")

    affected = eng.compute_impact_routing(
        db,
        ws_id,
        source_task_id=body.source_task_id,
        proposed_by=body.proposed_by,
        change_type=body.change_type,
        explicit_direct_roles=body.direct_roles,
        explicit_indirect_roles=body.indirect_roles,
    )
    req_confirmers = list(dict.fromkeys(body.required_confirmers or affected["direct"]))
    if body.proposed_by and body.proposed_by not in req_confirmers and body.proposed_by in affected["direct"]:
        req_confirmers.insert(0, body.proposed_by)

    # Compound change aggregation within debounce window.
    aggregated = False
    existing = eng.find_aggregatable_change(db, ws_id) if body.aggregate_compound else None
    if existing is not None and existing.title != body.title:
        aggregated = True
        prev_items = list((existing.details or {}).get("items") or [{"title": existing.title, "type": existing.change_type, "summary": existing.summary}])
        prev_items.append({"title": body.title, "type": body.change_type, "summary": body.summary, "details": body.details})
        existing.change_type = "compound"
        existing.title = f"复合变更：{existing.title} + {body.title}"
        existing.summary = f"{existing.summary}；【叠加变更】{body.summary}"
        existing.details = {**(existing.details or {}), "items": prev_items}
        # Merge impact maps (direct > indirect > unaffected).
        old_aff = existing.affected_map or {}
        merged_direct = sorted(set(old_aff.get("direct", [])) | set(affected["direct"]))
        merged_indirect = sorted((set(old_aff.get("indirect", [])) | set(affected["indirect"])) - set(merged_direct))
        merged_unaff = sorted((set(old_aff.get("unaffected", [])) | set(affected["unaffected"])) - set(merged_direct) - set(merged_indirect))
        existing.affected_map = {"direct": merged_direct, "indirect": merged_indirect, "unaffected": merged_unaff}
        existing.required_confirmers = sorted(set(existing.required_confirmers or []) | set(req_confirmers))
        existing.require_human = bool(existing.require_human or body.require_human)
        change = existing
    else:
        change = RqChange(
            workspace_id=ws_id,
            title=body.title,
            change_type=body.change_type,
            summary=body.summary,
            details=body.details or {},
            proposed_by=body.proposed_by,
            source_task_id=body.source_task_id,
            urgency="immediate" if affected["direct"] else "digest",
            status="pending_confirmation",
            required_confirmers=req_confirmers,
            confirmations={
                body.proposed_by: {
                    "decision": "agree",
                    "actor": body.proposed_by,
                    "comment": "变更发起方默认确认",
                    "at": _now().isoformat(),
                }
            } if body.proposed_by in req_confirmers else {},
            affected_map=affected,
            require_human=body.require_human,
        )
        db.add(change)

    db.flush()
    notifs = eng.dispatch_change_notifications(db, ws_id, change, channel_name=body.channel_name)
    eng.ping_coordinator(
        db,
        ws_id,
        trigger_kind="change.proposed",
        summary=f"变更「{change.title}」已提出（强受影响：{', '.join(change.affected_map.get('direct', []))}；弱受影响：{', '.join(change.affected_map.get('indirect', []))}；已抑制无关：{', '.join(change.affected_map.get('unaffected', []))}）",
        channel_name=body.channel_name,
        force=True,
    )
    db.commit()
    db.refresh(change)
    return success_response({
        "aggregated": aggregated,
        "change": _ser_change(change),
        "notifications": [_ser_notif(n) for n in notifs],
    })


@router.post("/changes/{change_id}/confirm")
def confirm_rq_change(
    change_id: str,
    body: ConfirmReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """S2: Record explicit confirmation (agree/object) and freeze baseline version once all required confirmers agree."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    change = db.execute(
        select(RqChange).where(RqChange.id == change_id, RqChange.workspace_id == ws_id)
    ).scalar_one_or_none()
    if not change:
        return json_response(ResponseCode.NOT_FOUND, "Change not found")
    # Hard idempotency guard: already confirmed & frozen changes NEVER freeze again!
    if change.status == "confirmed" or change.effective_version is not None:
        existing_bv = db.execute(
            select(RqBaselineVersion).where(
                RqBaselineVersion.workspace_id == ws_id,
                RqBaselineVersion.change_id == change.id,
            ).limit(1)
        ).scalar_one_or_none()
        return success_response({
            "change": _ser_change(change),
            "frozen_baseline": _ser_baseline(existing_bv) if existing_bv else None,
            "already_confirmed": True,
        })
    if change.require_human and body.actor_type != "human":
        return json_response(ResponseCode.FORBIDDEN, "This major change requires explicit human confirmation")
    if body.decision not in ("agree", "object"):
        return json_response(ResponseCode.BAD_REQUEST, "decision must be agree or object")

    confs = dict(change.confirmations or {})
    # Avoid duplicate re-broadcast if this exact role already submitted the same decision.
    prior = confs.get(body.role)
    if prior and prior.get("decision") == body.decision:
        return success_response({
            "change": _ser_change(change),
            "frozen_baseline": None,
            "already_confirmed": True,
        })
    confs[body.role] = {
        "decision": body.decision,
        "actor": body.actor or body.role,
        "actor_type": body.actor_type,
        "comment": body.comment,
        "at": _now().isoformat(),
    }
    change.confirmations = confs

    # Mark matching notifications for this role as acknowledged.
    role_notifs = db.execute(
        select(RqNotification).where(
            RqNotification.workspace_id == ws_id,
            RqNotification.change_id == change.id,
            RqNotification.target_role == body.role,
        )
    ).scalars().all()
    now_dt = _now()
    for n in role_notifs:
        if n.delivered_at is None:
            n.delivered_at = now_dt
        n.acknowledged_at = now_dt

    frozen_bv = None
    if body.decision == "object":
        change.status = "pending_confirmation"
        eng.ping_coordinator(
            db,
            ws_id,
            trigger_kind="change.objected",
            summary=f"角色 {body.role} 对变更「{change.title}」提出异议：{body.comment}",
            force=True,
        )
    else:
        frozen_bv = eng.try_freeze_baseline_version(db, ws_id, change)

    # Emit cross-role sync record ONLY if not already broadcast by baseline freeze.
    # Routine "agree" confirmations are logged silently (no wakeup) to eliminate ACK ping-pong!
    if frozen_bv is None:
        peer_roles = list(dict.fromkeys([
            *(change.required_confirmers or []),
            *((change.affected_map or {}).get("direct") or []),
        ]))
        eng.broadcast_confirmation_sync(
            db,
            ws_id,
            sender_role=body.role,
            sender_actor=body.actor or body.role,
            peer_roles=peer_roles,
            tag="RQ1 变更确认同步",
            title=change.title,
            decision=body.decision,
            comment=body.comment,
            extra_metadata={"rq_change_id": change.id},
            wake_peers=(body.decision == "object"),
        )

    db.commit()
    db.refresh(change)
    return success_response({
        "change": _ser_change(change),
        "frozen_baseline": _ser_baseline(frozen_bv) if frozen_bv else None,
        "already_confirmed": False,
    })


@router.post("/notifications/{notif_id}/receipt")
def record_notification_receipt(
    notif_id: str,
    body: ReceiptReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Separate delivery receipt (`delivered_at`) from explicit confirmation."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    notif = db.execute(
        select(RqNotification).where(RqNotification.id == notif_id, RqNotification.workspace_id == str(ws.id))
    ).scalar_one_or_none()
    if not notif:
        return json_response(ResponseCode.NOT_FOUND, "Notification not found")
    now_dt = _now()
    if notif.delivered_at is None:
        notif.delivered_at = now_dt
    if body.kind == "acknowledged":
        notif.acknowledged_at = now_dt
    db.commit()
    db.refresh(notif)
    return success_response({"notification": _ser_notif(notif)})


# ---------------------------------------------------------------------------
# RQ2 S3/S4: Conflict Detection, Negotiation, Proposal, Confirmation, Verification
# ---------------------------------------------------------------------------

@router.post("/conflicts")
def create_rq_conflict(
    body: ConflictCreateReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Open an S3 (plan) or S4 (artifact) conflict case and solicit constraints from involved roles."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    conflict = RqConflict(
        workspace_id=ws_id,
        conflict_type=body.conflict_type,
        title=body.title,
        summary=body.summary,
        involved_roles=list(dict.fromkeys(body.involved_roles)),
        involved_task_ids=list(dict.fromkeys(body.involved_task_ids)),
        evidence=body.evidence or [],
        status="negotiating" if body.involved_roles else "detected",
        required_confirmers=list(dict.fromkeys(body.involved_roles)),
        detected_by=body.detected_by,
    )
    db.add(conflict)
    db.flush()

    # Push targeted solicitation ONLY to involved role agents.
    tasks = db.execute(select(RqTask).where(RqTask.workspace_id == ws_id)).scalars().all()
    role_to_agent = {t.owner_role: t.agent_name for t in tasks if t.owner_role and t.agent_name}
    target_agents = [role_to_agent[r] for r in conflict.involved_roles if role_to_agent.get(r)]
    if target_agents:
        mentions = " ".join(f"@{a}" for a in dict.fromkeys(target_agents))
        ev_id = eng.push_channel_event(
            db,
            ws_id,
            source=f"openagents:{body.detected_by}",
            content=(
                f"{mentions} [RQ2 冲突协调征询 | {conflict.conflict_type} | #{conflict.id[:8]}]\n"
                f"冲突标题：{conflict.title}\n"
                f"冲突说明：{conflict.summary}\n"
                f"请相关角色说明各自的硬约束、可协商空间与调整代价（调用 `rq respond-conflict` 或在频道回复）。无关角色无需介入。"
            ),
            target_agents=target_agents,
            channel_name=body.channel_name,
            extra_metadata={"rq_conflict_id": conflict.id},
        )
        for r in conflict.involved_roles:
            db.add(RqNotification(
                workspace_id=ws_id,
                conflict_id=conflict.id,
                target_role=r,
                target_agent=role_to_agent.get(r),
                impact_level="direct",
                urgency="immediate",
                title=f"【冲突征询】{conflict.title}",
                content=conflict.summary,
                channel_event_id=ev_id,
            ))

    db.commit()
    db.refresh(conflict)
    return success_response({"conflict": _ser_conflict(conflict), "solicited_agents": target_agents})


@router.post("/conflicts/{conflict_id}/respond")
def respond_rq_conflict(
    conflict_id: str,
    body: ConflictRespondReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Specialist agent submits its constraints, negotiable range, and adjustment cost."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    conflict = db.execute(
        select(RqConflict).where(RqConflict.id == conflict_id, RqConflict.workspace_id == ws_id)
    ).scalar_one_or_none()
    if not conflict:
        return json_response(ResponseCode.NOT_FOUND, "Conflict not found")

    positions = dict(conflict.positions or {})
    positions[body.role] = {
        "constraint": body.constraint,
        "negotiable": body.negotiable,
        "cost": body.cost,
        "updated_at": _now().isoformat(),
    }
    conflict.positions = positions
    if conflict.status == "detected":
        conflict.status = "negotiating"

    all_responded = bool(conflict.involved_roles) and all(r in positions for r in conflict.involved_roles)
    if all_responded:
        eng.ping_coordinator(
            db,
            ws_id,
            trigger_kind="conflict.responses_ready",
            summary=f"冲突「{conflict.title}」(#{conflict.id[:8]}) 已收齐全部相关方（{', '.join(conflict.involved_roles)}）的约束反馈，请综合各方代价提出兼容方案并调用 `rq propose-resolution`。",
            channel_name=body.channel_name,
        )

    db.commit()
    db.refresh(conflict)
    return success_response({"conflict": _ser_conflict(conflict), "all_responded": all_responded})


@router.post("/conflicts/{conflict_id}/propose")
def propose_conflict_resolution(
    conflict_id: str,
    body: ConflictProposeReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Coordinator proposes a compatible resolution and requests confirmation from involved roles."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    conflict = db.execute(
        select(RqConflict).where(RqConflict.id == conflict_id, RqConflict.workspace_id == ws_id)
    ).scalar_one_or_none()
    if not conflict:
        return json_response(ResponseCode.NOT_FOUND, "Conflict not found")

    conflict.resolution_summary = body.resolution_summary
    conflict.proposed_by = body.proposed_by
    if body.required_confirmers:
        conflict.required_confirmers = list(dict.fromkeys(body.required_confirmers))

    # Any involved specialist role who proposes a resolution automatically agrees to its own proposal.
    confs = dict(conflict.confirmations or {})
    if body.proposed_by and body.proposed_by in (conflict.involved_roles or []):
        confs[body.proposed_by] = {
            "decision": "agree",
            "actor": body.proposed_by,
            "actor_type": "agent",
            "comment": "方案提出方默认同意",
            "at": _now().isoformat(),
        }
        conflict.confirmations = confs

    if body.escalate_to_human:
        conflict.status = "escalated"
        eng.hold_tasks_for_conflict(
            db,
            ws_id,
            conflict,
            reason=f"冲突「{conflict.title}」需用户裁决方案：{body.resolution_summary}",
            channel_name=body.channel_name,
        )
    else:
        conflict.status = "proposed"
        tasks = db.execute(select(RqTask).where(RqTask.workspace_id == ws_id)).scalars().all()
        role_to_agent = {t.owner_role: t.agent_name for t in tasks if t.owner_role and t.agent_name}
        # Only notify involved/required roles who have NOT yet confirmed this proposal.
        pending_roles = [
            r for r in (conflict.required_confirmers or conflict.involved_roles or [])
            if r != body.proposed_by and (confs.get(r) or {}).get("decision") != "agree"
        ]
        target_agents = [role_to_agent[r] for r in pending_roles if role_to_agent.get(r)]
        proposer_agent = role_to_agent.get(body.proposed_by)
        source = f"openagents:{proposer_agent}" if proposer_agent else f"openagents:{body.proposed_by or 'coordinator'}"
        if target_agents:
            mentions = " ".join(f"@{a}" for a in dict.fromkeys(target_agents))
            eng.push_channel_event(
                db,
                ws_id,
                source=source,
                content=(
                    f"{mentions} [RQ2 冲突协调方案待确认 | 提出方：{body.proposed_by} | #{conflict.id[:8]}]\n"
                    f"冲突：{conflict.title}\n"
                    f"兼容方案：{body.resolution_summary}\n"
                    "请尚未确认的相关方调用 `rq confirm-conflict` 同意或提出异议（若需人工取舍，将自动挂起等待用户决定）。"
                ),
                target_agents=target_agents,
                channel_name=body.channel_name,
                extra_metadata={"rq_conflict_id": conflict.id},
            )

    db.commit()
    db.refresh(conflict)
    return success_response({"conflict": _ser_conflict(conflict)})


@router.post("/conflicts/{conflict_id}/confirm")
def confirm_rq_conflict(
    conflict_id: str,
    body: ConfirmReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Confirm or object to a proposed conflict resolution (idempotent; escalations suspend tasks)."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    conflict = db.execute(
        select(RqConflict).where(RqConflict.id == conflict_id, RqConflict.workspace_id == ws_id)
    ).scalar_one_or_none()
    if not conflict:
        return json_response(ResponseCode.NOT_FOUND, "Conflict not found")
    # Idempotency guard: already resolved conflicts never re-fire messages!
    if conflict.status == "resolved":
        return success_response({"conflict": _ser_conflict(conflict), "already_resolved": True})

    confs = dict(conflict.confirmations or {})
    prior = confs.get(body.role)
    if prior and prior.get("decision") == body.decision and conflict.status != "escalated":
        return success_response({"conflict": _ser_conflict(conflict), "already_confirmed": True})

    confs[body.role] = {
        "decision": body.decision,
        "actor": body.actor or body.role,
        "actor_type": body.actor_type,
        "comment": body.comment,
        "at": _now().isoformat(),
    }
    conflict.confirmations = confs

    required = conflict.required_confirmers or conflict.involved_roles or []
    just_escalated = False
    resumed_from_hold = False
    if body.decision == "object":
        conflict.status = "escalated"
        just_escalated = True
        eng.hold_tasks_for_conflict(
            db,
            ws_id,
            conflict,
            reason=f"角色 {body.role} 提出异议（{body.comment or '无法自动达成一致'}），等待用户裁决",
        )
    elif conflict.status == "escalated" and body.actor_type == "human" and body.decision == "agree":
        # Human explicitly approves an escalated conflict -> resolve and resume held tasks!
        conflict.status = "resolved"
        conflict.resolved_at = _now()
        resumed_from_hold = True
        eng.release_tasks_for_conflict(
            db,
            ws_id,
            conflict,
            ruling_summary=body.comment or conflict.resolution_summary or "用户已确认采纳当前协调方案",
            decided_by=body.actor or body.role,
        )
    elif required and all((confs.get(r) or {}).get("decision") == "agree" for r in required):
        conflict.status = "resolved"
        conflict.resolved_at = _now()

    # Only emit cross-role sync when NOT escalated (escalated tasks are held!) and NOT already broadcast by resume.
    # Intermediate confirmations stay silent (__no_response__); final closure wakes 1 peer to guarantee turn_input receipt without ping-pong.
    if not just_escalated and not resumed_from_hold:
        eng.broadcast_confirmation_sync(
            db,
            ws_id,
            sender_role=body.role,
            sender_actor=body.actor or body.role,
            peer_roles=list(dict.fromkeys([*(conflict.required_confirmers or []), *(conflict.involved_roles or [])])),
            tag="RQ2 冲突确认同步",
            title=conflict.title,
            decision=body.decision,
            comment=body.comment or (conflict.resolution_summary or ""),
            extra_metadata={"rq_conflict_id": conflict.id},
            wake_peers=False,
            wake_single_peer=(conflict.status == "resolved"),
        )

    db.commit()
    db.refresh(conflict)
    return success_response({"conflict": _ser_conflict(conflict), "already_resolved": False})


@router.post("/conflicts/{conflict_id}/human-decide")
def human_decide_conflict(
    conflict_id: str,
    body: ConflictHumanDecideReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Explicit human ruling for a conflict: resolves it, releases suspended tasks, and notifies agents to resume."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    conflict = db.execute(
        select(RqConflict).where(RqConflict.id == conflict_id, RqConflict.workspace_id == ws_id)
    ).scalar_one_or_none()
    if not conflict:
        return json_response(ResponseCode.NOT_FOUND, "Conflict not found")
    if conflict.status == "resolved":
        return success_response({"conflict": _ser_conflict(conflict), "already_resolved": True, "resumed_agents": []})

    conflict.resolution_summary = body.ruling_summary
    conflict.status = "resolved"
    conflict.resolved_at = _now()
    confs = dict(conflict.confirmations or {})
    confs["human_ruling"] = {
        "decision": "agree",
        "actor": body.decided_by,
        "actor_type": "human",
        "comment": body.ruling_summary,
        "at": _now().isoformat(),
    }
    conflict.confirmations = confs

    resumed_agents = eng.release_tasks_for_conflict(
        db,
        ws_id,
        conflict,
        ruling_summary=body.ruling_summary,
        decided_by=body.decided_by,
        channel_name=body.channel_name,
    )
    db.commit()
    db.refresh(conflict)
    return success_response({
        "conflict": _ser_conflict(conflict),
        "already_resolved": False,
        "resumed_agents": resumed_agents,
    })


@router.post("/conflicts/{conflict_id}/verify")
def verify_rq_conflict(
    conflict_id: str,
    body: ConflictVerifyReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Coordinator records post-adjustment verification result."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    conflict = db.execute(
        select(RqConflict).where(RqConflict.id == conflict_id, RqConflict.workspace_id == str(ws.id))
    ).scalar_one_or_none()
    if not conflict:
        return json_response(ResponseCode.NOT_FOUND, "Conflict not found")
    conflict.verification_summary = body.verification_summary
    if body.passed:
        conflict.status = "resolved"
        if conflict.resolved_at is None:
            conflict.resolved_at = _now()
    else:
        conflict.status = "negotiating"
    db.commit()
    db.refresh(conflict)
    return success_response({"conflict": _ser_conflict(conflict)})


# ---------------------------------------------------------------------------
# RQ2 S5: Change Impact Analysis & Localized Rework Control
# ---------------------------------------------------------------------------

@router.post("/reworks")
def create_rq_rework(
    body: ReworkCreateReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """S5: Record a localized rework plan (invalidated vs preserved parts) and notify target agent."""
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    ws_id = str(ws.id)

    strategy = body.strategy or eng.IMPACT_TO_STRATEGY.get(body.impact_level, "local_patch")
    target_agent = body.target_agent
    if not target_agent:
        task = db.execute(
            select(RqTask).where(RqTask.workspace_id == ws_id, RqTask.owner_role == body.target_role).limit(1)
        ).scalar_one_or_none()
        if task:
            target_agent = task.agent_name

    rework = RqReworkPlan(
        workspace_id=ws_id,
        trigger_type=body.trigger_type,
        trigger_id=body.trigger_id,
        task_id=body.task_id,
        target_role=body.target_role,
        target_agent=target_agent,
        impact_level=body.impact_level,
        strategy=strategy,
        invalidated_parts=list(body.invalidated_parts),
        preserved_parts=list(body.preserved_parts),
        action_summary=body.action_summary,
        status="completed" if strategy == "keep" else "pending",
    )
    db.add(rework)
    db.flush()

    if strategy != "keep" and target_agent:
        inv_txt = "、".join(body.invalidated_parts) if body.invalidated_parts else "见说明"
        pre_txt = "、".join(body.preserved_parts) if body.preserved_parts else "其余未受影响部分"
        ev_id = eng.push_channel_event(
            db,
            ws_id,
            source="openagents:coordinator",
            content=(
                f"@{target_agent} [RQ2 局部返工指令 | 策略：{strategy} | #{rework.id[:8]}]\n"
                f"失效范围：{inv_txt}\n"
                f"保留有效成果：{pre_txt}\n"
                f"调整说明：{body.action_summary}\n"
                "请仅针对失效范围执行局部修复并保留有效成果，完成后更新状态。"
            ),
            target_agents=[target_agent],
            channel_name=body.channel_name,
            extra_metadata={"rq_rework_id": rework.id},
        )
        db.add(RqNotification(
            workspace_id=ws_id,
            rework_id=rework.id,
            target_role=body.target_role,
            target_agent=target_agent,
            impact_level="direct",
            urgency="immediate",
            title=f"【局部返工·{strategy}】{body.target_role}",
            content=body.action_summary,
            channel_event_id=ev_id,
        ))

    db.commit()
    db.refresh(rework)
    return success_response({"rework": _ser_rework(rework)})


@router.patch("/reworks/{rework_id}")
def update_rq_rework(
    rework_id: str,
    body: ReworkUpdateReq,
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    ws, err = _auth_workspace(db, body.network, x_workspace_token, authorization)
    if err:
        return err
    rework = db.execute(
        select(RqReworkPlan).where(RqReworkPlan.id == rework_id, RqReworkPlan.workspace_id == str(ws.id))
    ).scalar_one_or_none()
    if not rework:
        return json_response(ResponseCode.NOT_FOUND, "Rework plan not found")
    rework.status = body.status
    if body.verification_notes is not None:
        rework.verification_notes = body.verification_notes
    rework.updated_at = _now()
    db.commit()
    db.refresh(rework)
    return success_response({"rework": _ser_rework(rework)})
