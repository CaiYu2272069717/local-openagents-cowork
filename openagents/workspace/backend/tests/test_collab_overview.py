# -*- coding: utf-8 -*-
"""Tests for workspace-wide collaboration overview and file preview endpoints."""

import hashlib
from fastapi.testclient import TestClient


def _enable_local_auth(monkeypatch):
    from app.config import config

    monkeypatch.setattr(config, "LOCAL_AUTH_ENABLED", True)
    monkeypatch.setattr(config, "LOCAL_AUTH_SHARED_PASSCODE", "")
    monkeypatch.setattr(config, "WORKSPACE_SESSION_SECRET", "test-local-secret-at-least-32-bytes")
    monkeypatch.setattr(config, "FRONTEND_BASE_URL", "http://localhost:3001")


def _login(client: TestClient, email: str, display_name: str) -> dict[str, str]:
    resp = client.post("/v1/auth/local-login", json={"email": email, "display_name": display_name})
    assert resp.status_code == 200, resp.text
    token = resp.json()["data"]["session_token"]
    return {"Authorization": f"Bearer {token}"}


def _create_shared_workspace(client: TestClient, owner_headers: dict[str, str], member_headers: dict[str, str]):
    create_ws = client.post("/v1/workspaces", json={"name": "Collab Global Workspace"}, headers=owner_headers)
    assert create_ws.status_code == 200, create_ws.text
    ws_data = create_ws.json()["data"]
    ws_id = ws_data["workspaceId"]
    ws_token = ws_data["token"]

    inv = client.post(f"/v1/workspaces/{ws_id}/invites", json={"role": "member"}, headers=owner_headers)
    assert inv.status_code == 200, inv.text
    inv_token = inv.json()["data"]["url"].rsplit("/", 1)[-1]
    acc = client.post(f"/v1/invites/{inv_token}/accept", headers=member_headers)
    assert acc.status_code == 200, acc.text
    return ws_id, ws_token


def test_collab_overview_returns_global_messages_files_and_file_events_for_member(client, monkeypatch):
    """Any workspace member sees all channel + DM messages, files, and file lifecycle events via /v1/collab/overview,
    while /v1/events preserves per-user DM isolation."""
    _enable_local_auth(monkeypatch)
    alice_h = _login(client, "alice@local.test", "Alice")
    bob_h = _login(client, "bob@local.test", "Bob")
    outsider_h = _login(client, "outsider@local.test", "Outsider")
    ws_id, ws_token = _create_shared_workspace(client, alice_h, bob_h)
    machine_h = {"X-Workspace-Token": ws_token}

    # Join an agent so DMs and channel messages look realistic
    join_resp = client.post(
        "/v1/join",
        json={"network": ws_id, "token": ws_token, "agent_name": "agent-alice", "agent_type": "codex"},
        headers=machine_h,
    )
    assert join_resp.status_code == 200, join_resp.text

    # 1) Channel message
    r_ch = client.post(
        "/v1/events",
        json={
            "network": ws_id,
            "type": "workspace.message.posted",
            "source": "openagents:agent-alice",
            "target": "channel/general",
            "visibility": "channel",
            "payload": {"content": "Channel status update", "message_type": "chat"},
        },
        headers=machine_h,
    )
    assert r_ch.status_code == 200, r_ch.text

    # 2) Thinking noise (must be excluded from overview)
    r_noise = client.post(
        "/v1/events",
        json={
            "network": ws_id,
            "type": "workspace.message.posted",
            "source": "openagents:agent-alice",
            "target": "channel/general",
            "visibility": "channel",
            "payload": {"content": "thinking...", "message_type": "thinking"},
        },
        headers=machine_h,
    )
    assert r_noise.status_code == 200, r_noise.text

    # 3) Alice <-> agent-alice DM (normally hidden from Bob in /v1/events)
    r_dm_alice = client.post(
        "/v1/events",
        json={
            "network": ws_id,
            "type": "workspace.message.posted",
            "source": "human:alice@local.test",
            "target": "openagents:agent-alice",
            "visibility": "direct",
            "payload": {"content": "Alice private instruction", "message_type": "chat"},
        },
        headers=alice_h,
    )
    assert r_dm_alice.status_code == 200, r_dm_alice.text

    # 4) Bob <-> agent-alice DM
    r_dm_bob = client.post(
        "/v1/events",
        json={
            "network": ws_id,
            "type": "workspace.message.posted",
            "source": "human:bob@local.test",
            "target": "openagents:agent-alice",
            "visibility": "direct",
            "payload": {"content": "Bob private instruction", "message_type": "chat"},
        },
        headers=bob_h,
    )
    assert r_dm_bob.status_code == 200, r_dm_bob.text

    # 5) Agent uploads a markdown file into Alice's private DM channel and edits it in place
    v1_bytes = b"# Report\n\ninitial version\n"
    up1 = client.post(
        "/v1/files",
        data={
            "network": ws_id,
            "channel_name": "dm:human:alice@local.test",
            "source": "openagents:agent-alice",
        },
        files={"file": ("report.md", v1_bytes, "text/markdown")},
        headers=machine_h,
    )
    assert up1.status_code == 200, up1.text
    file1_id = up1.json()["data"]["id"]

    # Edit file1 in place (emits workspace.file.updated)
    v1_edited = "# Report\n\nedited by Alice\n"
    put_resp = client.put(
        f"/v1/files/{file1_id}/content",
        json={
            "network": ws_id,
            "content": v1_edited,
            "base_sha256": hashlib.sha256(v1_bytes).hexdigest(),
        },
        headers=machine_h,
    )
    assert put_resp.status_code == 200, put_resp.text

    # Upload a second version of report.md
    up2 = client.post(
        "/v1/files",
        data={
            "network": ws_id,
            "channel_name": "dm:human:alice@local.test",
            "source": "openagents:agent-alice",
        },
        files={"file": ("report.md", b"# Report\n\nsecond upload\n", "text/markdown")},
        headers=machine_h,
    )
    assert up2.status_code == 200, up2.text
    file2_id = up2.json()["data"]["id"]

    # Outsider is rejected
    outsider_resp = client.get("/v1/collab/overview", params={"network": ws_id}, headers=outsider_h)
    assert outsider_resp.status_code == 401

    # Bob calling /v1/events still does NOT see Alice's DM (isolation preserved)
    normal_events = client.get(
        "/v1/events",
        params={"network": ws_id, "type": "workspace.message"},
        headers=bob_h,
    )
    assert normal_events.status_code == 200
    normal_contents = [
        (e.get("payload") or {}).get("content", "")
        for e in normal_events.json()["data"]["events"]
    ]
    assert "Alice private instruction" not in normal_contents

    # Bob calling /v1/collab/overview sees ALL non-thinking messages, ALL files, and file events
    overview = client.get("/v1/collab/overview", params={"network": ws_id}, headers=bob_h)
    assert overview.status_code == 200, overview.text
    data = overview.json()["data"]

    msg_contents = [(e.get("payload") or {}).get("content", "") for e in data["events"]]
    assert "Channel status update" in msg_contents
    assert "Alice private instruction" in msg_contents
    assert "Bob private instruction" in msg_contents
    assert "thinking..." not in msg_contents

    file_ids = [f["id"] for f in data["files"]]
    assert file1_id in file_ids
    assert file2_id in file_ids

    file_event_types = [e["type"] for e in data["file_events"]]
    assert "workspace.file.uploaded" in file_event_types
    assert "workspace.file.updated" in file_event_types


