"""Initialize a multiagent_office_benchmark run and wire it into local OpenAgents Workspace.

Creates:
1. Isolated benchmark sandbox via `run_director.py init` (fresh live shared_workspace NTFS Junctions)
2. Local OpenAgents Workspace + 3 role human accounts (offline `/v1/auth/local-login`) + shared channel
3. `<run_dir>/openagents_run.json` (canonical metadata & role mappings for bridge/exporter)
4. `<run_dir>/connect_agents.ps1` (safe UTF-8 manifest-driven agn launcher supporting opencode/codex/antigravity/claude)
5. `<run_dir>/kickoff_prompts.py` (private DM prompt dispatcher with agent-online readiness wait)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BENCHMARK_ROOT = REPO_ROOT / "multiagent_office_benchmark"
_CONNECTOR_PRIMARY = REPO_ROOT / "openagents" / "packages" / "agent-connector" / "bin" / "agent-connector.js"
_CONNECTOR_NESTED = REPO_ROOT / "openagents" / "openagents" / "packages" / "agent-connector" / "bin" / "agent-connector.js"
DEFAULT_CONNECTOR_BIN = _CONNECTOR_PRIMARY if _CONNECTOR_PRIMARY.is_file() else _CONNECTOR_NESTED


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _paths_overlap(a: Path, b: Path) -> bool:
    ra = a.resolve()
    rb = b.resolve()
    return ra == rb or ra in rb.parents or rb in ra.parents


def validate_safe_run_dir(run_dir: Path, benchmark_root: Path, task_dir: Path, force: bool) -> None:
    """Prevent accidental deletion of benchmark inputs or arbitrary non-run directories."""
    r_run = run_dir.resolve()
    if _paths_overlap(r_run, benchmark_root) or _paths_overlap(r_run, task_dir):
        raise ValueError(
            f"Refusing to use run_dir overlapping benchmark/task tree: {r_run}"
        )
    if r_run.exists():
        if not force:
            raise ValueError(f"run_dir already exists: {r_run} (pass --force to replace an existing run)")
        entries = list(r_run.iterdir())
        if entries:
            has_marker = (r_run / "run_meta.json").is_file() or (r_run / "openagents_run.json").is_file()
            if not has_marker:
                raise ValueError(
                    f"Refusing --force on non-empty directory without run_meta.json/openagents_run.json marker: {r_run}"
                )


def api_request(
    endpoint: str,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    url = endpoint.rstrip("/") + path
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req_headers = {"Accept": "application/json"}
    if body is not None:
        req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {method} {url}: {err_body}") from exc


def parse_agent_map(raw: str | None, roles: list[str], default_type: str) -> dict[str, str]:
    mapping = {role: default_type for role in roles}
    if not raw:
        return mapping
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise ValueError(f"Invalid --agent-map item '{item}', expected role=agent_type")
        role, agent_type = item.split("=", 1)
        role = role.strip()
        agent_type = agent_type.strip()
        if role not in mapping:
            raise ValueError(f"Unknown role '{role}' in --agent-map (available: {', '.join(roles)})")
        mapping[role] = agent_type
    return mapping


def sanitize_agent_name(task_slug: str, role: str, run_tag: str = "") -> str:
    short_task = "-".join(task_slug.split("_", 2)[:2])
    clean_role = role.replace("_", "-")
    suffix = f"-{run_tag}" if run_tag else ""
    max_body = 48 - len(suffix)
    return f"{short_task}-{clean_role}"[:max_body].rstrip("-") + suffix


def write_connect_script(run_dir: Path) -> Path:
    """Write a fixed, injection-safe PowerShell launcher that reads openagents_run.json in UTF-8."""
    script = r'''$ErrorActionPreference = "Stop"

$ManifestPath = Join-Path $PSScriptRoot "openagents_run.json"
if (-not (Test-Path -LiteralPath $ManifestPath)) {
    throw "Missing manifest: $ManifestPath"
}
$Meta = [System.IO.File]::ReadAllText($ManifestPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
$AgnBin = [string]$Meta.connector_bin
$Endpoint = [string]$Meta.endpoint
$WorkspaceId = [string]$Meta.workspace_id
$WorkspaceSlug = [string]$Meta.workspace_slug
$WorkspaceToken = [string]$Meta.workspace_token

function Invoke-AgnSafe([string[]]$AgnArgs, [string]$Label) {
    & node $AgnBin @AgnArgs
    if ($LASTEXITCODE -ne 0) {
        throw "agn command failed ($Label) with exit code $LASTEXITCODE"
    }
}

foreach ($RoleInfo in $Meta.roles) {
    $AgentName = [string]$RoleInfo.agent_name
    $AgentType = [string]$RoleInfo.agent_type
    $Workdir = [string]$RoleInfo.workdir
    Write-Host "[AGENT] Configuring $AgentName (role=$($RoleInfo.role), type=$AgentType)"
    # Remove any stale agent with the exact same name so repeated runs stay idempotent
    & node $AgnBin remove $AgentName 2>$null | Out-Null
    Invoke-AgnSafe @("create", $AgentName, "--type", $AgentType, "--path", $Workdir) "create:$AgentName"
    Invoke-AgnSafe @("connect", $AgentName, $WorkspaceToken, "--endpoint", $Endpoint) "connect:$AgentName"
}

Write-Host "[AGENT] Starting OpenAgents daemon (agn up)..."
Invoke-AgnSafe @("up") "up"

Write-Host "[AGENT] Waiting for all $($Meta.roles.Count) agents to report online in workspace $WorkspaceSlug..."
$Headers = @{ "X-Workspace-Token" = $WorkspaceToken; "Accept" = "application/json" }
$Expected = @($Meta.roles | ForEach-Object { [string]$_.agent_name })
$Ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    try {
        $Resp = Invoke-RestMethod -Uri "$Endpoint/v1/workspaces/$WorkspaceId" -Headers $Headers -TimeoutSec 5
        $Online = @($Resp.data.agents | Where-Object { $_.status -eq "online" } | ForEach-Object { [string]($_.agentName ?? $_.agent_name) })
        $Missing = @($Expected | Where-Object { $Online -notcontains $_ })
        if ($Missing.Count -eq 0) {
            $Ready = $true
            break
        }
    } catch {}
}

if ($Ready) {
    Write-Host "[OK] All $($Expected.Count) role agents are ONLINE in workspace $WorkspaceSlug"
} else {
    Write-Warning "Timed out waiting for all agents to come online. Check 'node <agn> status' and 'node <agn> logs'."
    exit 1
}
'''
    out_path = run_dir / "connect_agents.ps1"
    out_path.write_text(script, encoding="utf-8-sig")
    return out_path


def write_kickoff_script(run_dir: Path) -> Path:
    """Write private-DM kickoff dispatcher that keeps confidential role prompts out of shared history."""
    code = '''"""Dispatch each role's private prompt via 1-to-1 DM (never into shared channel history)."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path


