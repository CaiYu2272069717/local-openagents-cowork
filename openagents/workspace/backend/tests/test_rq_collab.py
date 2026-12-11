# -*- coding: utf-8 -*-
"""Comprehensive tests for RQ1 & RQ2 collaboration endpoints (`/v1/rq/*`)."""

import uuid
from fastapi.testclient import TestClient

from app.models import EventRecord


def _setup_workspace(client: TestClient, monkeypatch):
    from app.config import config

    monkeypatch.setattr(config, "LOCAL_AUTH_ENABLED", True)
    monkeypatch.setattr(config, "LOCAL_AUTH_SHARED_PASSCODE", "")
    monkeypatch.setattr(config, "WORKSPACE_SESSION_SECRET", "test-local-secret-at-least-32-bytes")

    r_login = client.post("/v1/auth/local-login", json={"email": "pmo@local.test", "display_name": "PMO"})
    assert r_login.status_code == 200, r_login.text
    owner_h = {"Authorization": f"Bearer {r_login.json()['data']['session_token']}"}

    r_ws = client.post("/v1/workspaces", json={"name": "RQ Test Workspace"}, headers=owner_h)
    assert r_ws.status_code == 200, r_ws.text
    ws_data = r_ws.json()["data"]
    ws_id = ws_data["workspaceId"]
    ws_token = ws_data["token"]
    headers = {"X-Workspace-Token": ws_token}

    for name in ("pmo-agent", "data-agent", "finance-agent", "logistics-agent", "coordinator-agent"):
        r_join = client.post(
            "/v1/join",
            json={"network": ws_id, "token": ws_token, "agent_name": name, "agent_type": "codex"},
            headers=headers,
        )
        assert r_join.status_code == 200, r_join.text

    return ws_id, headers


def test_rq1_s1_three_layer_context_and_sensitivity_guard(client, monkeypatch):
    ws_id, headers = _setup_workspace(client, monkeypatch)

    # 1. Finance stores an isolated private ledger with a custom sensitive marker.
    r_iso = client.post("/v1/rq/contexts", headers=headers, json={
        "network": ws_id,
        "layer": "isolated",
        "title": "财务内部采购底价台账",
        "owner_role": "finance",
        "owner_agent": "finance-agent",
        "conclusion": "内部评估用",
        "raw_content": "供应商A底价=128.5万",
        "sensitive_markers": ["底价=128.5万"],
    })
    assert r_iso.status_code == 200
    assert r_iso.json()["data"]["context"]["raw_content"] == "供应商A底价=128.5万"

    # 2. PMO and Coordinator CANNOT see Finance's isolated context.
    r_pmo = client.get(f"/v1/rq/contexts?network={ws_id}&viewer_role=pmo", headers=headers)
    assert r_pmo.status_code == 200
    assert len(r_pmo.json()["data"]["contexts"]) == 0

    r_coord = client.get(f"/v1/rq/contexts?network={ws_id}&viewer_role=coordinator", headers=headers)
    assert len(r_coord.json()["data"]["contexts"]) == 0

    # 3. Attempting to leak the sensitive marker into must_share is blocked!
    r_leak = client.post("/v1/rq/contexts", headers=headers, json={
        "network": ws_id,
        "layer": "must_share",
        "title": "风险结论（误带底价）",
        "owner_role": "finance",
        "owner_agent": "finance-agent",
        "conclusion": "需要冻结复核包，注意底价=128.5万不可突破",
    })
    assert r_leak.status_code == 409
    assert r_leak.json()["code"] == 409
    assert r_leak.json()["data"]["blocked"] is True

    # 4. Publishing a clean desensitized must_share summary succeeds immediately and is visible to PMO!
    r_clean = client.post("/v1/rq/contexts", headers=headers, json={
        "network": ws_id,
        "layer": "must_share",
        "title": "采购审定前置门槛",
        "owner_role": "finance",
        "owner_agent": "finance-agent",
        "conclusion": "须先完成抽样复核包冻结后方可审定采购口径",
        "applicability": "本期治理会合稿与采购审批",
        "constraints": ["先冻结、后审定"],
        "source_ref": "FIN-AUDIT-2026-01",
    })
    assert r_clean.status_code == 200
    assert r_clean.json()["code"] == 0

    r_pmo2 = client.get(f"/v1/rq/contexts?network={ws_id}&viewer_role=pmo", headers=headers)
    ctxs = r_pmo2.json()["data"]["contexts"]
    assert len(ctxs) == 1
    assert ctxs[0]["title"] == "采购审定前置门槛"
    assert "raw_content" not in ctxs[0]


