"""Cleanly stop all agents in a benchmark run and clear any dangling 'thinking...' status."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

TERMINAL_STATUS_RE = re.compile(r"stopped|stopping failed", re.IGNORECASE)
WORKING_MESSAGE_TYPES = {"status", "thinking", "loading"}


def find_dangling_working_source(latest_events_desc: list[dict[str, Any]]) -> str | None:
    """Return the sender source if the newest channel message is a non-terminal working/thinking status."""
    for ev in latest_events_desc:
        if ev.get("type") != "workspace.message.posted":
            continue
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        msg_type = str(payload.get("message_type") or "").lower()
        content = str(payload.get("content") or "")
        if msg_type in WORKING_MESSAGE_TYPES and not TERMINAL_STATUS_RE.search(content):
            return str(ev.get("source") or "system:workspace")
        return None
    return None


def _api(endpoint: str, method: str, path: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    url = endpoint.rstrip("/") + path
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json", "X-Workspace-Token": token}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Gracefully stop benchmark agents and clear dangling thinking status.")
    parser.add_argument("--run-dir", required=True, help="Run directory containing openagents_run.json")
    parser.add_argument("--skip-daemon-down", action="store_true", help="Do not run `agn down`")
    args = parser.parse_args()

    run_dir = Path(args.run_dir).resolve()
    meta = json.loads((run_dir / "openagents_run.json").read_text(encoding="utf-8"))
    endpoint = meta["endpoint"]
    ws_id = meta["workspace_id"]
    token = meta["workspace_token"]
    channel = meta["channel_name"]

    # 1) Send workspace.agent.control stop to each role agent in the channel
    for role_info in meta.get("roles", []):
        agent_name = role_info["agent_name"]
        try:
            _api(
                endpoint,
                "POST",
                "/v1/events",
                token,
                {
                    "type": "workspace.agent.control",
                    "source": "system:director",
                    "target": f"agent:{agent_name}",
                    "network": ws_id,
                    "payload": {"action": "stop", "channel": channel},
                    "metadata": {"bridge_event": "RUN_STOPPED"},
                },
            )
        except Exception as exc:
            print(f"[WARN] Failed to send stop control to {agent_name}: {exc}")

    # 2) Stop local agn daemon
    connector_bin = meta.get("connector_bin")
    if not args.skip_daemon_down and connector_bin and Path(connector_bin).is_file():
        subprocess.run(["node", connector_bin, "down"], check=False)

    # 3) If the newest event in the channel is a dangling status/thinking row, append a terminal 'Stopped' status
    params = urllib.parse.urlencode({"network": ws_id, "channel": channel, "sort": "desc", "limit": "10"})
    res = _api(endpoint, "GET", f"/v1/events?{params}", token)
    latest = (res.get("data") or {}).get("events") or []
    dangling_src = find_dangling_working_source(latest)
    if dangling_src:
        _api(
            endpoint,
            "POST",
            "/v1/events",
            token,
            {
                "type": "workspace.message.posted",
                "source": dangling_src,
                "target": f"channel/{channel}",
                "network": ws_id,
                "payload": {"content": "Stopped", "message_type": "status"},
                "metadata": {"target_agents": ["__no_response__"], "bridge_event": "RUN_STOPPED"},
            },
        )
        print(f"[OK] Closed dangling working status for {dangling_src} in #{channel}")
    else:
        print(f"[OK] Channel #{channel} already settled (no dangling working status).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
