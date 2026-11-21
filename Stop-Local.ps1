[CmdletBinding()]
param([switch]$Check)

$ErrorActionPreference = 'Stop'
$runtimeRoot = Join-Path $PSScriptRoot 'backend\.fea-data\manual-test'
$stateFile = Join-Path $runtimeRoot 'processes.json'
$envFile = Join-Path $runtimeRoot 'installation\.env'
$vitePath = Join-Path $PSScriptRoot 'frontend\node_modules\vite\bin\vite.js'
$pgControl = Join-Path $PSScriptRoot 'backend\.tools\postgresql\pgsql\bin\pg_ctl.exe'
$pgData = Join-Path $runtimeRoot 'postgres-data'
$pending = @()
if (Test-Path -LiteralPath $stateFile) {
    $state = Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($service in @('serve', 'worker', 'scheduler', 'frontend')) {
        $processId = [int]$state.$service
        if ($processId -le 0) { continue }
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$processId" -ErrorAction SilentlyContinue
        if (-not $process -or -not $process.CommandLine) { continue }
        $owned = if ($service -eq 'frontend') {
            $process.CommandLine.IndexOf($vitePath, [StringComparison]::OrdinalIgnoreCase) -ge 0
        } else {
            $process.CommandLine.IndexOf($envFile, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
                $process.CommandLine -match ("fea_backend\.cli\s+" + [regex]::Escape($service) + '\b')
        }
        if (-not $owned) { Write-Warning "Ignoring reused PID $processId; it does not belong to this service."; continue }
        if ($Check) { Write-Host "$service would be stopped (PID $processId)."; continue }
        if ($service -eq 'frontend') {
            Stop-Process -Id $processId -ErrorAction SilentlyContinue
        } else {
            New-Item -ItemType File -Path (Join-Path $runtimeRoot "$service.stop") -Force | Out-Null
            $pending += $processId
        }
    }
}
if ($Check) { Write-Host 'Check only: no stop signals sent; database unchanged.'; return }
$deadline = [DateTime]::UtcNow.AddSeconds(45)
do {
    $remaining = @($pending | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
    if (-not $remaining.Count) { break }
    Start-Sleep -Milliseconds 500
} while ([DateTime]::UtcNow -lt $deadline)
if ($remaining.Count) { throw 'Some services are still draining. Database remains running; inspect logs and retry Stop-Local.ps1.' }
if ((Test-Path -LiteralPath $pgControl) -and (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
    & $pgControl -D $pgData status *> $null
    if ($LASTEXITCODE -eq 0) {
        & $pgControl -D $pgData -w -t 30 stop -m fast
        if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL did not stop cleanly; inspect postgres.log.' }
    }
}
Write-Host 'Local frontend, backend services and dedicated PostgreSQL stopped. Models, results and credentials are preserved.'
