param(
    [switch]$StopPostgres
)

$Root = Split-Path -Parent $PSScriptRoot
$WorkspaceDir = Join-Path $Root "openagents\workspace"
if (-not (Test-Path $WorkspaceDir)) {
    $WorkspaceDir = Join-Path $Root "openagents\openagents\workspace"
}
$PidFile = Join-Path $Root ".local_openagents_pids.json"

if (Test-Path $PidFile) {
    $data = Get-Content -Path $PidFile -Raw | ConvertFrom-Json
    foreach ($pidKey in @("backend_pid", "frontend_pid")) {
        $p = $data.$pidKey
        if ($p) {
            try {
                & taskkill /F /T /PID $p 2>$null | Out-Null
                Write-Host "[STOP] Killed $pidKey=$p"
            } catch {}
        }
    }
    Remove-Item -Force $PidFile -ErrorAction SilentlyContinue
} else {
    Write-Host "[INFO] No PID file found at $PidFile"
}

if ($StopPostgres) {
    docker compose -f (Join-Path $WorkspaceDir "docker-compose.local-db.yml") down
}