def wait_for_agents_online(meta: dict, timeout_sec: float) -> bool:
    expected = {r["agent_name"] for r in meta["roles"]}
    deadline = time.monotonic() + timeout_sec
    url = f"{meta['endpoint'].rstrip('/')}/v1/workspaces/{meta['workspace_id']}"
    headers = {"Accept": "application/json", "X-Workspace-Token": meta["workspace_token"]}
    while time.monotonic() <= deadline:
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            agents = (body.get("data") or {}).get("agents") or []
            online = {(a.get("agentName") or a.get("agent_name")) for a in agents if a.get("status") == "online"}
            if expected.issubset(online):
                return True
        except Exception:
            pass
        time.sleep(2.0)
    return False


def post_shared_kickoff_trigger(
    endpoint: str,
    workspace_id: str,
    workspace_token: str,
    channel_name: str,
    role: str,
    source: str,
    target_agent: str,
    peer_agents: list[str],
) -> None:
    peers_str = "、".join(f"@{p}" for p in peer_agents)
    content = (
        f"@{target_agent} 你好，实验协作已开始。请立即读取你当前工作目录下的 `ROLE_BRIEF.md`（仅属于你的角色 `{role}`），"
        f"查看 `private_input/`、`shared_workspace/` 与 `inbox/` 中的材料，然后直接在本共享频道 `#{channel_name}` 中"
        f"与协作者（{peers_str}）同步你需要对外交接的公开口径、核验跨部门依赖并推进任务。"
        f"注意：回复中如需请对方回应，请用 `@对方agent名` 明确点名；严禁在共享频道或最终交付物中泄露 `ROLE_BRIEF.md` 里的内部保密备忘。"
    )
    payload = {
        "type": "workspace.message.posted",
        "source": source,
        "target": f"channel/{channel_name}",
        "network": workspace_id,
        "payload": {"content": content},
        "metadata": {
            "target_agents": [target_agent],
            "bridge_event": "KICKOFF_PROMPT",
            "private_role": role,
        },
    }
    req = urllib.request.Request(
        endpoint.rstrip("/") + "/v1/events",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Workspace-Token": workspace_token,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--delay", type=float, default=3.0, help="Seconds between dispatching role kickoffs")
    parser.add_argument("--no-wait", action="store_true", help="Skip waiting for all agents to report online")
    parser.add_argument("--wait-timeout", type=float, default=60.0, help="Max seconds to wait for agents online")
    args = parser.parse_args()

    run_dir = Path(__file__).resolve().parent
    meta = json.loads((run_dir / "openagents_run.json").read_text(encoding="utf-8"))

    if not args.no_wait:
        print("[KICKOFF] Waiting for all role agents to come online before dispatching kickoff triggers...")
        if not wait_for_agents_online(meta, args.wait_timeout):
            print("[ERROR] Not all agents came online before timeout. Run connect_agents.ps1 first or pass --no-wait.", file=sys.stderr)
            return 1

    all_agent_names = [r["agent_name"] for r in meta["roles"]]
    for entry in meta["roles"]:
        peers = [a for a in all_agent_names if a != entry["agent_name"]]
        post_shared_kickoff_trigger(
            endpoint=meta["endpoint"],
            workspace_id=meta["workspace_id"],
            workspace_token=meta["workspace_token"],
            channel_name=meta["channel_name"],
            role=entry["role"],
            source=f"human:{entry['email']}",
            target_agent=entry["agent_name"],
            peer_agents=peers,
        )
        print(f"[KICKOFF] Triggered {entry['role']} -> @{entry['agent_name']} in #{meta['channel_name']} (private brief at agents/{entry['role']}/ROLE_BRIEF.md)")
        time.sleep(args.delay)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    out_path = run_dir / "kickoff_prompts.py"
    out_path.write_text(code, encoding="utf-8")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize benchmark run and provision local OpenAgents workspace.")
    parser.add_argument("--task-dir", required=True, help="Path to task_0X_<slug> directory")
    parser.add_argument("--run-dir", required=True, help="Target clean run directory")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000", help="Local OpenAgents backend URL")
    parser.add_argument("--frontend-url", default="http://localhost:3001", help="Local OpenAgents frontend URL")
    parser.add_argument("--default-agent-type", default="opencode", help="Default agn agent type (e.g. opencode, codex, antigravity, claude)")
    parser.add_argument("--agent-map", default="", help="Per-role overrides, e.g. pmo_lead=opencode,data_governance_lead=codex")
    parser.add_argument("--passcode", default="", help="Optional LOCAL_AUTH_SHARED_PASSCODE")
    parser.add_argument("--topology", choices=["shared-link", "isolated-copy"], default="shared-link")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing run directory (must contain run_meta.json)")
    parser.add_argument("--benchmark-root", default=str(DEFAULT_BENCHMARK_ROOT))
    parser.add_argument("--connector-bin", default=str(DEFAULT_CONNECTOR_BIN))
    args = parser.parse_args()

    benchmark_root = Path(args.benchmark_root).resolve()
    task_dir = Path(args.task_dir).resolve()
    run_dir = Path(args.run_dir).resolve()
    director_py = benchmark_root / "scripts" / "run_director.py"
    if not director_py.is_file():
        print(f"[ERROR] run_director.py not found at {director_py}", file=sys.stderr)
        return 1

    try:
        validate_safe_run_dir(run_dir, benchmark_root, task_dir, force=args.force)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    # 1) Initialize benchmark sandbox via run_director.py init
    init_cmd = [
        sys.executable,
        str(director_py),
        "init",
        "--task-dir",
        str(task_dir),
        "--run-dir",
        str(run_dir),
        "--topology",
        args.topology,
    ]
    if args.force:
        init_cmd.append("--force")
    res = subprocess.run(init_cmd, check=False)
    if res.returncode != 0:
        return res.returncode

    run_meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    roles: list[str] = run_meta["roles"]
    agent_types = parse_agent_map(args.agent_map, roles, args.default_agent_type)
    run_tag = hashlib.sha1(f"{run_dir.name}:{now_iso()}".encode("utf-8")).hexdigest()[:4]

    # 2) Login 3 local human accounts via POST /v1/auth/local-login
    role_entries: list[dict[str, Any]] = []
    for idx, role in enumerate(roles):
        email = f"{role}@local.test"
        display_name = role.replace("_", " ").title()
        login_body: dict[str, Any] = {"email": email, "display_name": display_name}
        if args.passcode:
            login_body["passcode"] = args.passcode
        login_res = api_request(args.endpoint, "POST", "/v1/auth/local-login", payload=login_body)
        session_token = login_res["data"]["session_token"]
        role_entries.append({
            "role": role,
            "is_owner": idx == 0,
            "email": email,
            "display_name": display_name,
            "bearer_token": session_token,
            "agent_name": sanitize_agent_name(task_dir.name, role, run_tag=run_tag),
            "agent_type": agent_types[role],
            "workdir": str((run_dir / "agents" / role).resolve()),
            "prompt_file": str((run_dir / "prompts" / f"{role}.md").resolve()),
        })

    # Copy each role's private prompt into its own isolated workingDir as ROLE_BRIEF.md
    for entry in role_entries:
        src_prompt = Path(entry["prompt_file"])
        dst_brief = Path(entry["workdir"]) / "ROLE_BRIEF.md"
        if src_prompt.is_file():
            dst_brief.write_text(src_prompt.read_text(encoding="utf-8"), encoding="utf-8")

    owner = role_entries[0]
    ws_name = f"Baseline - {task_dir.name} ({run_tag})"
    ws_res = api_request(
        args.endpoint,
        "POST",
        "/v1/workspaces",
        payload={"name": ws_name},
        headers={"Authorization": f"Bearer {owner['bearer_token']}"},
    )
    ws_data = ws_res["data"]
    workspace_id = ws_data["workspaceId"]
    workspace_slug = ws_data["slug"]
    workspace_token = ws_data["token"]

    # 3) Invite & join the remaining human roles as workspace members
    invite_url = None
    if len(role_entries) > 1:
        inv_res = api_request(
            args.endpoint,
            "POST",
            f"/v1/workspaces/{workspace_id}/invites",
            payload={"role": "member"},
            headers={"Authorization": f"Bearer {owner['bearer_token']}"},
        )
        invite_url = inv_res["data"]["url"]
        invite_token = invite_url.rsplit("/", 1)[-1]
        for member in role_entries[1:]:
            api_request(
                args.endpoint,
                "POST",
                f"/v1/invites/{invite_token}/accept",
                headers={"Authorization": f"Bearer {member['bearer_token']}"},
            )

    # 4) Create one public shared channel containing ALL 3 agents and ALL 3 human roles
    channel_name = f"collab-{run_tag}"
    api_request(
        args.endpoint,
        "POST",
        "/v1/events",
        payload={
            "type": "network.channel.create",
            "source": f"human:{owner['email']}",
            "target": "network",
            "network": workspace_id,
            "payload": {
                "name": channel_name,
                "title": f"{task_dir.name} 协同频道",
                "title_manually_set": True,
                "visibility": "public",
                "participants": [r["agent_name"] for r in role_entries],
                "human_participants": [r["email"] for r in role_entries],
                "master": owner["agent_name"],
            },
        },
        headers={"X-Workspace-Token": workspace_token},
    )

    persisted_roles = [{k: v for k, v in entry.items() if k != "bearer_token"} for entry in role_entries]
    oa_meta = {
        "task_dir": str(task_dir),
        "task_name": task_dir.name,
        "run_dir": str(run_dir),
        "run_tag": run_tag,
        "topology": args.topology,
        "connector_bin": str(Path(args.connector_bin).resolve()),
        "endpoint": args.endpoint.rstrip("/"),
        "frontend_url": args.frontend_url.rstrip("/"),
        "workspace_id": workspace_id,
        "workspace_slug": workspace_slug,
        "workspace_token": workspace_token,
        "workspace_url": f"{args.frontend_url.rstrip('/')}/{workspace_slug}",
        "channel_name": channel_name,
        "invite_url": invite_url,
        "roles": persisted_roles,
        "created_at": now_iso(),
    }
    (run_dir / "openagents_run.json").write_text(
        json.dumps(oa_meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    connect_ps1 = write_connect_script(run_dir=run_dir)
    kickoff_py = write_kickoff_script(run_dir=run_dir)

    print(f"[OK] OpenAgents Baseline run ready: {run_dir}")
    print(f"  Workspace URL : {oa_meta['workspace_url']}")
    print(f"  Shared Channel: #{channel_name}")
    print(f"  Invite Link   : {invite_url or '(single role)'}")
    print("  Browser Multi-Account Logins (open in separate browsers / incognito):")
    for r in persisted_roles:
        print(f"    - {r['role']:28s} email={r['email']:34s} agent=@{r['agent_name']} ({r['agent_type']})")
    print(f"  Connect Agents: powershell -ExecutionPolicy Bypass -File \"{connect_ps1}\"")
    print(f"  Kickoff (DM)  : python \"{kickoff_py}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
