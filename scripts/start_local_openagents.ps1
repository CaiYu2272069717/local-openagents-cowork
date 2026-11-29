param(
    [ValidateSet("auto", "postgres", "sqlite")]
    [string]$DbMode = "auto",
    [string]$BindHost = "127.0.0.1",
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$WorkspaceDir = Join-Path $Root "openagents\workspace"
if (-not (Test-Path $WorkspaceDir)) {
    $WorkspaceDir = Join-Path $Root "openagents\openagents\workspace"
}
$BackendDir = Join-Path $WorkspaceDir "backend"
$FrontendDir = Join-Path $WorkspaceDir "frontend"
$PidFile = Join-Path $Root ".local_openagents_pids.json"

function New-RandomSecret() {
    $bytes = New-Object byte[] 36
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")
}

function Load-DotEnv([string]$EnvPath) {
    $vars = @{}
    if (-not (Test-Path $EnvPath)) { return $vars }
    foreach ($line in Get-Content -Path $EnvPath -Encoding UTF8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
        $idx = $trimmed.IndexOf("=")
        if ($idx -lt 1) { continue }
        $k = $trimmed.Substring(0, $idx).Trim()
        $v = $trimmed.Substring($idx + 1).Trim().Trim('"').Trim("'")
        $vars[$k] = $v
    }
    return $vars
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

# Ensure .env.local exists for backend & frontend, replacing placeholder JWT secret with a unique random secret
$BackendEnvPath = Join-Path $BackendDir ".env.local"
if (-not (Test-Path $BackendEnvPath)) {
    $tpl = Get-Content -Path (Join-Path $BackendDir ".env.local.example") -Raw -Encoding UTF8
    $tpl = $tpl.Replace("REPLACE_WITH_UNIQUE_RANDOM_SECRET", (New-RandomSecret))
    Set-Content -Path $BackendEnvPath -Value $tpl -Encoding UTF8
    Write-Host "[INIT] Created $BackendEnvPath with a fresh random WORKSPACE_SESSION_SECRET"
}
$FrontendEnvPath = Join-Path $FrontendDir ".env.local"
if (-not (Test-Path $FrontendEnvPath)) {
    Copy-Item (Join-Path $FrontendDir ".env.local.example") $FrontendEnvPath
    Write-Host "[INIT] Created $FrontendEnvPath from .env.local.example"
}

$envVars = Load-DotEnv $BackendEnvPath
foreach ($k in $envVars.Keys) {
    Set-Item -Path "Env:$k" -Value $envVars[$k]
}
if (-not $env:WORKSPACE_SESSION_SECRET -or $env:WORKSPACE_SESSION_SECRET -eq "REPLACE_WITH_UNIQUE_RANDOM_SECRET") {
    $freshSecret = New-RandomSecret
    $env:WORKSPACE_SESSION_SECRET = $freshSecret
    $rawEnv = Get-Content -Path $BackendEnvPath -Raw -Encoding UTF8
    $rawEnv = $rawEnv.Replace("REPLACE_WITH_UNIQUE_RANDOM_SECRET", $freshSecret)
    Set-Content -Path $BackendEnvPath -Value $rawEnv -Encoding UTF8
}

# Resolve DB mode
$dockerOk = $false
if ($DbMode -ne "sqlite") {
    try {
        docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { $dockerOk = $true }
    } catch { $dockerOk = $false }
}

if ($DbMode -eq "postgres" -or ($DbMode -eq "auto" -and $dockerOk -and ($env:DATABASE_URL -like "postgresql*"))) {
    Write-Host "[DB] Starting local PostgreSQL 16 via Docker Compose..."
    docker compose -f (Join-Path $WorkspaceDir "docker-compose.local-db.yml") up -d --wait
    if ($LASTEXITCODE -ne 0) { throw "Failed to start local Postgres container." }
    $env:DATABASE_URL = "postgresql://postgres:dev@127.0.0.1:5432/openagents_workspace"
    Write-Host "[DB] Running Alembic migrations..."
    Push-Location $BackendDir
    try {
        $env:PYTHONPATH = "."
        & (Join-Path $BackendDir ".venv\Scripts\alembic.exe") upgrade head
        if ($LASTEXITCODE -ne 0) { throw "Alembic migration failed." }
    } finally { Pop-Location }
} else {
    $dataDir = Join-Path $BackendDir "data"
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    if (-not ($env:DATABASE_URL -like "sqlite*")) {
        $env:DATABASE_URL = "sqlite:///./data/openagents_local.db"
    }
    Write-Host "[DB] Using local SQLite database: $env:DATABASE_URL"
}

$filesDir = Join-Path $BackendDir "data\files"
New-Item -ItemType Directory -Force -Path $filesDir | Out-Null

# Start Backend (uvicorn on loopback by default)
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "Backend virtualenv not found at $VenvPython."
}

$env:PYTHONPATH = "."
$backendOut = Join-Path $BackendDir "data\backend_stdout.log"
$backendErr = Join-Path $BackendDir "data\backend_stderr.log"
$backendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", $BindHost, "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $backendOut `
    -RedirectStandardError $backendErr `
    -PassThru

Write-Host "[BACKEND] Started uvicorn PID=$($backendProc.Id) on http://${BindHost}:8000"

$frontendProc = $null
if (-not $SkipFrontend) {
    $frontendOut = Join-Path $BackendDir "data\frontend_stdout.log"
    $frontendErr = Join-Path $BackendDir "data\frontend_stderr.log"
    $npmCmd = (Get-Command npm.cmd -ErrorAction SilentlyContinue).Source
    if (-not $npmCmd) { $npmCmd = "npm" }
    $frontendProc = Start-Process -FilePath $npmCmd `
        -ArgumentList "run", "dev" `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardOutput $frontendOut `
        -RedirectStandardError $frontendErr `
        -PassThru
    Write-Host "[FRONTEND] Started Next.js PID=$($frontendProc.Id) on http://localhost:3001"
}

$pidData = @{
    backend_pid = $backendProc.Id
    frontend_pid = if ($frontendProc) { $frontendProc.Id } else { $null }
    database_url = $env:DATABASE_URL
    bind_host = $BindHost
    started_at = (Get-Date).ToString("o")
}
$pidData | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

# Probe backend readiness (fail nonzero if unreachable or process exited)
if (-not (Wait-HttpReady "http://127.0.0.1:8000/health" 30 500) -or $backendProc.HasExited) {
    Write-Error "Backend failed health check on http://127.0.0.1:8000/health. See $backendErr"
    exit 1
}
Write-Host "[OK] OpenAgents Backend ready:  http://127.0.0.1:8000/health"

if (-not $SkipFrontend) {
    if (-not (Wait-HttpReady "http://localhost:3001/login" 60 1000) -or $frontendProc.HasExited) {
        Write-Error "Frontend failed health check on http://localhost:3001/login. See $frontendErr"
        exit 1
    }
    Write-Host "[OK] OpenAgents Frontend ready: http://localhost:3001/login"
}
