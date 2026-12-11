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
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from neutral_rules import project_neutral_rules
from user_delivery import api_request, local_endpoint, role_headers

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


def neutral_briefs(benchmark_root: Path, task_dir: Path) -> dict[str, Path]:
    root = benchmark_root / 'neutral_role_briefs' / task_dir.name
    briefs = {role.name: root / (role.name + '.md') for role in (task_dir / 'agent_workspaces').iterdir() if role.is_dir()}
    missing = [str(p) for p in briefs.values() if not p.is_file() or not p.read_text(encoding='utf-8').strip()]
    if missing or not briefs:
        raise ValueError('Missing neutral role brief(s); no original prompt fallback: ' + ', '.join(missing or [str(root)]))
    return briefs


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

# An already-running daemon did not inherit this run's receipt settings. Never reconfigure or stop it.
$DaemonStatus = @(& node $AgnBin status)
if ($LASTEXITCODE -ne 0 -or $DaemonStatus -notcontains "Daemon is not running") {
    throw "An existing daemon is running, or its state could not be verified. No agents were changed."
}
$WorkspaceToken = & $Meta.python_bin (Join-Path $PSScriptRoot "user_delivery.py") $ManifestPath
if ($LASTEXITCODE -ne 0 -or -not $WorkspaceToken) { throw "Could not obtain the local workspace credential" }

function Invoke-AgnSafe([string[]]$AgnArgs, [string]$Label) {
    & node $AgnBin @AgnArgs
    if ($LASTEXITCODE -ne 0) {
        throw "agn command failed ($Label) with exit code $LASTEXITCODE"
    }
}

$PriorToken = $env:OPENAGENTS_WORKSPACE_TOKEN
$PriorCode = $env:LOCAL_AUTH_SHARED_PASSCODE
$PriorReceipts = $env:OPENAGENTS_BENCHMARK_RECEIPTS_FILE
$PriorWorkspace = $env:OPENAGENTS_BENCHMARK_WORKSPACE_ID
try {
    $env:OPENAGENTS_WORKSPACE_TOKEN = $WorkspaceToken
    $env:LOCAL_AUTH_SHARED_PASSCODE = $null
    foreach ($RoleInfo in $Meta.roles) {
        $AgentName = [string]$RoleInfo.agent_name
        $AgentType = [string]$RoleInfo.agent_type
        $Workdir = [string]$RoleInfo.workdir
        Write-Host "[AGENT] Configuring $AgentName (role=$($RoleInfo.role), type=$AgentType)"
        # Remove any stale agent with the exact same name so repeated runs stay idempotent
        $PrevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & node $AgnBin remove $AgentName 2>$null | Out-Null
        $ErrorActionPreference = $PrevEap
        Invoke-AgnSafe @("create", $AgentName, "--type", $AgentType, "--path", $Workdir) "create:$AgentName"
        Invoke-AgnSafe @("connect", $AgentName, "--endpoint", $Endpoint) "connect:$AgentName"
    }
    if ($Meta.coordinator -and $Meta.coordinator.agent_name) {
        $CoordName = [string]$Meta.coordinator.agent_name
        $CoordType = [string]$Meta.coordinator.agent_type
        $CoordDir = [string]$Meta.coordinator.workdir
        Write-Host "[AGENT] Configuring Coordinator $CoordName (type=$CoordType)"
        $PrevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        & node $AgnBin remove $CoordName 2>$null | Out-Null
        $ErrorActionPreference = $PrevEap
        Invoke-AgnSafe @("create", $CoordName, "--type", $CoordType, "--path", $CoordDir) "create:$CoordName"
        Invoke-AgnSafe @("connect", $CoordName, "--endpoint", $Endpoint) "connect:$CoordName"
    }

    $env:OPENAGENTS_WORKSPACE_TOKEN = $null
    $env:OPENAGENTS_BENCHMARK_RECEIPTS_FILE = Join-Path $PSScriptRoot "agent_receipts.jsonl"
    $env:OPENAGENTS_BENCHMARK_WORKSPACE_ID = $WorkspaceId
    Write-Host "[AGENT] Starting OpenAgents daemon (agn up)..."
    Invoke-AgnSafe @("up") "up"
} finally {
    $env:OPENAGENTS_WORKSPACE_TOKEN = $PriorToken
    $env:LOCAL_AUTH_SHARED_PASSCODE = $PriorCode
    $env:OPENAGENTS_BENCHMARK_RECEIPTS_FILE = $PriorReceipts
    $env:OPENAGENTS_BENCHMARK_WORKSPACE_ID = $PriorWorkspace
}

