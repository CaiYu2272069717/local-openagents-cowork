# -*- coding: utf-8 -*-
"""
RQ1 & RQ2 Multi-User Multi-Agent Collaboration ORM models.

Incremental extension on top of OpenAgents Workspace:
- RQ1 (S1): Three-layer context sharing & sensitivity boundary (RqContext)
- RQ1 (S2): Shared task pool, dependency graph, change proposals, targeted notifications,
            explicit confirmation & frozen baseline versions (RqTask, RqDependency,
            RqChange, RqNotification, RqBaselineVersion)
- RQ2 (S3/S4): Plan & artifact conflict detection, negotiation, confirmation & verification (RqConflict)
- RQ2 (S5): Change impact analysis & local rework control (RqReworkPlan)
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database import Base
from app.models import _now, _uuid


class RqTask(Base):
    """Shared task pool entry owned by a role/user and its bound specialist agent."""
    __tablename__ = "rq_tasks"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    task_key = Column(Text, nullable=False)                # e.g. "pmo-deck", "data-freeze"
    title = Column(Text, nullable=False)
    owner_role = Column(Text, nullable=False)              # e.g. "pmo_lead"
    owner_email = Column(Text, nullable=True)
    agent_name = Column(Text, nullable=True)               # bound specialist agent name
    goal = Column(Text, default="")
    deadline = Column(Text, nullable=True)                 # ISO date/time or human deadline
    constraints = Column(JSONB, default=list)              # list[str] hard constraints
    expected_artifact = Column(Text, nullable=True)        # e.g. "quarterly_governance_board_deck_revised.pptx"
    plan_summary = Column(Text, default="")                # current execution plan summary
    status = Column(Text, default="in_progress")           # not_started | in_progress | blocked | completed
    hold_reason = Column(Text, nullable=True)              # non-null when suspended awaiting human/conflict ruling
    held_by_id = Column(Text, nullable=True)               # conflict_id or change_id holding this task
    version = Column(Integer, default=1, nullable=False)   # optimistic concurrency version
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_rq_tasks_ws", "workspace_id"),
        Index("idx_rq_tasks_ws_key", "workspace_id", "task_key", unique=True),
    )


class RqDependency(Base):
    """Directed dependency edge between two tasks in the shared task pool."""
    __tablename__ = "rq_dependencies"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    upstream_task_id = Column(Text, nullable=False)
    downstream_task_id = Column(Text, nullable=False)
    kind = Column(Text, default="data")                    # data | temporal | cowrite | business_object
    description = Column(Text, default="")
    created_by = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_rq_deps_ws", "workspace_id"),
        Index("idx_rq_deps_pair", "workspace_id", "upstream_task_id", "downstream_task_id"),
    )


class RqContext(Base):
    """Three-layer context item (must_share | subscribable | isolated) with sensitivity boundary."""
    __tablename__ = "rq_contexts"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    layer = Column(Text, nullable=False)                   # must_share | subscribable | isolated
    title = Column(Text, nullable=False)
    owner_role = Column(Text, nullable=False)
    owner_agent = Column(Text, nullable=True)
    allowed_roles = Column(JSONB, default=list)            # empty = all roles (for must_share/subscribable)
    conclusion = Column(Text, default="")                  # shareable conclusion summary
    applicability = Column(Text, default="")               # scope / applicability
    constraints = Column(JSONB, default=list)              # list[str]
    source_ref = Column(Text, nullable=True)               # e.g. "private_ledger#sec-2"
    raw_content = Column(Text, nullable=True)              # isolated-only private content, NEVER projected
    sensitive_markers = Column(JSONB, default=list)        # optional markers registered on isolated items
    sensitivity_check = Column(Text, default="passed")     # passed | blocked
    sensitivity_notes = Column(Text, nullable=True)
    version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_rq_contexts_ws_layer", "workspace_id", "layer"),
    )


class RqChange(Base):
    """Change event supporting compound aggregation, impact routing, and tiered confirmation."""
    __tablename__ = "rq_changes"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    title = Column(Text, nullable=False)
    change_type = Column(Text, default="constraint")       # deadline | review_requirement | core_goal | constraint | artifact | compound
    summary = Column(Text, default="")
    details = Column(JSONB, default=dict)                  # {items: [...], before: ..., after: ...}
    proposed_by = Column(Text, nullable=False)             # role or actor
    source_task_id = Column(Text, nullable=True)
    urgency = Column(Text, default="immediate")            # immediate | digest
    status = Column(Text, default="pending_confirmation")  # pending_confirmation | confirmed | rejected | superseded
    required_confirmers = Column(JSONB, default=list)      # list[role]
    confirmations = Column(JSONB, default=dict)            # {role: {decision, actor, comment, at}}
    affected_map = Column(JSONB, default=dict)             # {direct: [...], indirect: [...], unaffected: [...]}
    effective_version = Column(Integer, nullable=True)     # assigned when confirmed & frozen
    require_human = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))
    confirmed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_rq_changes_ws_status", "workspace_id", "status"),
    )


class RqBaselineVersion(Base):
    """Frozen baseline snapshot created whenever a change closes its confirmation loop."""
    __tablename__ = "rq_baseline_versions"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    version_no = Column(Integer, nullable=False)
    change_id = Column(Text, nullable=True)
    summary = Column(Text, default="")
    snapshot = Column(JSONB, default=dict)                 # frozen constraints/deadlines/confirmations
    confirmed_by = Column(JSONB, default=list)             # list[role]
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_rq_baseline_ws_ver", "workspace_id", "version_no", unique=True),
    )


class RqNotification(Base):
    """Targeted notification record separating creation, delivery receipt, and acknowledgement."""
    __tablename__ = "rq_notifications"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    change_id = Column(Text, nullable=True)
    conflict_id = Column(Text, nullable=True)
    rework_id = Column(Text, nullable=True)
    target_role = Column(Text, nullable=False)
    target_agent = Column(Text, nullable=True)
    impact_level = Column(Text, default="direct")          # direct | indirect | unaffected
    urgency = Column(Text, default="immediate")            # immediate | digest | suppressed
    title = Column(Text, nullable=False)
    content = Column(Text, default="")
    channel_event_id = Column(Text, nullable=True)         # OpenAgents EventRecord id if pushed
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_rq_notifs_ws_role", "workspace_id", "target_role"),
        Index("idx_rq_notifs_ws_change", "workspace_id", "change_id"),
    )


class RqConflict(Base):
    """RQ2 S3 (plan) / S4 (artifact) cross-task conflict detection & negotiation lifecycle."""
    __tablename__ = "rq_conflicts"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    conflict_type = Column(Text, default="plan")           # plan | artifact
    title = Column(Text, nullable=False)
    summary = Column(Text, default="")
    involved_roles = Column(JSONB, default=list)           # list[role]
    involved_task_ids = Column(JSONB, default=list)        # list[task_id]
    evidence = Column(JSONB, default=list)                 # list[{source, detail}]
    status = Column(Text, default="detected")              # detected | negotiating | proposed | resolved | dismissed | escalated
    positions = Column(JSONB, default=dict)                # {role: {constraint, negotiable, cost, updated_at}}
    resolution_summary = Column(Text, nullable=True)
    proposed_by = Column(Text, nullable=True)              # role or coordinator who proposed the resolution
    required_confirmers = Column(JSONB, default=list)      # list[role]
    confirmations = Column(JSONB, default=dict)            # {role: {decision, actor, comment, at}}
    verification_summary = Column(Text, nullable=True)
    detected_by = Column(Text, default="coordinator")
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("idx_rq_conflicts_ws_status", "workspace_id", "status"),
    )


class RqReworkPlan(Base):
    """RQ2 S5 change impact analysis and localized rework control."""
    __tablename__ = "rq_rework_plans"

    id = Column(Text, primary_key=True, default=_uuid)
    workspace_id = Column(UUID(as_uuid=False), nullable=False)
    trigger_type = Column(Text, default="change")          # change | conflict
    trigger_id = Column(Text, nullable=True)
    task_id = Column(Text, nullable=True)
    target_role = Column(Text, nullable=False)
    target_agent = Column(Text, nullable=True)
    impact_level = Column(Text, default="partial_invalid") # unaffected | not_started | in_progress | partial_invalid | core_invalid
    strategy = Column(Text, default="local_patch")         # keep | update_input | adjust_plan | local_patch | replan
    invalidated_parts = Column(JSONB, default=list)        # list[str]
    preserved_parts = Column(JSONB, default=list)          # list[str]
    action_summary = Column(Text, default="")
    status = Column(Text, default="pending")               # pending | in_progress | completed | verified
    verification_notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now, server_default=text("NOW()"))
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now, server_default=text("NOW()"))

    __table_args__ = (
        Index("idx_rq_reworks_ws_role", "workspace_id", "target_role"),
    )
