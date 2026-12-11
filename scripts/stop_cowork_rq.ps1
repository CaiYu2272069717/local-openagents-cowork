param(
    [string]$RuntimeRoot = "D:\ZJU\gradulation-design\1203\cowork-rq-runtime"
)

$PidFile = Join-Path $RuntimeRoot "pids.json"
if (-not (Test-Path $PidFile)) {
    Write-Host "No pids.json found at $PidFile."
    exit 0
}
$info = Get-Content -Path $PidFile -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($k in @("backend_pid", "frontend_pid")) {
    $p = $info.$k
    if ($p) {
        try {
            Stop-Process -Id ([int]$p) -Force -ErrorAction SilentlyContinue
            Write-Host "[STOP] Stopped $k ($p)"
        } catch {}
    }
}
Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "[OK] cowork-rq stopped."
