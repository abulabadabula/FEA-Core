[CmdletBinding()]
param([switch]$Check, [switch]$OpenBrowser, [switch]$CopyToken)

$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$backendRoot = Join-Path $projectRoot 'backend'
$runtimeRoot = Join-Path $backendRoot '.fea-data\manual-test'
$pythonPath = Join-Path $backendRoot '.venv\Scripts\python.exe'
$pgControl = Join-Path $backendRoot '.tools\postgresql\pgsql\bin\pg_ctl.exe'
$pgData = Join-Path $runtimeRoot 'postgres-data'
$envFile = Join-Path $runtimeRoot 'installation\.env'
$credentialFile = Join-Path $runtimeRoot 'installation\credential.json'
$vitePath = Join-Path $projectRoot 'frontend\node_modules\vite\bin\vite.js'
$stateFile = Join-Path $runtimeRoot 'processes.json'

function Read-ProcessState {
    $state = @{}
    if (Test-Path -LiteralPath $stateFile) {
        $saved = Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($property in $saved.PSObject.Properties) { $state[$property.Name] = [int]$property.Value }
    }
    return $state
}
function Test-LocalProcess([int]$ProcessId, [string]$Service) {
    if ($ProcessId -le 0) { return $false }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction SilentlyContinue
    if (-not $process -or -not $process.CommandLine) { return $false }
    if ($Service -eq 'frontend') {
        return $process.CommandLine.IndexOf($vitePath, [StringComparison]::OrdinalIgnoreCase) -ge 0
    }
    return ($process.CommandLine.IndexOf($envFile, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and
        $process.CommandLine -match ("fea_backend\.cli\s+" + [regex]::Escape($Service) + '\b'))
}
function Quoted([string]$Value) { return '"' + $Value + '"' }
function Save-ProcessState { $script:servicePids | ConvertTo-Json | Set-Content -LiteralPath $stateFile -Encoding UTF8 }

foreach ($required in @($pythonPath, $pgControl, (Join-Path $pgData 'PG_VERSION'), (Join-Path $runtimeRoot 'postgres-private.json'), (Join-Path $runtimeRoot 'installation\installation.json'), $envFile, $credentialFile, $vitePath)) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Required existing local file not found: $required. This script never initializes or replaces a database."
    }
}
$nodePath = (Get-Command node -ErrorAction Stop).Source
$credential = Get-Content -LiteralPath $credentialFile -Raw -Encoding UTF8 | ConvertFrom-Json
$credentialExpiry = if ($credential.expires_at -is [DateTime]) { [DateTimeOffset]$credential.expires_at } else {
    [DateTimeOffset]::Parse([string]$credential.expires_at, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind)
}
if ($credentialExpiry -le [DateTimeOffset]::UtcNow) {
    throw 'The local login credential has expired. Rotate it using the identity administration tools; do not initialize over the existing database.'
}
$servicePids = Read-ProcessState
if ($Check) {
    Write-Host 'Existing database, private configuration, login credential, Python and Vite files found.'
    Write-Host "Local credential expires: $($credentialExpiry.ToString('yyyy-MM-dd HH:mm zzz'))"
    foreach ($service in @('serve', 'worker', 'scheduler', 'frontend')) {
        Write-Host ("{0}: {1}" -f $service, $(if (Test-LocalProcess $servicePids[$service] $service) { 'running' } else { 'stopped' }))
    }
    Write-Host 'Check only: no services started, files changed or credentials copied.'
    return
}

# Refuse unrelated listeners. Never stop another project's application to reclaim a port.
foreach ($entry in @(@{ Port = 8000; Service = 'serve' }, @{ Port = 5173; Service = 'frontend' })) {
    $listener = Get-NetTCPConnection -State Listen -LocalPort $entry.Port -ErrorAction SilentlyContinue
    if ($listener -and -not (Test-LocalProcess $servicePids[$entry.Service] $entry.Service)) {
        throw "Port $($entry.Port) is already occupied by an untracked process. Nothing has been stopped."
    }
}

