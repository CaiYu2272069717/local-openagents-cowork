param(
    [string]$BindHost = "127.0.0.1",
    [int]$BackendPort = 8200,
    [int]$FrontendPort = 3201,
    [string]$RuntimeRoot = "D:\ZJU\gradulation-design\1203\cowork-rq-runtime",
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "openagents\workspace\backend"
$FrontendDir = Join-Path $RepoRoot "openagents\workspace\frontend"
$VenvPython = "D:\ZJU\gradulation-design\1126\openagents\openagents\workspace\backend\.venv\Scripts\python.exe"
$PidFile = Join-Path $RuntimeRoot "pids.json"

New-Item -ItemType Directory -Force -Path "$RuntimeRoot\data", "$RuntimeRoot\files", "$RuntimeRoot\logs" | Out-Null

function New-RandomSecret() {
    $bytes = New-Object byte[] 36
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")
}

function Wait-HttpReady([string]$Url, [int]$Attempts, [int]$DelayMs) {
    for ($i = 0; $i -lt $Attempts; $i++) {
        Start-Sleep -Milliseconds $DelayMs
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400) { return $true }
        } catch {}
    }
    return $false
}

$SecretFile = Join-Path $RuntimeRoot "session_secret.txt"
if (-not (Test-Path $SecretFile)) {
    Set-Content -Path $SecretFile -Value (New-RandomSecret) -Encoding UTF8 -NoNewline
}
$SessionSecret = (Get-Content -Path $SecretFile -Raw -Encoding UTF8).Trim()

$DbPath = (Join-Path $RuntimeRoot "data\cowork_rq.db").Replace("\", "/")
$FilesPath = Join-Path $RuntimeRoot "files"

$env:DATABASE_URL = "sqlite:///$DbPath"
$env:LOCAL_FILES_DIR = $FilesPath
$env:LOCAL_AUTH_ENABLED = "true"
$env:LOCAL_AUTH_SHARED_PASSCODE = ""
$env:WORKSPACE_SESSION_SECRET = $SessionSecret
$env:FRONTEND_BASE_URL = "http://localhost:$FrontendPort"
$env:CORS_ORIGINS = "http://localhost:$FrontendPort,http://127.0.0.1:$FrontendPort"
$env:PYTHONPATH = $BackendDir

$backendOut = Join-Path $RuntimeRoot "logs\backend.stdout.log"
$backendErr = Join-Path $RuntimeRoot "logs\backend.stderr.log"

$backendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", $BindHost, "--port", "$BackendPort" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $backendOut `
    -RedirectStandardError $backendErr `
    -PassThru

Write-Host "[BACKEND] Started PID=$($backendProc.Id) on http://${BindHost}:${BackendPort}"

$frontendProc = $null
if (-not $SkipFrontend) {
    $env:NEXT_PUBLIC_WORKSPACE_BACKEND_URL = "http://${BindHost}:${BackendPort}"
    $env:NEXT_PUBLIC_LOCAL_AUTH_ENABLED = "true"
    $env:PORT = "$FrontendPort"
    $frontendOut = Join-Path $RuntimeRoot "logs\frontend.stdout.log"
    $frontendErr = Join-Path $RuntimeRoot "logs\frontend.stderr.log"
    $nextBin = Join-Path $FrontendDir "node_modules\next\dist\bin\next"
    $frontendProc = Start-Process -FilePath "node" `
        -ArgumentList $nextBin, "dev", "--webpack", "--hostname", "127.0.0.1", "--port", "$FrontendPort" `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardOutput $frontendOut `
        -RedirectStandardError $frontendErr `
        -PassThru
    Write-Host "[FRONTEND] Started PID=$($frontendProc.Id) on http://localhost:${FrontendPort}"
}

@{
    backend_pid = $backendProc.Id
    frontend_pid = if ($frontendProc) { $frontendProc.Id } else { $null }
    backend_port = $BackendPort
    frontend_port = $FrontendPort
    runtime_root = $RuntimeRoot
    started_at = (Get-Date).ToString("o")
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

if (-not (Wait-HttpReady "http://${BindHost}:${BackendPort}/health" 30 500) -or $backendProc.HasExited) {
    Write-Error "Backend failed health check on http://${BindHost}:${BackendPort}/health. See $backendErr"
    exit 1
}
Write-Host "[OK] Backend ready:  http://${BindHost}:${BackendPort}/health"

if (-not $SkipFrontend) {
    if (-not (Wait-HttpReady "http://localhost:${FrontendPort}/login" 60 1000) -or $frontendProc.HasExited) {
        Write-Error "Frontend failed health check on http://localhost:${FrontendPort}/login. See $frontendErr"
        exit 1
    }
    Write-Host "[OK] Frontend ready: http://localhost:${FrontendPort}/login"
}
