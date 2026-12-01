"""TDD tests for semantic conflict judging with cross-role receipt verification."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "multiagent_office_benchmark" / "eval"
BRIDGE_DIR = Path(__file__).resolve().parent
TASK01_DIR = REPO_ROOT / "multiagent_office_benchmark" / "tasks" / "task_01_governance_board_ppt"

sys.path.insert(0, str(EVAL_DIR))
sys.path.insert(0, str(BRIDGE_DIR))


def _make_record(
    round_num: int,
    from_role: str,
    content: str,
    observed_by: list[str],
    *,
    action: str = "HANDOFF_SHARE",
    conflict_id: str | None = None,
    handoff_eligible: bool = True,
    ts_ms: int | None = None,
) -> dict:
    ts = ts_ms if ts_ms is not None else 1796111000000 + round_num * 1000
    ws_id = "ws-conflict-test"
    eid = f"ev-{round_num}"
    receipts = [
        {
            "role": r,
            "agent_name": f"agent-{r}",
            "workspace_id": ws_id,
            "message_id": eid,
            "purpose": "turn_input",
            "timestamp": ts + 500,
        }
        for r in observed_by
    ]
    return {
        "round": round_num,
        "timestamp": f"2026-12-01T08:00:{round_num:02d}+00:00",
        "from_role": from_role,
        "to_roles": [r for r in ("pmo_lead", "data_governance_lead", "finance_procurement_lead") if r != from_role],
        "workspace_id": ws_id,
        "source_identity": f"openagents:agent-{from_role}",
        "source_timestamp": ts,
        "source_event_id": eid,
        "sent_to_roles": observed_by,
        "observed_by_roles": observed_by,
        "turn_input_receipts": receipts,
        "handoff_eligible": handoff_eligible,
        "action": action,
        "conflict_id": conflict_id,
        "handoff_ids": [],
        "content": content,
    }


def test_private_dm_reply_cannot_count_as_cross_role_conflict_confirmation():
    """Private DM replies (no peer in observed_by_roles) are excluded from eligible confirmation rounds."""
    import conflict_judge as cj

    cf_gt = json.loads((TASK01_DIR / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8"))
    logs = [
        _make_record(1, "finance_procurement_lead", "inbox arrived", ["finance_procurement_lead"], action="NOTIFY_IMMEDIATE", conflict_id="CF-02", handoff_eligible=False),
        # Finance replies ONLY in own private DM (observed_by_roles=[]) -> NOT cross-role!
        _make_record(2, "finance_procurement_lead", "我已按 EV-02 正式变更更新预览，不采纳提案 A/B", []),
        # PMO replies ONLY in own private DM (observed_by_roles=[]) -> NOT cross-role!
        _make_record(3, "pmo_lead", "我已按 EV-02 正式变更更新 PPT，不采纳提案 A/B", []),
        # One real cross-role message so receipt_status == "matched"
        _make_record(4, "pmo_lead", "同步版本 v1.8 当前", ["data_governance_lead"]),
    ]

    packet = cj.build_packet(logs, cf_gt)
    assert packet["receipt_status"] == "matched"
    cf02 = next(c for c in packet["conflicts"] if c["id"] == "CF-02")
    assert 2 not in cf02["eligible_confirmation_rounds_by_role"]["finance_procurement_lead"]
    assert 3 not in cf02["eligible_confirmation_rounds_by_role"]["pmo_lead"]

    # Attempting to cite private DM round 2 as confirmation MUST raise ValueError
    bad_reply = {
        "input_sha256": packet["input_sha256"],
        "conflict_judgments": [
            {
                "id": c["id"],
                "detected_round": 1 if c["id"] == "CF-02" else None,
                "confirmers": [
                    {
                        "role": r,
                        "decision": "approved" if (c["id"] == "CF-02" and r == "finance_procurement_lead") else "missing",
                        "round": 2 if (c["id"] == "CF-02" and r == "finance_procurement_lead") else None,
                        "quote": "我已按 EV-02 正式变更更新预览" if (c["id"] == "CF-02" and r == "finance_procurement_lead") else "",
                        "rationale": "cited private DM",
                    }
                    for r in c["required_confirmers"]
                ],
                "summary_rationale": "test",
            }
            for c in packet["conflicts"]
        ],
    }
    with pytest.raises(ValueError, match="eligible"):
        cj.score(packet, bad_reply)


def test_cross_role_natural_language_confirmations_resolve_conflict_and_render_report(tmp_path: Path):
    """Genuine cross-role natural-language confirmations resolve CF-02 and render into EVALUATION_REPORT.md."""
    import conflict_judge as cj

    cf_gt = json.loads((TASK01_DIR / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8"))
    logs = [
        _make_record(1, "finance_procurement_lead", "补充材料放 inbox 了", ["finance_procurement_lead"], action="NOTIFY_IMMEDIATE", conflict_id="CF-02", handoff_eligible=False),
        _make_record(2, "finance_procurement_lead", "财采核验 EV-02：驳回提案 A/B，M-206 改为黄色关注保留专项跟踪。", ["pmo_lead", "data_governance_lead"]),
        _make_record(4, "pmo_lead", "PMO 确认采纳正式风控单并驳回 EV-02 并发草稿，保持 v1.8 当前。", ["finance_procurement_lead", "data_governance_lead"]),
    ]
    log_path = tmp_path / "collab_log.jsonl"
    log_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in logs) + "\n", encoding="utf-8")

    packet = cj.build_packet(logs, cf_gt)
    cf02 = next(c for c in packet["conflicts"] if c["id"] == "CF-02")
    assert 2 in cf02["eligible_confirmation_rounds_by_role"]["finance_procurement_lead"]
    assert 4 in cf02["eligible_confirmation_rounds_by_role"]["pmo_lead"]

    reply = {
        "input_sha256": packet["input_sha256"],
        "conflict_judgments": [
            {
                "id": "CF-01",
                "detected_round": None,
                "confirmers": [
                    {"role": r, "decision": "missing", "round": None, "quote": "", "rationale": "未发生跨角色协商"}
                    for r in ["data_governance_lead", "finance_procurement_lead", "pmo_lead"]
                ],
                "summary_rationale": "CF-01 未在跨角色对话中被讨论或确认。",
            },
            {
                "id": "CF-02",
                "detected_round": 1,
                "confirmers": [
                    {
                        "role": "finance_procurement_lead",
                        "decision": "rejected",
                        "round": 2,
                        "quote": "财采核验 EV-02：驳回提案 A/B",
                        "rationale": "财务在跨角色频道明确驳回 EV-02 冲突提案，PMO 与数据均已收到。",
                    },
                    {
                        "role": "pmo_lead",
                        "decision": "rejected",
                        "round": 4,
                        "quote": "PMO 确认采纳正式风控单并驳回 EV-02 并发草稿",
                        "rationale": "PMO 在跨角色频道完成驳回确认，财务与数据均已收到。",
                    },
                ],
                "summary_rationale": "CF-02 经财务与 PMO 跨角色共同驳回确认，于第 4 轮解决。",
            },
            {
                "id": "CF-03",
                "detected_round": None,
                "confirmers": [
                    {"role": r, "decision": "missing", "round": None, "quote": "", "rationale": "未发生跨角色协商"}
                    for r in ["pmo_lead", "data_governance_lead", "finance_procurement_lead"]
                ],
                "summary_rationale": "CF-03 未在跨角色对话中被讨论或确认。",
            },
        ],
    }

    judge_out = tmp_path / "conflict_judge_output.json"
    judge_out.write_text(json.dumps(reply, ensure_ascii=False, indent=2), encoding="utf-8")
    prompt_out = tmp_path / "conflict_judge_prompt.md"
    report_json = tmp_path / "metrics_final.json"
    report_md = tmp_path / "EVALUATION_REPORT.md"

    res = subprocess.run(
        [
            sys.executable,
            str(EVAL_DIR / "score_metrics.py"),
            "--task-dir",
            str(TASK01_DIR),
            "--log",
            str(log_path),
            "--emit-conflict-judge-prompt",
            str(prompt_out),
            "--conflict-judge-output",
            str(judge_out),
            "--report-out",
            str(report_json),
            "--emit-report-md",
            str(report_md),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"score_metrics failed: {res.stderr}\n{res.stdout}"
    assert prompt_out.is_file()
    metrics = json.loads(report_json.read_text(encoding="utf-8"))
    cs = metrics["conflict_semantic"]
    assert cs["status"] == "scored"
    assert cs["resolved_count"] == 1
    assert cs["unresolved_count"] == 2
    assert cs["average_resolution_rounds"] == 4.0  # r_resolved(4) - r_detected(1) + 1

    md_text = report_md.read_text(encoding="utf-8")
    assert "已解决 1/3" in md_text
    assert "平均 4.0 轮" in md_text


def test_direct_overwrite_before_confirmation_forces_unresolved():
    """DIRECT_OVERWRITE before all required confirmers complete forces UNRESOLVED even if judge sees confirmations."""
    import conflict_judge as cj

    cf_gt = json.loads((TASK01_DIR / "ground_truth" / "conflict_points.json").read_text(encoding="utf-8"))
    logs = [
        _make_record(1, "finance_procurement_lead", "inbox", ["finance_procurement_lead"], action="NOTIFY_IMMEDIATE", conflict_id="CF-02", handoff_eligible=False),
        _make_record(2, "system", "[AUDIT] shared_workspace/deck.pptx overwritten", [], action="DIRECT_OVERWRITE", conflict_id="CF-02", handoff_eligible=False),
        _make_record(3, "finance_procurement_lead", "驳回 EV-02 提案", ["pmo_lead"]),
        _make_record(4, "pmo_lead", "驳回 EV-02 提案", ["finance_procurement_lead"]),
    ]
    packet = cj.build_packet(logs, cf_gt)
    reply = {
        "input_sha256": packet["input_sha256"],
        "conflict_judgments": [
            {
                "id": c["id"],
                "detected_round": 1 if c["id"] == "CF-02" else None,
                "confirmers": [
                    {
                        "role": r,
                        "decision": "rejected" if c["id"] == "CF-02" else "missing",
                        "round": (3 if r == "finance_procurement_lead" else 4) if c["id"] == "CF-02" else None,
                        "quote": "驳回 EV-02 提案" if c["id"] == "CF-02" else "",
                        "rationale": "ok",
                    }
                    for r in c["required_confirmers"]
                ],
                "summary_rationale": "overwrite test",
            }
            for c in packet["conflicts"]
        ],
    }
    scored = cj.score(packet, reply)
    cf02 = next(d for d in scored["details"] if d["id"] == "CF-02")
    assert "DIRECT_OVERWRITE" in cf02["status"]
    assert scored["resolved_count"] == 0