def test_rq1_s2_dependency_routing_compound_change_and_baseline_freeze(client, db, monkeypatch):
    ws_id, headers = _setup_workspace(client, monkeypatch)

    # Register 4 tasks: data -> finance -> pmo, plus unrelated logistics.
    def upsert(key, title, role, agent, deadline):
        res = client.post("/v1/rq/tasks", headers=headers, json={
            "network": ws_id, "task_key": key, "title": title,
            "owner_role": role, "agent_name": agent, "deadline": deadline,
            "notify_coordinator": False,
        })
        assert res.json()["code"] == 0
        return res.json()["data"]["task"]["id"]

    t_data = upsert("data-freeze", "抽样复核冻结", "data", "data-agent", "2026-12-15")
    t_fin = upsert("fin-audit", "采购风控审定", "finance", "finance-agent", "2026-12-16")
    t_pmo = upsert("pmo-deck", "治理会合稿PPT", "pmo", "pmo-agent", "2026-12-17")
    upsert("log-mat", "展板物料印刷", "logistics", "logistics-agent", "2026-12-20")

    # Add dependencies: data -> finance -> pmo (logistics has NO dependency).
    client.post("/v1/rq/dependencies", headers=headers, json={
        "network": ws_id, "upstream_task_id": t_data, "downstream_task_id": t_fin, "kind": "data",
    })
    client.post("/v1/rq/dependencies", headers=headers, json={
        "network": ws_id, "upstream_task_id": t_fin, "downstream_task_id": t_pmo, "kind": "temporal",
    })

    # PMO proposes deadline pull-in (source = t_pmo).
    # Expected: direct={pmo, finance}, indirect={data}, unaffected={logistics}.
    r1 = client.post("/v1/rq/changes", headers=headers, json={
        "network": ws_id,
        "title": "总交付提前3天",
        "change_type": "deadline",
        "summary": "治理会提前至周三，材料需提前3天提交",
        "proposed_by": "pmo",
        "source_task_id": t_pmo,
    })
    d1 = r1.json()["data"]
    assert d1["aggregated"] is False
    aff = d1["change"]["affected_map"]
    assert set(aff["direct"]) == {"pmo", "finance"}
    assert set(aff["indirect"]) == {"data"}
    assert set(aff["unaffected"]) == {"logistics"}

    # Within debounce window, finance proposes added review requirement -> auto-aggregates into compound change!
    r2 = client.post("/v1/rq/changes", headers=headers, json={
        "network": ws_id,
        "title": "新增先冻结后审定门槛",
        "change_type": "review_requirement",
        "summary": "采购口径须先完成抽样复核包冻结后方可审定",
        "proposed_by": "finance",
        "source_task_id": t_fin,
    })
    d2 = r2.json()["data"]
    assert d2["aggregated"] is True
    assert d2["change"]["change_type"] == "compound"
    assert set(d2["change"]["affected_map"]["direct"]) == {"pmo", "finance", "data"}
    assert set(d2["change"]["affected_map"]["unaffected"]) == {"logistics"}

    # Logistics got ZERO channel push events (unaffected disturbance suppressed).
    evs = db.query(EventRecord).filter(EventRecord.network_id == ws_id).all()
    for ev in evs:
        targets = (ev.metadata_ or {}).get("target_agents") or []
        assert "logistics-agent" not in targets

    # Confirm by finance & data (pmo already confirmed as proposer) -> freezes baseline v1!
    change_id = d2["change"]["id"]
    c_fin = client.post(f"/v1/rq/changes/{change_id}/confirm", headers=headers, json={
        "network": ws_id, "role": "finance", "decision": "agree", "comment": "同意按新口径执行",
    })
    assert c_fin.json()["data"]["frozen_baseline"] is None

    c_data = client.post(f"/v1/rq/changes/{change_id}/confirm", headers=headers, json={
        "network": ws_id, "role": "data", "decision": "agree", "comment": "已确认提前冻结",
    })
    assert c_data.json()["data"]["change"]["status"] == "confirmed"
    assert c_data.json()["data"]["frozen_baseline"]["version_no"] == 1

    # Verify targeted cross-role confirmation sync messages went ONLY to direct peers, NEVER to logistics!
    sync_evs = [
        ev for ev in db.query(EventRecord).filter(EventRecord.network_id == ws_id).all()
        if (ev.metadata_ or {}).get("rq_sync_kind") == "RQ1 变更确认同步"
    ]
    assert len(sync_evs) == 2
    for ev in sync_evs:
        targets = (ev.metadata_ or {}).get("target_agents") or []
        assert "logistics-agent" not in targets
        assert ev.source.replace("openagents:", "") not in targets