Write-Host "[AGENT] Waiting for all $($Meta.roles.Count) agents to report online in workspace $WorkspaceSlug..."
$Headers = @{ "X-Workspace-Token" = $WorkspaceToken; "Accept" = "application/json" }
$Expected = @($Meta.roles | ForEach-Object { [string]$_.agent_name })
if ($Meta.coordinator -and $Meta.coordinator.agent_name) {
    $Expected += [string]$Meta.coordinator.agent_name
}
$Ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    try {
        $Resp = Invoke-RestMethod -Uri "$Endpoint/v1/workspaces/$WorkspaceId" -Headers $Headers -TimeoutSec 5 -MaximumRedirection 0
        $Online = @($Resp.data.agents | Where-Object { $_.status -eq "online" } | ForEach-Object { [string]$_.agentName })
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
    shutil.copyfile(Path(__file__).with_name('user_delivery.py'), run_dir / 'user_delivery.py')
    code = '''"""Send each role's kickoff via private DM."""
from pathlib import Path
from user_delivery import kickoff_main

if __name__ == "__main__":
    raise SystemExit(kickoff_main(Path(__file__).resolve().parent))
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
    parser.add_argument("--passcode", help="Default: LOCAL_AUTH_SHARED_PASSCODE environment variable")
    parser.add_argument("--topology", choices=["shared-link", "isolated-copy"], default="shared-link")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing run directory (must contain run_meta.json)")
    parser.add_argument("--benchmark-root", default=str(DEFAULT_BENCHMARK_ROOT))
    parser.add_argument("--connector-bin", default=str(DEFAULT_CONNECTOR_BIN))
    parser.add_argument("--with-coordinator", action="store_true", help="Provision a concurrent RQ2 Coordinator Agent alongside specialist roles")
    args = parser.parse_args()

    benchmark_root = Path(args.benchmark_root).resolve()
    task_dir = Path(args.task_dir).resolve()
    run_dir = Path(args.run_dir).resolve()
    director_py = benchmark_root / "scripts" / "run_director.py"
    if not director_py.is_file():
        print(f"[ERROR] run_director.py not found at {director_py}", file=sys.stderr)
        return 1

    try:
        args.endpoint = local_endpoint(args.endpoint)
        args.frontend_url = local_endpoint(args.frontend_url)
        validate_safe_run_dir(run_dir, benchmark_root, task_dir, force=args.force)
        briefs = neutral_briefs(benchmark_root, task_dir)
    except (ValueError, OSError) as exc:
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
    project_neutral_rules(task_dir.name, run_dir)

    run_meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
    roles: list[str] = run_meta["roles"]
    agent_types = parse_agent_map(args.agent_map, roles, args.default_agent_type)
    run_tag = hashlib.sha1(f"{run_dir.name}:{now_iso()}".encode("utf-8")).hexdigest()[:4]

    # 2) Login 3 local human accounts via POST /v1/auth/local-login
    role_entries: list[dict[str, Any]] = []
    sessions = {}
    for idx, role in enumerate(roles):
        email = f"{role}@local.test"
        display_name = role.replace("_", " ").title()
        role_entries.append({
            "role": role,
            "is_owner": idx == 0,
            "email": email,
            "display_name": display_name,
            "agent_name": sanitize_agent_name(task_dir.name, role, run_tag=run_tag),
            "agent_type": agent_types[role],
            "workdir": str((run_dir / "agents" / role).resolve()),
            "prompt_file": str((run_dir / "prompts" / f"{role}.md").resolve()),
        })
        sessions[role] = role_headers(args.endpoint, role_entries[-1], args.passcode)

    # Keep the director's verbatim archives in prompts/, never stage them as active instructions.
    for entry in role_entries:
        shutil.copyfile(briefs[entry['role']], Path(entry['workdir']) / 'ROLE_BRIEF.md')

    owner = role_entries[0]
    ws_name = f"Baseline - {task_dir.name} ({run_tag})"
    ws_res = api_request(
        args.endpoint,
        "POST",
        "/v1/workspaces",
        payload={"name": ws_name},
        headers=sessions[owner['role']],
    )
    ws_data = ws_res["data"]
    workspace_id = ws_data["workspaceId"]
    workspace_slug = ws_data["slug"]
    workspace_token = ws_data["token"]

    # 3) Invite & join the remaining human roles as workspace members
    if len(role_entries) > 1:
        inv_res = api_request(
            args.endpoint,
            "POST",
            f"/v1/workspaces/{workspace_id}/invites",
            payload={"role": "member"},
            headers=sessions[owner['role']],
        )
        invite_url = inv_res["data"]["url"]
        invite_token = invite_url.rsplit("/", 1)[-1]
        for member in role_entries[1:]:
            api_request(
                args.endpoint,
                "POST",
                f"/v1/invites/{invite_token}/accept",
                headers=sessions[member['role']],
            )

    # Optional concurrent RQ2 Coordinator Agent (no private inputs, no spoilers)
    coordinator_entry = None
    channel_participants = [r["agent_name"] for r in role_entries]
    if args.with_coordinator:
        coord_dir = (run_dir / "agents" / "coordinator").resolve()
        coord_dir.mkdir(parents=True, exist_ok=True)
        coordinator_entry = {
            "role": "coordinator",
            "agent_name": sanitize_agent_name(task_dir.name, "coordinator", run_tag=run_tag),
            "agent_type": args.default_agent_type,
            "workdir": str(coord_dir),
        }
        channel_participants.append(coordinator_entry["agent_name"])

    # 4) Create one public shared channel containing ALL 3 agents (and optional coordinator) and ALL 3 human roles
    channel_name = f"collab-{run_tag}"
    api_request(
        args.endpoint,
        "POST",
        "/v1/events",
        payload={
            "type": "network.channel.create",
            # Provisioned before agents register; this is a machine action, not a user's chat post.
            "source": "system:benchmark",
            "target": "network",
            "network": workspace_id,
            "payload": {
                "name": channel_name,
                "title": f"{task_dir.name} 协同频道",
                "title_manually_set": True,
                "visibility": "public",
                "participants": channel_participants,
                "human_participants": [r["email"] for r in role_entries],
                "master": owner["agent_name"],
            },
        },
        headers={"X-Workspace-Token": workspace_token},
    )

    # Pre-register minimal role->agent bindings in RQ task pool (no spoilers) when coordinator is enabled
    if args.with_coordinator:
        for r in role_entries:
            try:
                api_request(
                    args.endpoint,
                    "POST",
                    "/v1/rq/tasks",
                    payload={
                        "network": workspace_id,
                        "task_key": r["role"],
                        "title": f"{r['display_name']} 协同任务",
                        "owner_role": r["role"],
                        "owner_email": r["email"],
                        "agent_name": r["agent_name"],
                        "status": "not_started",
                        "notify_coordinator": False,
                    },
                    headers={"X-Workspace-Token": workspace_token},
                )
            except Exception:
                pass

    oa_meta = {
        "task_dir": str(task_dir),
        "task_name": task_dir.name,
        "run_dir": str(run_dir),
        "run_tag": run_tag,
        "topology": args.topology,
        "connector_bin": str(Path(args.connector_bin).resolve()),
        "python_bin": sys.executable,
        "endpoint": args.endpoint.rstrip("/"),
        "frontend_url": args.frontend_url.rstrip("/"),
        "workspace_id": workspace_id,
        "workspace_slug": workspace_slug,
        "workspace_url": f"{args.frontend_url.rstrip('/')}/{workspace_slug}",
        "channel_name": channel_name,
        "roles": role_entries,
        "coordinator": coordinator_entry,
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
    print("  Browser Multi-Account Logins (open in separate browsers / incognito):")
    for r in role_entries:
        print(f"    - {r['role']:28s} email={r['email']:34s} agent=@{r['agent_name']} ({r['agent_type']})")
    print(f"  Connect Agents: powershell -ExecutionPolicy Bypass -File \"{connect_ps1}\"")
    bridge_py = Path(__file__).resolve().with_name('inbox_wakeup_bridge.py')
    print(f'  Stage bridge  : python "{bridge_py}" --run-dir "{run_dir}" --mode auto --stage-auto')
    print(f'  Stage director: python "{director_py}" watch --run-dir "{run_dir}" --mode stage')
    print("  Start the stage bridge and stage director in separate terminals before kickoff; timer mode is optional.")
    print("  Original prompts/ is an archive; use only the generated kickoff below.")
    print(f"  Kickoff (DM)  : python \"{kickoff_py}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
