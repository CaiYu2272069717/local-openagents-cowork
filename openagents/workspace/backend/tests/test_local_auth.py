# -*- coding: utf-8 -*-
"""Tests for local deployment configuration, SQLite fallback, and offline local auth."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from sqlalchemy import create_engine


def _eval_config_expr(expr: str, env_overrides: dict[str, str | None]) -> str:
    env = os.environ.copy()
    env["PYTHONPATH"] = "."
    for k, v in env_overrides.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    out = subprocess.check_output(
        [sys.executable, "-c", f"from app.config import Config; print({expr})"],
        env=env,
        text=True,
    )
    return out.strip()


def test_config_windows_safe_file_storage_default():
    """FILE_STORAGE_PATH should default to a cross-platform tempdir, not hardcoded /tmp."""
    default_path = _eval_config_expr("Config.FILE_STORAGE_PATH", {"FILE_STORAGE_PATH": None})
    expected = os.path.join(tempfile.gettempdir(), "openagents_files")
    assert default_path == expected
    assert default_path != "/tmp/openagents_files" or tempfile.gettempdir() == "/tmp"


def test_config_local_auth_flags_default_off_and_opt_in():
    """LOCAL_AUTH_ENABLED defaults to False and activates when set to true/1."""
    assert _eval_config_expr(
        "(Config.LOCAL_AUTH_ENABLED, Config.LOCAL_AUTH_SHARED_PASSCODE)",
        {"LOCAL_AUTH_ENABLED": None, "LOCAL_AUTH_SHARED_PASSCODE": None},
    ) == "(False, '')"

    assert _eval_config_expr(
        "(Config.LOCAL_AUTH_ENABLED, Config.LOCAL_AUTH_SHARED_PASSCODE)",
        {"LOCAL_AUTH_ENABLED": "true", "LOCAL_AUTH_SHARED_PASSCODE": "secret-pass"},
    ) == "(True, 'secret-pass')"


def test_sqlite_engine_helper_creates_all_tables_without_postgres_ddl_error(tmp_path: Path):
    """attach_sqlite_listeners lets Base.metadata.create_all succeed on a file SQLite DB."""
    from app.database import Base, attach_sqlite_listeners, install_sqlite_compat

    install_sqlite_compat()
    db_file = tmp_path / "local_test.db"
    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    attach_sqlite_listeners(test_engine)
    Base.metadata.create_all(bind=test_engine)
    test_engine.dispose()
    assert db_file.exists() and db_file.stat().st_size > 0


def test_local_login_disabled_by_default(client, monkeypatch):
    """POST /v1/auth/local-login returns 403 when LOCAL_AUTH_ENABLED is False."""
    from app.config import config

    monkeypatch.setattr(config, "LOCAL_AUTH_ENABLED", False)
    monkeypatch.setattr(config, "WORKSPACE_SESSION_SECRET", "test-local-secret-at-least-32-bytes")

    resp = client.post(
        "/v1/auth/local-login",
        json={"email": "alice@local.test", "display_name": "Alice"},
    )
    assert resp.status_code == 403

    accounts_resp = client.get("/v1/auth/local-accounts")
    assert accounts_resp.status_code == 200
    assert accounts_resp.json()["data"]["enabled"] is False
    assert accounts_resp.json()["data"]["accounts"] == []


def test_local_login_issues_valid_bearer_and_creates_user(client, monkeypatch):
    """Offline local-login mints an HS256 JWT accepted by authenticated endpoints."""
    from app.config import config

    monkeypatch.setattr(config, "LOCAL_AUTH_ENABLED", True)
    monkeypatch.setattr(config, "LOCAL_AUTH_SHARED_PASSCODE", "")
    monkeypatch.setattr(config, "WORKSPACE_SESSION_SECRET", "test-local-secret-at-least-32-bytes")

    resp = client.post(
        "/v1/auth/local-login",
        json={"email": "  Alice@Local.Test  ", "display_name": "PMO Alice"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["email"] == "alice@local.test"
    assert data["display_name"] == "PMO Alice"
    assert data["session_token"]
    assert data["expires_at"]

    # Token must work offline as Bearer credential on protected account APIs
    ws_resp = client.get(
        "/v1/account/workspaces",
        headers={"Authorization": f"Bearer {data['session_token']}"},
    )
    assert ws_resp.status_code == 200

    # User should appear in GET /v1/auth/local-accounts
    acct_resp = client.get("/v1/auth/local-accounts")
    assert acct_resp.status_code == 200
    acct_data = acct_resp.json()["data"]
    assert acct_data["enabled"] is True
    assert any(a["email"] == "alice@local.test" and a["display_name"] == "PMO Alice" for a in acct_data["accounts"])


def test_local_login_passcode_guard(client, monkeypatch):
    """When LOCAL_AUTH_SHARED_PASSCODE is set, wrong or missing passcode returns 403."""
    from app.config import config

    monkeypatch.setattr(config, "LOCAL_AUTH_ENABLED", True)
    monkeypatch.setattr(config, "LOCAL_AUTH_SHARED_PASSCODE", "demo123")
    monkeypatch.setattr(config, "WORKSPACE_SESSION_SECRET", "test-local-secret-at-least-32-bytes")

    bad = client.post(
        "/v1/auth/local-login",
        json={"email": "bob@local.test", "passcode": "wrong"},
    )
    assert bad.status_code == 403

    good = client.post(
        "/v1/auth/local-login",
        json={"email": "bob@local.test", "display_name": "Bob", "passcode": "demo123"},
    )
    assert good.status_code == 200
    assert good.json()["data"]["email"] == "bob@local.test"


def test_local_two_users_invite_and_accept(client, monkeypatch):
    """Two offline local accounts can create a workspace, issue an invite, and join it."""
    from app.config import config

    monkeypatch.setattr(config, "LOCAL_AUTH_ENABLED", True)
    monkeypatch.setattr(config, "LOCAL_AUTH_SHARED_PASSCODE", "")
    monkeypatch.setattr(config, "WORKSPACE_SESSION_SECRET", "test-local-secret-at-least-32-bytes")
    monkeypatch.setattr(config, "FRONTEND_BASE_URL", "http://localhost:3001")

    u1 = client.post(
        "/v1/auth/local-login",
        json={"email": "pmo@local.test", "display_name": "PMO Lead"},
    ).json()["data"]
    u2 = client.post(
        "/v1/auth/local-login",
        json={"email": "data@local.test", "display_name": "Data Lead"},
    ).json()["data"]

    h1 = {"Authorization": f"Bearer {u1['session_token']}"}
    h2 = {"Authorization": f"Bearer {u2['session_token']}"}

    create_ws = client.post("/v1/workspaces", json={"name": "Task 01 Collab"}, headers=h1)
    assert create_ws.status_code == 200
    ws_data = create_ws.json()["data"]
    ws_id = ws_data["workspaceId"]

    inv = client.post(
        f"/v1/workspaces/{ws_id}/invites",
        json={"role": "member"},
        headers=h1,
    )
    assert inv.status_code == 200
    inv_url = inv.json()["data"]["url"]
    assert inv_url.startswith("http://localhost:3001/invite/")
    inv_token = inv_url.rsplit("/", 1)[-1]
    assert inv_token

    acc = client.post(f"/v1/invites/{inv_token}/accept", headers=h2)
    assert acc.status_code == 200
    assert acc.json()["data"]["role"] == "member"
    assert acc.json()["data"]["workspaceId"] == ws_id

    get_ws = client.get(f"/v1/workspaces/{ws_id}", headers=h2)
    assert get_ws.status_code == 200

