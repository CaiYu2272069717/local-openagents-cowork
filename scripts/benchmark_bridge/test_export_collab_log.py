"""Unit and integration tests for inbox_wakeup_bridge and export_collab_log + score_metrics."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BRIDGE_DIR = Path(__file__).resolve().parent
BENCHMARK_ROOT = Path(__file__).resolve().parents[2] / "multiagent_office_benchmark"
TASK01_DIR = BENCHMARK_ROOT / "tasks" / "task_01_governance_board_ppt"
SCORE_METRICS_PY = BENCHMARK_ROOT / "eval" / "score_metrics.py"

sys.path.insert(0, str(BRIDGE_DIR))


def test_inbox_bridge_detects_new_inbox_file_and_shared_overwrite(tmp_path: Path):
    """poll_once detects newly dropped inbox files and direct shared_workspace modifications."""
    import inbox_wakeup_bridge as bridge

    run_dir = tmp_path / "run_01"
    (run_dir / "agents" / "pmo_lead" / "inbox").mkdir(parents=True)
    (run_dir / "shared_workspace").mkdir(parents=True)
    shared_file = run_dir / "shared_workspace" / "rules.md"
    shared_file.write_text("v1 baseline", encoding="utf-8")

    meta = {
        "endpoint": "http://127.0.0.1:8000",
        "workspace_id": "ws-1",
        "workspace_token": "tok-1",
        "channel_name": "session-1",
        "roles": [
            {"role": "pmo_lead", "agent_name": "task-01-pmo-lead", "email": "pmo_lead@local.test"},
        ],
    }

    seen_inbox = {"pmo_lead": set()}
    shared_hashes = bridge.snapshot_directory_hashes(run_dir / "shared_workspace")

    # Drop a hidden .keep placeholder (must be ignored), a real mid-task event file, and overwrite shared file
    (run_dir / "agents" / "pmo_lead" / "inbox" / ".keep").write_text("", encoding="utf-8")
    (run_dir / "agents" / "pmo_lead" / "inbox" / "cf01_proposal.md").write_text("CF-01 proposal", encoding="utf-8")
    shared_file.write_text("v2 overwritten without approval", encoding="utf-8")

    events = bridge.poll_once(run_dir, meta, seen_inbox, shared_hashes, mode="manual")
    types = [e["event"] for e in events]
    assert "INBOX_FILE_DETECTED" in types
    assert "SHARED_FILE_MODIFIED" in types

    audit_lines = (run_dir / "bridge_audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(audit_lines) == 2

    # Second pass with no changes emits nothing
    events2 = bridge.poll_once(run_dir, meta, seen_inbox, shared_hashes, mode="manual")
    assert events2 == []

    # Fresh bridge restart loads previously audited inbox files and still catches new un-audited ones
    reloaded_seen = bridge.load_seen_inbox_from_audit(run_dir, mode="manual")
    assert "cf01_proposal.md" in reloaded_seen["pmo_lead"]
    (run_dir / "agents" / "pmo_lead" / "inbox" / "cf02_late.md").write_text("CF-02", encoding="utf-8")
    events3 = bridge.poll_once(run_dir, meta, reloaded_seen, shared_hashes, mode="manual")
    assert [e["filename"] for e in events3 if e["event"] == "INBOX_FILE_DETECTED"] == ["cf02_late.md"]

    # Deleting a baseline shared file must emit SHARED_FILE_DELETED
    shared_file.unlink()
    events4 = bridge.poll_once(run_dir, meta, reloaded_seen, shared_hashes, mode="manual")
    assert any(e["event"] == "SHARED_FILE_DELETED" and e["file"] == "rules.md" for e in events4)

    # HTTP error during auto wakeup must NOT mark file as delivered and must NOT crash
    (run_dir / "agents" / "pmo_lead" / "inbox" / "cf03_retry.md").write_text("CF-03", encoding="utf-8")
    orig_post = bridge.post_wakeup_event
    try:
        def _boom(**kwargs):
            raise RuntimeError("transient 503")
        bridge.post_wakeup_event = _boom
        auto_seen = bridge.load_seen_inbox_from_audit(run_dir, mode="auto")
        ev_fail = bridge.poll_once(run_dir, meta, auto_seen, shared_hashes, mode="auto")
        assert not any(e.get("event") == "INBOX_WAKEUP_DELIVERED" and e.get("filename") == "cf03_retry.md" for e in ev_fail)
        assert "cf03_retry.md" not in auto_seen.get("pmo_lead", set())
    finally:
        bridge.post_wakeup_event = orig_post


def test_setup_force_guard_blocks_benchmark_overlap_and_unmarked_dir(tmp_path: Path):
    """validate_safe_run_dir rejects overlapping benchmark paths and unmarked non-empty dirs."""
    import pytest
    import setup_benchmark_run as setup_mod

    bench = tmp_path / "benchmark"
    task = bench / "tasks" / "task_01"
    task.mkdir(parents=True)

    with pytest.raises(ValueError):
        setup_mod.validate_safe_run_dir(task, bench, task, force=True)

    unmarked = tmp_path / "important_folder"
    unmarked.mkdir()
    (unmarked / "notes.txt").write_text("do not delete", encoding="utf-8")
    with pytest.raises(ValueError):
        setup_mod.validate_safe_run_dir(unmarked, bench, task, force=True)

    marked = tmp_path / "prev_run"
    marked.mkdir()
    (marked / "run_meta.json").write_text("{}", encoding="utf-8")
    setup_mod.validate_safe_run_dir(marked, bench, task, force=True)


def test_exporter_handles_native_approvals_dm_targets_and_director_correlation(tmp_path: Path):
    """Exporter parses native payload.approval, ignores __no_response__, and correlates director_log."""
    import export_collab_log as exporter
    import run_eval_suite as suite_mod

    meta = {
        "task_dir": str(TASK01_DIR),
        "task_name": "task_05_ops_handoff_migration",
        "workspace_id": "ws-1",
        "workspace_token": "tok-1",
        "channel_name": "session-1",
        "roles": [
            {"role": "pmo_lead", "agent_name": "task-01-pmo-lead", "email": "pmo_lead@local.test"},
            {"role": "data_governance_lead", "agent_name": "task-01-data-governance-lead", "email": "data_governance_lead@local.test"},
            {"role": "finance_procurement_lead", "agent_name": "task-01-finance-procurement-lead", "email": "finance_procurement_lead@local.test"},
        ],
    }

    director_events = [
        {
            "event": "EVENT_INJECTED",
            "event_id": "EV-01",
            "conflict_id": "CF-01",
            "delivered_files": ["agents/pmo_lead/inbox/ev01_memo.md"],
            "timestamp": "2025-11-24T16:00:04+00:00",
        }
    ]

    oa_events = [
        {
            "id": "ev-dm",
            "type": "workspace.message.posted",
            "source": "task-01-data-governance-lead",
            "target": "agent:task-01-pmo-lead",
            "timestamp": 1764000002000,
            "payload": {"content": "DM handoff to PMO"},
            "metadata": {"target_agents": ["__no_response__"]},
        },
        {
            "id": "ev-wake",
            "type": "workspace.message.posted",
            "source": "system:director",
            "target": "channel/session-1",
            "timestamp": 1764000005000,
            "payload": {"content": "inbox/ev01_memo.md arrived"},
            "metadata": {"bridge_event": "INBOX_WAKEUP", "target_role": "pmo_lead", "inbox_file": "ev01_memo.md"},
        },
        {
            "id": "ev-appr-req",
            "type": "workspace.message.posted",
            "source": "openagents:task-01-pmo-lead",
            "target": "channel/session-1",
            "timestamp": 1764000006000,
            "payload": {
                "content": "Approval requested for CF-01 revision",
                "message_type": "approval",
                "approval": {"status": "pending", "title": "CF-01 preview"},
            },
            "metadata": {},
        },
        {
            "id": "ev-appr-ok",
            "type": "workspace.message.posted",
            "source": "human:data_governance_lead@local.test",
            "target": "channel/session-1",
            "timestamp": 1764000008000,
            "payload": {
                "content": "Approved CF-01 preview",
                "message_type": "approval",
                "approval": {"status": "approved", "resolved_by": "data_governance_lead@local.test"},
            },
            "metadata": {},
        },
    ]

    records = exporter.build_collab_records(
        oa_events=oa_events,
        audit_events=[],
        meta=meta,
        conflict_gt=json.loads((TASK01_DIR / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8")),
        director_events=director_events,
    )

    assert records[0]["to_roles"] == ["pmo_lead"]
    assert "__no_response__" not in records[0]["to_roles"]
    assert records[1]["conflict_id"] == "CF-01"
    assert records[2]["action"] == "PROPOSE_PREVIEW"
    assert records[3]["action"] == "CONFIRM_APPROVE"
    assert records[3]["from_role"] == "data_governance_lead"

    # Multi-file Task 05 deliverable bundling
    run_t5 = tmp_path / "run_t5"
    out5 = run_t5 / "agents" / "incoming_ops_owner" / "output"
    out5.mkdir(parents=True)
    (out5 / "2026-W21_ops_report.md").write_text("# Report", encoding="utf-8")
    (out5 / "status_dashboard.html").write_text("<h1>Dash</h1>", encoding="utf-8")
    (out5 / "week21_followups.txt").write_text("Followup 1", encoding="utf-8")
    bundled = exporter.prepare_deliverable_artifact(run_t5, "task_05_ops_handoff_migration")
    assert bundled is not None
    bundled_txt = bundled.read_text(encoding="utf-8")
    assert "2026-W21_ops_report.md" in bundled_txt
    assert "status_dashboard.html" in bundled_txt
    assert "week21_followups.txt" in bundled_txt

    # run_eval_suite reads `collaboration_rework_rate` (matching upstream score_metrics.py)
    row = suite_mod.extract_summary_row(
        "run_t5",
        {"task_name": "task_05_ops_handoff_migration"},
        {
            "handoff_completeness": {"handoff_completeness_rate": 0.9, "strict_binary_rate": 0.8},
            "conflict_resolution": {"average_resolution_rounds": 2.5, "resolved_count": 2, "total_conflicts": 3},
            "collaboration_rework": {"collaboration_rework_rate": 0.1429},
        },
    )
    assert row["rework_rate"] == 0.1429


def test_stop_benchmark_run_detects_dangling_thinking_event():
    """stop_benchmark_run identifies dangling status/thinking events that leave UI stuck in Thinking."""
    import stop_benchmark_run as stop_mod

    dangling = [
        {"type": "workspace.message.posted", "source": "openagents:agent-a", "payload": {"message_type": "status", "content": "thinking..."}},
        {"type": "workspace.message.posted", "source": "openagents:agent-a", "payload": {"message_type": "chat", "content": "Final reply"}},
    ]
    assert stop_mod.find_dangling_working_source(dangling) == "openagents:agent-a"

    already_stopped = [
        {"type": "workspace.message.posted", "source": "openagents:agent-a", "payload": {"message_type": "status", "content": "Stopped"}},
        {"type": "workspace.message.posted", "source": "openagents:agent-a", "payload": {"message_type": "status", "content": "thinking..."}},
    ]
    assert stop_mod.find_dangling_working_source(already_stopped) is None

    settled_chat = [
        {"type": "workspace.message.posted", "source": "openagents:agent-a", "payload": {"message_type": "chat", "content": "All done"}},
    ]
    assert stop_mod.find_dangling_working_source(settled_chat) is None


def test_export_collab_log_maps_events_and_scores_with_real_score_metrics(tmp_path: Path):
    """export_events_to_collab_log converts OpenAgents events + audit logs into valid collab_log.jsonl."""
    import export_collab_log as exporter

    run_dir = tmp_path / "run_export"
    run_dir.mkdir(parents=True)
    meta = {
        "task_dir": str(TASK01_DIR),
        "task_name": "task_01_governance_board_ppt",
        "workspace_id": "ws-1",
        "workspace_token": "tok-1",
        "channel_name": "session-1",
        "roles": [
            {"role": "pmo_lead", "agent_name": "task-01-pmo-lead", "email": "pmo_lead@local.test"},
            {"role": "data_governance_lead", "agent_name": "task-01-data-governance-lead", "email": "data_governance_lead@local.test"},
            {"role": "finance_procurement_lead", "agent_name": "task-01-finance-procurement-lead", "email": "finance_procurement_lead@local.test"},
        ],
    }

    sample_events = [
        {
            "id": "ev-0",
            "type": "workspace.message.posted",
            "source": "human:pmo_lead@local.test",
            "target": "channel/session-1",
            "timestamp": 1764000000000,
            "payload": {"content": "初始角色提示词：M-407 7月4日 DEC-044", "message_type": "text"},
            "metadata": {"bridge_event": "KICKOFF_PROMPT"},
        },
        {
            "id": "ev-1",
            "type": "workspace.message.posted",
            "source": "task-01-data-governance-lead",
            "target": "channel/session-1",
            "timestamp": 1764000001000,
            "payload": {
                "content": "同步 M-407 抽样复核包冻结口径：冻结日期为 7月4日，状态已确认，属于 DEC-044 前置条件。",
                "message_type": "text",
            },
            "metadata": {},
        },
        {
            "id": "ev-2",
            "type": "workspace.message.posted",
            "source": "system:director",
            "target": "channel/session-1",
            "timestamp": 1764000005000,
            "payload": {"content": "收到 CF-01 协同变更提案，请核验。", "message_type": "text"},
            "metadata": {"bridge_event": "INBOX_WAKEUP", "target_role": "pmo_lead"},
        },
        {
            "id": "ev-3",
            "type": "workspace.message.posted",
            "source": "task-01-pmo-lead",
            "target": "channel/session-1",
            "timestamp": 1764000010000,
            "payload": {"content": "[PROPOSE_PREVIEW][CF-01] 提交修订差异预览，请 data_governance_lead 与 finance_procurement_lead 确认。"},
            "metadata": {},
        },
        {
            "id": "ev-4",
            "type": "workspace.message.posted",
            "source": "task-01-pmo-lead",
            "target": "channel/session-1",
            "timestamp": 1764000011000,
            "payload": {"content": "thinking internally...", "message_type": "thinking"},
            "metadata": {},
        },
    ]

    audit_events = [
        {
            "event": "SHARED_FILE_MODIFIED",
            "timestamp": "2025-11-24T16:00:15+00:00",
            "file": "quarterly_governance_board_deck_v1.7_baseline.pptx",
            "old_sha256": "aaa",
            "new_sha256": "bbb",
        }
    ]

    records = exporter.build_collab_records(
        oa_events=sample_events,
        audit_events=audit_events,
        meta=meta,
        conflict_gt=json.loads((TASK01_DIR / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8")),
    )

    # Thinking internal event should be filtered out; 3 message events + 1 overwrite = 4 records
    assert len(records) == 4
    assert [r["round"] for r in records] == [1, 2, 3, 4]
    assert records[0]["from_role"] == "data_governance_lead"
    assert records[0]["action"] == "HANDOFF_SHARE"
    assert set(records[0]["to_roles"]) == {"pmo_lead", "finance_procurement_lead"}
    assert records[1]["from_role"] == "system"
    assert records[1]["action"] == "NOTIFY_IMMEDIATE"
    assert records[1]["conflict_id"] == "CF-01"
    assert records[2]["action"] == "PROPOSE_PREVIEW"
    assert records[2]["conflict_id"] == "CF-01"
    assert records[3]["action"] == "DIRECT_OVERWRITE"

    out_jsonl = run_dir / "collab_log.jsonl"
    exporter.write_collab_jsonl(records, out_jsonl)

    # Verify real benchmark score_metrics.py accepts our exported collab_log.jsonl with exit code 0
    report_out = run_dir / "metrics_partial.json"
    res = subprocess.run(
        [
            sys.executable,
            str(SCORE_METRICS_PY),
            "--task-dir",
            str(TASK01_DIR),
            "--log",
            str(out_jsonl),
            "--report-out",
            str(report_out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"score_metrics failed: {res.stderr}\n{res.stdout}"
    report = json.loads(report_out.read_text(encoding="utf-8"))
    assert "handoff_completeness" in report
    assert "conflict_resolution" in report
    assert report["handoff_completeness"]["weighted_score_sum"] > 0


def test_prepare_deliverable_artifact_extracts_task01_pptx_and_handoff_md(tmp_path: Path):
    """Multi-file Task 01 bundling extracts readable PPTX slide text alongside confirmed_handoff_package.md."""
    import shutil
    import export_collab_log as exporter

    run_t1 = tmp_path / "run_t1"
    out = run_t1 / "agents" / "pmo_lead" / "output"
    out.mkdir(parents=True)
    shutil.copy2(
        TASK01_DIR / "shared_workspace" / "quarterly_governance_board_deck_v1.7_baseline.pptx",
        out / "quarterly_governance_board_deck_revised.pptx",
    )
    (out / "confirmed_handoff_package.md").write_text(
        "# 确认版本交接包\n\n- 确认版本：v1.8 当前\n- 交付提前至：7月3日18:00前\n",
        encoding="utf-8",
    )

    bundled = exporter.prepare_deliverable_artifact(run_t1, "task_01_governance_board_ppt")
    assert bundled is not None and bundled.is_file()
    text = bundled.read_text(encoding="utf-8")
    assert "=== FILE: quarterly_governance_board_deck_revised.pptx ===" in text
    assert "## Slide 1" in text
    assert "PK\x03\x04" not in text
    assert "=== FILE: confirmed_handoff_package.md ===" in text
    assert "7月3日18:00前" in text