def test_rq2_s3_s4_conflict_coordination_and_s5_local_rework_and_cas(client, db, monkeypatch):
    ws_id, headers = _setup_workspace(client, monkeypatch)

    # Register tasks & verify optimistic CAS version check.
    r_t1 = client.post("/v1/rq/tasks", headers=headers, json={
        "network": ws_id, "task_key": "arch", "title": "系统架构", "owner_role": "pmo", "agent_name": "pmo-agent",
        "plan_summary": "计划采用云端部署",
    })
    assert r_t1.json()["data"]["task"]["version"] == 1

    # Stale expected_version returns 409 conflict!
    r_stale = client.post("/v1/rq/tasks", headers=headers, json={
        "network": ws_id, "task_key": "arch", "title": "系统架构", "owner_role": "pmo", "agent_name": "pmo-agent",
        "plan_summary": "覆盖写", "expected_version": 99,
    })
    assert r_stale.json()["code"] == 409

    client.post("/v1/rq/tasks", headers=headers, json={
        "network": ws_id, "task_key": "sec", "title": "安全方案", "owner_role": "finance", "agent_name": "finance-agent",
        "plan_summary": "敏感数据不得离开本地环境",
    })

    # S3: Coordinator opens plan conflict -> solicits pmo & finance.
    r_cf = client.post("/v1/rq/conflicts", headers=headers, json={
        "network": ws_id, "conflict_type": "plan",
        "title": "云端部署与本地合规冲突",
        "summary": "架构计划云端部署，安全要求敏感数据本地留存",
        "involved_roles": ["pmo", "finance"],
    })
    cf_id = r_cf.json()["data"]["conflict"]["id"]
    assert set(r_cf.json()["data"]["solicited_agents"]) == {"pmo-agent", "finance-agent"}

    # Both specialist agents submit positions.
    r_resp1 = client.post(f"/v1/rq/conflicts/{cf_id}/respond", headers=headers, json={
        "network": ws_id, "role": "pmo", "constraint": "需弹性扩容", "negotiable": "可混合云", "cost": "低",
    })
    assert r_resp1.json()["data"]["all_responded"] is False
    r_resp2 = client.post(f"/v1/rq/conflicts/{cf_id}/respond", headers=headers, json={
        "network": ws_id, "role": "finance", "constraint": "敏感库必须本地", "negotiable": "计算层可上云", "cost": "中",
    })
    assert r_resp2.json()["data"]["all_responded"] is True

    # Coordinator proposes compatible hybrid resolution -> both confirm -> resolved!
    client.post(f"/v1/rq/conflicts/{cf_id}/propose", headers=headers, json={
        "network": ws_id, "resolution_summary": "采用混合云：敏感库本地部署，非敏感计算层云端弹性扩展",
    })
    client.post(f"/v1/rq/conflicts/{cf_id}/confirm", headers=headers, json={
        "network": ws_id, "role": "pmo", "decision": "agree",
    })
    r_done = client.post(f"/v1/rq/conflicts/{cf_id}/confirm", headers=headers, json={
        "network": ws_id, "role": "finance", "decision": "agree",
    })
    assert r_done.json()["data"]["conflict"]["status"] == "resolved"

    # Verify targeted cross-role conflict confirmation sync messages were emitted from each confirming agent to peer!
    cf_sync_evs = [
        ev for ev in db.query(EventRecord).filter(EventRecord.network_id == ws_id).all()
        if (ev.metadata_ or {}).get("rq_sync_kind") == "RQ2 冲突确认同步"
    ]
    assert len(cf_sync_evs) == 2
    sources = {ev.source for ev in cf_sync_evs}
    assert sources == {"openagents:pmo-agent", "openagents:finance-agent"}
    for ev in cf_sync_evs:
        targets = (ev.metadata_ or {}).get("target_agents") or []
        assert ev.source.replace("openagents:", "") not in targets
        assert "logistics-agent" not in targets

    # S5: Coordinator records localized rework plan (preserve unaffected parts).
    r_rw = client.post("/v1/rq/reworks", headers=headers, json={
        "network": ws_id, "trigger_type": "conflict", "trigger_id": cf_id,
        "target_role": "pmo", "impact_level": "partial_invalid",
        "invalidated_parts": ["第4节-数据存储部署架构"],
        "preserved_parts": ["第1-3节-业务需求与接口设计", "第5节-人员培训预算"],
        "action_summary": "仅将存储层改为本地部署，保留其余有效章节",
    })
    rw = r_rw.json()["data"]["rework"]
    assert rw["strategy"] == "local_patch"
    assert rw["status"] == "pending"

    r_upd = client.patch(f"/v1/rq/reworks/{rw['id']}", headers=headers, json={
        "network": ws_id, "status": "verified", "verification_notes": "已复核仅更新第4节，其余章节完整保留",
    })
    assert r_upd.json()["data"]["rework"]["status"] == "verified"

    # Verify real-time metrics endpoint.
    m = client.get(f"/v1/rq/metrics?network={ws_id}", headers=headers).json()["data"]
    assert m["rq2"]["resolved_conflicts"] == 1
    assert m["rq2"]["localized_rework_plans"] == 1
    assert m["rq2"]["verified_reworks"] == 1