$pgStatus = Start-Process -FilePath $pgControl -ArgumentList @('-D', (Quoted $pgData), 'status') -WindowStyle Hidden -Wait -PassThru `
    -RedirectStandardOutput (Join-Path $runtimeRoot 'postgres-status.stdout.log') -RedirectStandardError (Join-Path $runtimeRoot 'postgres-status.stderr.log')
if ($pgStatus.ExitCode -ne 0) {
    if ($pgStatus.ExitCode -ne 3) { throw 'Unable to check PostgreSQL status. Inspect postgres-status.stderr.log; not starting another instance.' }
    $pgState = Get-Content -LiteralPath (Join-Path $runtimeRoot 'postgres-private.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if (Get-NetTCPConnection -State Listen -LocalPort $pgState.port -ErrorAction SilentlyContinue) {
        throw 'The dedicated database port is occupied. Refusing to start another cluster.'
    }
    $pgStart = Start-Process -FilePath $pgControl -ArgumentList @('-D', (Quoted $pgData), '-l', (Quoted (Join-Path $runtimeRoot 'postgres.log')),
        '-w', '-t', '30', 'start', '-o', (Quoted "-h 127.0.0.1 -p $($pgState.port) -c max_connections=60 -c shared_buffers=64MB")) `
        -WindowStyle Hidden -Wait -PassThru -RedirectStandardOutput (Join-Path $runtimeRoot 'postgres-start.stdout.log') `
        -RedirectStandardError (Join-Path $runtimeRoot 'postgres-start.stderr.log')
    if ($pgStart.ExitCode -ne 0) { throw 'PostgreSQL did not start. Inspect postgres-start.stderr.log and postgres.log.' }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
foreach ($service in @('serve', 'worker', 'scheduler')) {
    if (Test-LocalProcess $servicePids[$service] $service) { Write-Host "$service is already running."; continue }
    $stopFile = Join-Path $runtimeRoot "$service.stop"
    if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile }
    $process = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'fea_backend.cli', $service,
        '--env-file', (Quoted $envFile), '--stop-file', (Quoted $stopFile)) -WorkingDirectory $backendRoot -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $runtimeRoot "$service-$stamp.stdout.log") `
        -RedirectStandardError (Join-Path $runtimeRoot "$service-$stamp.stderr.log") -PassThru
    $servicePids[$service] = $process.Id
    Save-ProcessState
}

if (-not (Test-LocalProcess $servicePids['frontend'] 'frontend')) {
    $frontendEnvironment = @{
        VITE_FEA_PROFILE = 'local'; VITE_FEA_API_URL = 'http://127.0.0.1:8000';
        VITE_FEA_TENANT_ID = [string]$credential.tenant_id
    }
    $previousEnvironment = @{}
    try {
        foreach ($name in $frontendEnvironment.Keys) {
            $previousEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
            [Environment]::SetEnvironmentVariable($name, $frontendEnvironment[$name], 'Process')
        }
        $process = Start-Process -FilePath $nodePath -ArgumentList @((Quoted $vitePath), '--host', '127.0.0.1', '--port', '5173', '--strictPort') `
            -WorkingDirectory (Join-Path $projectRoot 'frontend') -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $runtimeRoot "frontend-$stamp.stdout.log") `
            -RedirectStandardError (Join-Path $runtimeRoot "frontend-$stamp.stderr.log") -PassThru
        $servicePids['frontend'] = $process.Id
        Save-ProcessState
    } finally {
        foreach ($name in $previousEnvironment.Keys) { [Environment]::SetEnvironmentVariable($name, $previousEnvironment[$name], 'Process') }
    }
}

$ready = $false
$lastReadiness = 'API not reachable yet.'
$migrationRequired = $false
Add-Type -AssemblyName System.Net.Http
$httpClient = New-Object System.Net.Http.HttpClient
$httpClient.Timeout = [TimeSpan]::FromSeconds(3)
$deadline = [DateTime]::UtcNow.AddSeconds(90)
try {
    while ([DateTime]::UtcNow -lt $deadline) {
        try {
            $response = $httpClient.GetAsync('http://127.0.0.1:8000/api/v1/health/ready').GetAwaiter().GetResult()
            try {
                $body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
                $lastReadiness = "HTTP $([int]$response.StatusCode): $($body.code); checks: $($body.checks | ConvertTo-Json -Compress)"
                if ($body.checks.schema -eq 'migration_required') { $migrationRequired = $true; break }
                if ([int]$response.StatusCode -eq 200) {
                    $frontend = Invoke-WebRequest -Uri 'http://127.0.0.1:5173/login' -UseBasicParsing -TimeoutSec 3
                    if ($frontend.StatusCode -eq 200) { $ready = $true; break }
                }
            } finally { $response.Dispose() }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
} finally { $httpClient.Dispose() }
if ($migrationRequired) {
    throw "Database schema upgrade required; existing data has NOT been reset or migrated. $lastReadiness. Back up and review the forward migration before restarting. Token was not copied; use .\Copy-LocalToken.ps1 separately. Stop launched services with .\Stop-Local.ps1."
}
if (-not $ready) {
    throw "Readiness failed. $lastReadiness. Inspect logs in $runtimeRoot. Token was not copied; use .\Copy-LocalToken.ps1 separately. Use Stop-Local.ps1 to stop launched services."
}
if ($CopyToken) { & (Join-Path $PSScriptRoot 'Copy-LocalToken.ps1') }
if ($OpenBrowser) { Start-Process 'http://127.0.0.1:5173/login' }
Write-Host 'Ready: http://127.0.0.1:5173/login (API: http://127.0.0.1:8000)'
Write-Host 'Tenant is prefilled. The existing database and results are preserved.'
Write-Host "Logs: $runtimeRoot"
Write-Host 'Stop with: .\Stop-Local.ps1'
