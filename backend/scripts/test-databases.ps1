[CmdletBinding()]
param(
    [ValidateSet('sqlserver', 'mysql')]
    [string]$Engine = 'sqlserver',
    [switch]$RequireConfiguredTargets
)

$ErrorActionPreference = 'Stop'
$backendDir = Split-Path -Parent $PSScriptRoot
$python = Join-Path $backendDir 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $python = 'python'
}

$targets = @()
if ($Engine -eq 'sqlserver') {
    $targets += 'TEST_SQLSERVER_URL'
    $targets += 'TEST_SQLSERVER_ADOPTION_URL'
    $targets += 'TEST_SQLSERVER_INCOMPATIBLE_URL'
}
if ($Engine -eq 'mysql') {
    $targets += 'TEST_MYSQL_URL'
    $targets += 'TEST_MYSQL_ADOPTION_URL'
    $targets += 'TEST_MYSQL_INCOMPATIBLE_URL'
}
$missing = @()
foreach ($target in $targets) {
    if (-not [Environment]::GetEnvironmentVariable($target)) {
        $missing += $target
    }
}
if ($missing.Count -and $RequireConfiguredTargets) {
    throw "Required disposable test target(s) are not configured: $($missing -join ', '). No database was contacted."
}
foreach ($name in $missing) {
    Write-Warning "$name is not configured; its live integration cases will be reported as skipped."
}

Push-Location $backendDir
try {
    $selector = if ($Engine -eq 'sqlserver') { 'not mysql' } else { 'not mssql' }
    & $python -m pytest -q -k $selector tests/test_revision13_migrations.py tests/test_revision13_migration_lock.py
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