def test_collab_file_download_allows_workspace_member_and_blocks_cross_workspace(client, monkeypatch):
    """Members can preview/download DM-uploaded files (including Chinese names) via /v1/collab/files/{id},
    while non-members get 401 and cross-workspace file IDs get 404."""
    _enable_local_auth(monkeypatch)
    alice_h = _login(client, "alice2@local.test", "Alice2")
    bob_h = _login(client, "bob2@local.test", "Bob2")
    outsider_h = _login(client, "outsider2@local.test", "Outsider2")
    ws_a, ws_a_token = _create_shared_workspace(client, alice_h, bob_h)

    # Second unrelated workspace owned by outsider
    ws_b_resp = client.post("/v1/workspaces", json={"name": "Workspace B"}, headers=outsider_h)
    assert ws_b_resp.status_code == 200, ws_b_resp.text
    ws_b = ws_b_resp.json()["data"]["workspaceId"]

    content = "# 阶段报告\n\n包含中文内容\n".encode("utf-8")
    up = client.post(
        "/v1/files",
        data={
            "network": ws_a,
            "channel_name": "dm:human:alice2@local.test",
            "visibility": "private",
        },
        files={"file": ("阶段报告.md", content, "text/markdown")},
        headers=alice_h,
    )
    assert up.status_code == 200, up.text
    file_id = up.json()["data"]["id"]

    # Normal /v1/files/{id} denies Bob for Alice's private DM file
    normal_dl = client.get(f"/v1/files/{file_id}", headers=bob_h)
    assert normal_dl.status_code == 403

    # /v1/collab/files/{id} allows Bob (workspace member) with UTF-8 RFC 5987 Content-Disposition
    collab_dl = client.get(f"/v1/collab/files/{file_id}", params={"network": ws_a}, headers=bob_h)
    assert collab_dl.status_code == 200, collab_dl.text
    assert collab_dl.content == content
    assert "filename*=UTF-8''" in collab_dl.headers.get("content-disposition", "")
    assert collab_dl.headers.get("x-content-type-options") == "nosniff"

    # Outsider cannot download ws_a's file
    unauth = client.get(f"/v1/collab/files/{file_id}", params={"network": ws_a}, headers=outsider_h)
    assert unauth.status_code == 401

    # Cross-workspace mismatch returns 404 even with valid outsider token for ws_b
    cross = client.get(f"/v1/collab/files/{file_id}", params={"network": ws_b}, headers=outsider_h)
    assert cross.status_code == 404
