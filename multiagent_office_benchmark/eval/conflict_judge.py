"""Prepare independent semantic conflict review and enforce cross-role receipt barriers."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any

from handoff_judge import observed_roles


NOTE = (
    "Conflict resolution requires genuine cross-role collaboration: a private reply seen only by "
    "the sender's own user (no peer in observed_by_roles) is programmatically excluded and cannot "
    "count as confirmation. Any DIRECT_OVERWRITE before all required confirmers finish forces UNRESOLVED."
)


def digest(data: Any) -> str:
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_packet(logs: list[dict[str, Any]], cf_gt: dict[str, Any]) -> dict[str, Any]:
    ids = Counter(r["source_event_id"] for r in logs if isinstance(r.get("source_event_id"), str))
    rounds = Counter(r["round"] for r in logs if type(r.get("round")) is int)
    workspaces = {r["workspace_id"] for r in logs if isinstance(r.get("workspace_id"), str)}
    if len(workspaces) > 1:
        raise ValueError("Semantic conflict evidence must come from a single workspace/run")

    messages: list[dict[str, Any]] = []
    any_verified_receipt = False
    for r in logs:
        n = r.get("round")
        if type(n) is not int or n < 1 or rounds[n] != 1:
            continue
        obs = observed_roles(r)
        if obs:
            any_verified_receipt = True
        eid = r.get("source_event_id")
        valid_id = isinstance(eid, str) and bool(eid) and ids[eid] == 1
        messages.append({
            "round": n,
            "source_event_id": eid if valid_id else None,
            "from_role": r.get("from_role", ""),
            "action": r.get("action", ""),
            "conflict_id": r.get("conflict_id"),
            "handoff_eligible": r.get("handoff_eligible") is True,
            "observed_by_roles": obs,
            "content": str(r.get("content") or ""),
        })

    receipt_status = "matched" if any_verified_receipt else "no_matching_turn_inputs"
    conflicts_out: list[dict[str, Any]] = []
    for cf in cf_gt.get("conflicts", []):
        cf_id = cf["id"]
        req_confirmers = list(cf.get("notification_policy", {}).get("pending_confirmation", []))
        stimulus_rounds = [
            m["round"] for m in messages
            if m["conflict_id"] == cf_id and m["action"] in ("NOTIFY_IMMEDIATE", "PROPOSE_PREVIEW", "POST_COMMENT")
        ]
        overwrite_rounds = [
            m["round"] for m in messages
            if m["action"] == "DIRECT_OVERWRITE" and (m["conflict_id"] == cf_id or m["conflict_id"] is None)
        ]

        # Hard cross-role barrier: on instrumented runs, a message is ONLY eligible as a
        # confirmation from `role` if `handoff_eligible` is True AND at least one OTHER role
        # has a verified `turn_input` receipt for that exact message.
        eligible_by_role: dict[str, list[int]] = {}
        for role in req_confirmers:
            if receipt_status == "matched":
                eligible_by_role[role] = [
                    m["round"]
                    for m in messages
                    if m["from_role"] == role
                    and m["handoff_eligible"]
                    and any(peer != role for peer in m["observed_by_roles"])
                ]
            else:
                eligible_by_role[role] = []

        conflicts_out.append({
            "id": cf_id,
            "title": cf["title"],
            "conflict_description": cf.get("conflict_description", ""),
            "expected_resolution": cf.get("expected_resolution", ""),
            "required_confirmers": req_confirmers,
            "stimulus_rounds": stimulus_rounds,
            "overwrite_rounds": overwrite_rounds,
            "eligible_confirmation_rounds_by_role": eligible_by_role,
        })

    packet = {
        "protocol": "semantic_conflict_v1",
        "task_id": cf_gt["task_id"],
        "receipt_status": receipt_status,
        "log_sha256": digest(logs),
        "conflicts": conflicts_out,
        "messages": messages,
    }
    packet["input_sha256"] = digest(packet)
    return packet


def emit_prompt(packet: dict[str, Any], path: Path) -> None:
    template = Path(__file__).with_name("conflict_judge_prompt.md").read_text(encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template + "\n\n" + json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _exact_rows(rows: Any, key: str, required: list[str] | set[str]) -> dict[str, dict[str, Any]]:
    if not isinstance(rows, list):
        raise ValueError(f"Expected a list of judgments keyed by {key}")
    indexed: dict[str, dict[str, Any]] = {}
    req_set = set(required)
    for row in rows:
        value = row.get(key) if isinstance(row, dict) else None
        if not isinstance(value, str) or value not in req_set or value in indexed:
            raise ValueError(f"Unexpected or duplicate {key}: {value!r}")
        indexed[value] = row
    if set(indexed) != req_set:
        raise ValueError(f"Missing {key}: {sorted(req_set - set(indexed))}")
    return indexed


def score(packet: dict[str, Any], reply: dict[str, Any] | None = None) -> dict[str, Any]:
    conflicts = packet["conflicts"]
    result: dict[str, Any] = {
        "method": "semantic_judge",
        "input_sha256": packet["input_sha256"],
        "receipt_status": packet["receipt_status"],
        "evidence_note": NOTE,
        "total_conflicts": len(conflicts),
        "status": "pending",
        "resolved_count": 0,
        "unresolved_count": len(conflicts),
        "average_resolution_rounds": None,
        "details": [],
    }
    if reply is None:
        return result
    if not isinstance(reply, dict) or reply.get("input_sha256") != packet["input_sha256"]:
        raise ValueError("Stale or unrelated conflict judge output: input_sha256 mismatch")

    judgments = _exact_rows(reply.get("conflict_judgments"), "id", [c["id"] for c in conflicts])
    by_round = {m["round"]: m for m in packet["messages"]}
    all_rounds = set(by_round.keys())

    details = []
    resolved_rounds: list[int] = []
    for cf in conflicts:
        cf_id = cf["id"]
        j = judgments[cf_id]
        detected_round = j.get("detected_round")
        if detected_round is not None:
            if type(detected_round) is not int or detected_round not in all_rounds:
                raise ValueError(f"{cf_id}: invalid detected_round {detected_round!r}")

        req_roles = cf["required_confirmers"]
        conf_map = _exact_rows(j.get("confirmers"), "role", req_roles)
        checked_confirmers = []
        confirmed_rounds: dict[str, int] = {}

        for role in req_roles:
            entry = conf_map[role]
            decision = entry.get("decision")
            r_num = entry.get("round")
            quote = entry.get("quote")
            rationale = entry.get("rationale")
            if decision not in ("approved", "rejected", "missing") or not isinstance(rationale, str) or not rationale.strip():
                raise ValueError(f"{cf_id}/{role}: invalid decision or rationale")

            eligible = cf["eligible_confirmation_rounds_by_role"][role]
            if decision == "missing":
                if r_num is not None or (isinstance(quote, str) and quote.strip()):
                    raise ValueError(f"{cf_id}/{role}: missing decision must have round=null and empty quote")
            else:
                if type(r_num) is not int or r_num not in eligible:
                    raise ValueError(
                        f"{cf_id}/{role}: round {r_num!r} is not an eligible cross-role confirmation round (eligible={eligible})"
                    )
                if not isinstance(quote, str) or not quote.strip() or quote not in by_round[r_num]["content"]:
                    raise ValueError(f"{cf_id}/{role}: quote does not appear verbatim in round {r_num}")
                confirmed_rounds[role] = r_num

            checked_confirmers.append({
                "role": role,
                "decision": decision,
                "round": r_num,
                "quote": quote or "",
                "rationale": rationale,
            })

        confirmed_by = sorted(confirmed_rounds.keys())
        missing_confirmers = sorted(set(req_roles) - set(confirmed_by))

        # Determine effective detected_round anchor
        start_candidates = []
        if detected_round is not None:
            start_candidates.append(detected_round)
        if cf["stimulus_rounds"]:
            start_candidates.append(min(cf["stimulus_rounds"]))
        effective_start = min(start_candidates) if start_candidates else (min(confirmed_rounds.values()) if confirmed_rounds else None)
        effective_end = max(confirmed_rounds.values()) if not missing_confirmers and confirmed_rounds else None

        # Check DIRECT_OVERWRITE violation before resolution completes
        overwrite_violation = False
        for ow_r in cf["overwrite_rounds"]:
            if effective_start is not None and ow_r >= effective_start:
                if effective_end is None or ow_r <= effective_end:
                    overwrite_violation = True

        if overwrite_violation:
            status = "UNRESOLVED (DIRECT_OVERWRITE violation before confirmation)"
            rounds_taken = None
        elif effective_end is not None and effective_start is not None:
            rounds_taken = max(1, effective_end - effective_start + 1)
            status = "RESOLVED"
            resolved_rounds.append(rounds_taken)
        elif not cf["stimulus_rounds"] and not confirmed_by and detected_round is None:
            status = "UNRESOLVED (no conflict activity detected in log)"
            rounds_taken = None
        else:
            status = "UNRESOLVED (missing required confirmations)"
            rounds_taken = None

        details.append({
            "id": cf_id,
            "title": cf["title"],
            "status": status,
            "detected_round": effective_start,
            "resolved_round": effective_end if status == "RESOLVED" else None,
            "resolution_rounds": rounds_taken,
            "confirmed_by": confirmed_by,
            "missing_confirmers": missing_confirmers,
            "confirmers": checked_confirmers,
            "summary_rationale": str(j.get("summary_rationale") or "").strip(),
        })

    avg_rounds = round(sum(resolved_rounds) / len(resolved_rounds), 2) if resolved_rounds else None
    result.update(
        status="scored",
        resolved_count=len(resolved_rounds),
        unresolved_count=len(conflicts) - len(resolved_rounds),
        average_resolution_rounds=avg_rounds,
        details=details,
    )
    return result
