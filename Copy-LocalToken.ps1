[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$credentialFile = Join-Path $PSScriptRoot 'backend\.fea-data\manual-test\installation\credential.json'
if (-not (Test-Path -LiteralPath $credentialFile)) { throw 'Local credential file not found. Do not initialize over an existing database.' }
$credential = Get-Content -LiteralPath $credentialFile -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not ($credential.token -is [string]) -or [string]::IsNullOrWhiteSpace($credential.token)) { throw 'Local credential contains no access token.' }
$expiry = if ($credential.expires_at -is [DateTime]) { [DateTimeOffset]$credential.expires_at } else {
    [DateTimeOffset]::Parse([string]$credential.expires_at, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::RoundtripKind)
}
if ($expiry -le [DateTimeOffset]::UtcNow) { throw 'Local access token expired. Rotate the credential; do not reset the database.' }
Set-Clipboard -Value $credential.token -ErrorAction Stop
Write-Host 'Local access token copied. Paste into Access token on the login page. The token is not printed.'
