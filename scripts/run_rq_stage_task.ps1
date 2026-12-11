param(
    [Parameter(Mandatory=$true)][string]$TaskName,
    [Parameter(Mandatory=$true)][string]$RunName,
    [string]$Endpoint = "http://127.0.0.1:8200",
    [string]$FrontendUrl = "http://127.0.0.1:3201",
    [int]$QuietSec = 25,
    [int]$SettleSec = 45,
    [int]$SettleTimeout = 480
)

$ErrorActionPreference = "Stop"
$Repo = (Resolve-Path (Split-Path -Parent $PSScriptRoot)).Path
$Py = "D:\ZJU\gradulation-design\1126\openagents\openagents\workspace\backend\.venv\Scripts\python.exe"
$Agn = "$Repo\openagents\packages\agent-connector\bin\agent-connector.js"
$TaskDir = "$Repo\multiagent_office_benchmark\tasks\$TaskName"
$RunDir = "D:\ZJU\gradulation-design\1203\cowork-rq-runtime\runs\$RunName"

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $RunDir) | Out-Null

Write-Host "=== [$TaskName] Step 1: Setup & Connect 3 Specialist + 1 Coordinator Codex agents ==="
& $Py "$Repo\scripts\benchmark_bridge\setup_benchmark_run.py" `
    --task-dir $TaskDir `
    --run-dir $RunDir `
    --endpoint $Endpoint `
    --frontend-url $FrontendUrl `
    --default-agent-type codex `
    --with-coordinator `
    --force
if ($LASTEXITCODE -ne 0) { throw "setup_benchmark_run failed for $TaskName" }

powershell -ExecutionPolicy Bypass -File "$RunDir\connect_agents.ps1"
if ($LASTEXITCODE -ne 0) { throw "connect_agents failed for $TaskName" }

$Meta = Get-Content "$RunDir\openagents_run.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$BridgeOut = "$RunDir\bridge_stdout.log"
$BridgeErr = "$RunDir\bridge_stderr.log"
$DirOut = "$RunDir\director_stdout.log"
$DirErr = "$RunDir\director_stderr.log"

$bridgeProc = $null
$dirProc = $null
try {
    Write-Host "=== [$TaskName] Step 2: Start stage bridge & stage director ==="
    $bridgeProc = Start-Process -FilePath $Py `
        -ArgumentList "$Repo\scripts\benchmark_bridge\inbox_wakeup_bridge.py", "--run-dir", $RunDir, "--mode", "auto", "--stage-auto", "--stage-quiet-sec", "$QuietSec", "--poll-interval", "2.0" `
        -WorkingDirectory $Repo `
        -RedirectStandardOutput $BridgeOut `
        -RedirectStandardError $BridgeErr `
        -PassThru

    $dirProc = Start-Process -FilePath $Py `
        -ArgumentList "$Repo\multiagent_office_benchmark\scripts\run_director.py", "watch", "--run-dir", $RunDir, "--mode", "stage" `
        -WorkingDirectory $Repo `
        -RedirectStandardOutput $DirOut `
        -RedirectStandardError $DirErr `
        -PassThru

    Start-Sleep -Seconds 2
    Write-Host "=== [$TaskName] Step 3: Kickoff private role DMs ==="
    & $Py "$RunDir\kickoff_prompts.py" --delay 3.0
    if ($LASTEXITCODE -ne 0) { throw "kickoff_prompts failed for $TaskName" }

    Write-Host "=== [$TaskName] Step 4: Waiting for all stage events to inject (director PID=$($dirProc.Id)) ==="
    $dirProc.WaitForExit()
    Get-Content $DirOut -ErrorAction SilentlyContinue | Write-Host

    Write-Host "=== [$TaskName] Step 5: Waiting for deliverables & quiet convergence ==="
    $ErrorActionPreference = "Continue"
    & $Py "$Repo\scripts\benchmark_bridge\wait_run_complete.py" --run-dir $RunDir --quiet-sec $SettleSec --timeout-sec $SettleTimeout
    $ErrorActionPreference = "Stop"
} finally {
    if ($bridgeProc -and -not $bridgeProc.HasExited) {
        & taskkill /F /T /PID $bridgeProc.Id 2>$null | Out-Null
    }
    if ($dirProc -and -not $dirProc.HasExited) {
        & taskkill /F /T /PID $dirProc.Id 2>$null | Out-Null
    }
    Write-Host "=== [$TaskName] Step 6: Graceful stop & clean daemon agents ==="
    $ErrorActionPreference = "Continue"
    & $Py "$Repo\scripts\benchmark_bridge\stop_benchmark_run.py" --run-dir $RunDir
    foreach ($r in $Meta.roles) {
        & node $Agn remove $r.agent_name 2>$null | Out-Null
    }
    if ($Meta.coordinator -and $Meta.coordinator.agent_name) {
        & node $Agn remove $Meta.coordinator.agent_name 2>$null | Out-Null
    }
    $ErrorActionPreference = "Stop"
}

Write-Host "=== [$TaskName] Step 7: Export collab_log & generate 3 judge prompts ==="
& $Py "$Repo\scripts\benchmark_bridge\export_collab_log.py" --run-dir $RunDir --run-score
if ($LASTEXITCODE -ne 0) { throw "export_collab_log failed for $TaskName" }

Write-Host "=== [$TaskName] COMPLETE: $RunDir (Workspace: $($Meta.workspace_url)) ==="
