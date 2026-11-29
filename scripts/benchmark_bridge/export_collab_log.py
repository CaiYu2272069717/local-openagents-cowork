"""Export OpenAgents Workspace collaboration events + bridge audit logs to `collab_log.jsonl`.

Outputs JSONL strictly conforming to `multiagent_office_benchmark/eval/LOG_FORMAT.md`
so `eval/score_metrics.py` can score Handoff Completeness, Conflict Resolution Rounds,
and prepare the Rework Rate LLM judge prompt with zero manual cleanup.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_BENCHMARK_ROOT = Path(__file__).resolve().parents[2] / "multiagent_office_benchmark"

IGNORED_MESSAGE_TYPES = {"thinking", "status", "todos", "tool_call", "tool_result", "heartbeat"}
SYNTHETIC_TARGETS = {"__no_response__", "none", ""}
STANDARD_ACTIONS = {
    "HANDOFF_SHARE",
    "PROPOSE_PREVIEW",
    "POST_COMMENT",
    "NOTIFY_IMMEDIATE",
    "NOTIFY_DIGEST",
    "CONFIRM_APPROVE",
    "CONFIRM_REJECT",
    "MERGE_FINAL",
    "DIRECT_OVERWRITE",
}
ACTION_TAG_RE = re.compile(
    r"\b(HANDOFF_SHARE|PROPOSE_PREVIEW|POST_COMMENT|NOTIFY_IMMEDIATE|NOTIFY_DIGEST|"
    r"CONFIRM_APPROVE|CONFIRM_REJECT|MERGE_FINAL|DIRECT_OVERWRITE)\b"
)
CONFLICT_ID_RE = re.compile(r"\b(CF-\d{2})\b", re.IGNORECASE)
HANDOFF_ID_RE = re.compile(r"\b(HI-\d{2})\b", re.IGNORECASE)

# Canonical final deliverables per benchmark task (relative to run_dir/agents/<finalizer>/output/)
TASK_DELIVERABLES: dict[str, tuple[str, list[str]]] = {
    "task_01_governance_board_ppt": ("pmo_lead", ["quarterly_governance_board_deck_revised.pptx"]),
    "task_02_prd_system_breakdown": ("product_manager", ["implementation_task_breakdown.md"]),
    "task_03_handbook_policy_revision": ("hr_policy_owner", ["handbook_update_state.json"]),
    "task_04_warranty_cost_allocation": ("finance_recovery_lead", ["warranty_recovery_allocation.xlsx"]),
    "task_05_ops_handoff_migration": (
        "incoming_ops_owner",
        ["2026-W21_ops_report.md", "status_dashboard.html", "week21_followups.txt"],
    ),
}


def ts_to_iso_and_ms(raw_ts: Any) -> tuple[str, int]:
    if isinstance(raw_ts, (int, float)):
        ms = int(raw_ts if raw_ts > 1e11 else raw_ts * 1000)
        iso = datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat()
        return iso, ms
    if isinstance(raw_ts, str) and raw_ts.strip():
        dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ms = int(dt.timestamp() * 1000)
        return dt.astimezone(timezone.utc).isoformat(), ms
    now = datetime.now(timezone.utc)
    return now.isoformat(), int(now.timestamp() * 1000)


def fetch_all_openagents_events(endpoint: str, workspace_id: str, workspace_token: str) -> list[dict[str, Any]]:
    all_events: list[dict[str, Any]] = []
    after: str | None = None
    while True:
        params = {"network": workspace_id, "sort": "asc", "limit": "500"}
        if after:
            params["after"] = after
        url = f"{endpoint.rstrip('/')}/v1/events?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "X-Workspace-Token": workspace_token},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        data = body.get("data") or {}
        batch = data.get("events") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        if not batch:
            break
        all_events.extend(batch)
        if len(batch) < 500:
            break
        after = batch[-1].get("id")
        if not after:
            break
    return all_events


def build_identity_lookup(meta: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    lookup: dict[str, str] = {}
    all_roles: list[str] = []
    for entry in meta.get("roles", []):
        role = entry["role"]
        all_roles.append(role)
        lookup[role.lower()] = role
        if entry.get("agent_name"):
            an = entry["agent_name"].lower()
            lookup[an] = role
            lookup[f"agent:{an}"] = role
            lookup[f"openagents:{an}"] = role
        if entry.get("email"):
            em = entry["email"].lower()
            lookup[em] = role
            lookup[f"human:{em}"] = role
    return lookup, all_roles


def resolve_role(raw_id: str | None, lookup: dict[str, str]) -> str:
    if not raw_id:
        return "system"
    low = raw_id.strip().lower()
    if low.startswith("system"):
        return "system"
    if low in lookup:
        return lookup[low]
    if ":" in low:
        suffix = low.split(":", 1)[1]
        if suffix in lookup:
            return lookup[suffix]
    return raw_id.strip()


def build_director_index(director_events: list[dict[str, Any]] | None) -> tuple[dict[str, str], list[tuple[int, str]]]:
    """Build filename -> conflict_id map and chronological (ts_ms, conflict_id) injections."""
    file_to_cf: dict[str, str] = {}
    injected_timeline: list[tuple[int, str]] = []
    for rec in director_events or []:
        if rec.get("event") != "EVENT_INJECTED":
            continue
        cf_id = rec.get("conflict_id")
        if not cf_id:
            continue
        _, ts_ms = ts_to_iso_and_ms(rec.get("timestamp"))
        injected_timeline.append((ts_ms, str(cf_id).upper()))
        for rel in rec.get("delivered_files") or []:
            fname = Path(str(rel)).name
            file_to_cf[fname] = str(cf_id).upper()
    injected_timeline.sort(key=lambda x: x[0])
    return file_to_cf, injected_timeline


def infer_conflict_id(
    content: str,
    metadata: dict[str, Any],
    conflict_gt: dict[str, Any] | None,
    file_to_cf: dict[str, str],
) -> str | None:
    if metadata.get("conflict_id"):
        return str(metadata["conflict_id"]).upper()
    inbox_file = metadata.get("inbox_file")
    if inbox_file and str(inbox_file) in file_to_cf:
        return file_to_cf[str(inbox_file)]
    m = CONFLICT_ID_RE.search(content)
    if m:
        return m.group(1).upper()
    if conflict_gt:
        for cf in conflict_gt.get("conflicts", []):
            cf_id = cf.get("id")
            if cf_id and cf_id in content:
                return cf_id
            title = cf.get("title", "")
            if title and len(title) >= 6 and title in content:
                return cf_id
    return None


def parse_approval_event(
    payload: dict[str, Any],
    default_from_role: str,
    lookup: dict[str, str],
) -> tuple[str | None, str]:
    """Parse native OpenAgents `payload.message_type == 'approval'` events."""
    if str(payload.get("message_type") or "").lower() != "approval":
        return None, default_from_role
    appr = payload.get("approval")
    if not isinstance(appr, dict):
        return "PROPOSE_PREVIEW", default_from_role
    status = str(appr.get("status") or "pending").lower()
    if status == "approved":
        actor = resolve_role(appr.get("resolved_by"), lookup) if appr.get("resolved_by") else default_from_role
        return "CONFIRM_APPROVE", actor
    if status in ("rejected", "denied", "declined"):
        actor = resolve_role(appr.get("resolved_by"), lookup) if appr.get("resolved_by") else default_from_role
        return "CONFIRM_REJECT", actor
    return "PROPOSE_PREVIEW", default_from_role


def infer_action(ev_type: str, content: str, metadata: dict[str, Any]) -> str:
    if metadata.get("action") in STANDARD_ACTIONS:
        return str(metadata["action"])
    if metadata.get("bridge_event") == "INBOX_WAKEUP":
        return "NOTIFY_IMMEDIATE"
    if "approval.requested" in ev_type:
        return "PROPOSE_PREVIEW"
    if "approval.approved" in ev_type:
        return "CONFIRM_APPROVE"
    if "approval.rejected" in ev_type:
        return "CONFIRM_REJECT"
    m = ACTION_TAG_RE.search(content)
    if m:
        return m.group(1)
    return "HANDOFF_SHARE"


def resolve_targets(
    from_role: str,
    raw_target: str | None,
    content: str,
    metadata: dict[str, Any],
    lookup: dict[str, str],
    all_roles: list[str],
) -> list[str]:
    targets: list[str] = []

    # 1) Direct DM target (`agent:<name>`, `human:<email>`, or direct known identity)
    if raw_target:
        t_low = raw_target.strip().lower()
        if not t_low.startswith("channel/"):
            resolved = resolve_role(raw_target, lookup)
            if resolved in all_roles and resolved != from_role:
                return [resolved]

    # 2) Explicit bridge target_role
    if metadata.get("target_role"):
        r = resolve_role(str(metadata["target_role"]), lookup)
        if r in all_roles and r != from_role:
            targets.append(r)

    # 3) Explicit target_agents (filter synthetic routing markers like __no_response__)
    for ta in metadata.get("target_agents") or []:
        if str(ta).strip().lower() in SYNTHETIC_TARGETS:
            continue
        r = resolve_role(str(ta), lookup)
        if r in all_roles and r not in targets and r != from_role:
            targets.append(r)

    # 4) Explicit @mentions in content
    if not targets:
        content_low = content.lower()
        for token, role in lookup.items():
            if role == from_role:
                continue
            if f"@{token}" in content_low and role not in targets:
                targets.append(role)

    # 5) Shared channel broadcast reaches all other workspace roles
    if not targets:
        targets = [r for r in all_roles if r != from_role] or ["all"]
    return targets


def build_collab_records(
    oa_events: list[dict[str, Any]],
    audit_events: list[dict[str, Any]],
    meta: dict[str, Any],
    conflict_gt: dict[str, Any] | None = None,
    director_events: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    lookup, all_roles = build_identity_lookup(meta)
    file_to_cf, injected_timeline = build_director_index(director_events)
    staged: list[tuple[int, dict[str, Any]]] = []

    for ev in oa_events:
        ev_type = str(ev.get("type") or "")
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        metadata = ev.get("metadata") if isinstance(ev.get("metadata"), dict) else {}
        msg_type = str(payload.get("message_type") or "").lower()
        if msg_type in IGNORED_MESSAGE_TYPES:
            continue
        if metadata.get("bridge_event") == "KICKOFF_PROMPT":
            continue
        if ev_type not in ("workspace.message.posted", "approval.requested", "approval.approved", "approval.rejected"):
            continue
        content = str(payload.get("content") or payload.get("text") or payload.get("summary") or "").strip()
        if not content:
            continue

        iso, ts_ms = ts_to_iso_and_ms(ev.get("timestamp") or ev.get("created_at"))
        from_role = resolve_role(ev.get("source"), lookup)

        appr_action, from_role = parse_approval_event(payload, from_role, lookup)
        action = appr_action or infer_action(ev_type, content, metadata)
        to_roles = resolve_targets(from_role, ev.get("target"), content, metadata, lookup, all_roles)
        conflict_id = infer_conflict_id(content, metadata, conflict_gt, file_to_cf)
        handoff_ids = sorted(set(m.upper() for m in HANDOFF_ID_RE.findall(content)))

        staged.append(
            (
                ts_ms,
                {
                    "timestamp": iso,
                    "from_role": from_role,
                    "to_roles": to_roles,
                    "action": action,
                    "conflict_id": conflict_id,
                    "handoff_ids": handoff_ids,
                    "content": content,
                },
            )
        )

    for aud in audit_events:
        if aud.get("event") not in ("SHARED_FILE_MODIFIED", "SHARED_FILE_DELETED"):
            continue
        iso, ts_ms = ts_to_iso_and_ms(aud.get("timestamp"))
        rel_file = aud.get("file", "unknown")
        verb = "deleted" if aud.get("event") == "SHARED_FILE_DELETED" else "directly modified in place"

        # Prefer director-injected conflict active at ts_ms; fall back to latest tagged event before ts_ms
        active_cf = None
        for inj_ms, inj_cf in reversed(injected_timeline):
            if inj_ms <= ts_ms:
                active_cf = inj_cf
                break
        if active_cf is None:
            for prev_ms, prev_rec in reversed(staged):
                if prev_ms <= ts_ms and prev_rec.get("conflict_id"):
                    active_cf = prev_rec["conflict_id"]
                    break

        tag = "" if active_cf else " [UNATTRIBUTED_OVERWRITE]"
        content = (
            f"[AUDIT]{tag} shared_workspace/{rel_file} was {verb} "
            f"(sha256 {str(aud.get('old_sha256', ''))[:10]} -> {str(aud.get('new_sha256', 'DELETED'))[:10]})."
        )
        staged.append(
            (
                ts_ms,
                {
                    "timestamp": iso,
                    "from_role": "system",
                    "to_roles": all_roles or ["all"],
                    "action": "DIRECT_OVERWRITE",
                    "conflict_id": active_cf,
                    "handoff_ids": [],
                    "content": content,
                },
            )
        )

    staged.sort(key=lambda item: item[0])
    records: list[dict[str, Any]] = []
    for idx, (_, rec) in enumerate(staged, start=1):
        records.append({"round": idx, **rec})
    return records


def write_collab_jsonl(records: list[dict[str, Any]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(rec, ensure_ascii=False) for rec in records]
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def prepare_deliverable_artifact(run_dir: Path, task_name: str) -> Path | None:
    """Return deliverable path for single-file tasks, or bundle all files for multi-file tasks (e.g. Task 05)."""
    spec = TASK_DELIVERABLES.get(task_name)
    if not spec:
        return None
    finalizer_role, filenames = spec
    out_dir = run_dir / "agents" / finalizer_role / "output"
    if len(filenames) == 1:
        candidate = out_dir / filenames[0]
        return candidate if candidate.is_file() else None

    found = [out_dir / f for f in filenames if (out_dir / f).is_file()]
    if not found:
        return None
    sections: list[str] = []
    for fname in filenames:
        p = out_dir / fname
        if p.is_file():
            sections.append(f"=== FILE: {fname} ===\n\n{p.read_text(encoding='utf-8', errors='replace')}\n")
        else:
            sections.append(f"=== FILE: {fname} ===\n\n[MISSING DELIVERABLE FILE]\n")
    bundled = run_dir / "combined_deliverables_for_judge.md"
    bundled.write_text("\n".join(sections), encoding="utf-8")
    return bundled


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Export OpenAgents workspace events to benchmark collab_log.jsonl.")
    parser.add_argument("--run-dir", required=True, help="Run directory containing openagents_run.json")
    parser.add_argument("--out", default="", help="Output jsonl path (default: <run_dir>/collab_log.jsonl)")
    parser.add_argument("--run-score", action="store_true", help="Also run score_metrics.py immediately")
    parser.add_argument("--benchmark-root", default=str(DEFAULT_BENCHMARK_ROOT))
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    meta = json.loads((run_dir / "openagents_run.json").read_text(encoding="utf-8"))
    task_dir = Path(meta["task_dir"])

    conflict_gt_path = task_dir / "ground_truth" / "conflict_points.json"
    conflict_gt = json.loads(conflict_gt_path.read_text(encoding="utf-8")) if conflict_gt_path.is_file() else None

    oa_events = fetch_all_openagents_events(meta["endpoint"], meta["workspace_id"], meta["workspace_token"])
    audit_events = _load_jsonl(run_dir / "bridge_audit.jsonl")
    director_events = _load_jsonl(run_dir / "director_log.jsonl")

    records = build_collab_records(oa_events, audit_events, meta, conflict_gt, director_events=director_events)
    out_path = Path(args.out).resolve() if args.out else (run_dir / "collab_log.jsonl")
    write_collab_jsonl(records, out_path)
    print(f"[OK] Exported {len(records)} collaboration records -> {out_path}")

    if args.run_score:
        score_py = Path(args.benchmark_root).resolve() / "eval" / "score_metrics.py"
        cmd = [
            sys.executable,
            str(score_py),
            "--task-dir",
            str(task_dir),
            "--log",
            str(out_path),
            "--report-out",
            str(run_dir / "metrics_partial.json"),
        ]
        artifact = prepare_deliverable_artifact(run_dir, meta["task_name"])
        if artifact:
            cmd.extend(["--artifact", str(artifact), "--emit-judge-prompt", str(run_dir / "judge_prompt.md")])
            print(f"[INFO] Prepared final deliverable for judge: {artifact}")
        else:
            print("[WARN] Expected final deliverable not found in finalizer output/; scoring log-only metrics.")
        res = subprocess.run(cmd, check=False)
        return res.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
