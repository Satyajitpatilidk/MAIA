param([switch]$InspectOnly)
$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path $PSScriptRoot 'setup_mysql_phase1.py'
$venvPython = Join-Path $PSScriptRoot '..\venv\Scripts\python.exe'
$pythonExe = if (Test-Path -LiteralPath $venvPython) { (Resolve-Path -LiteralPath $venvPython).Path } else { (Get-Command python -ErrorAction Stop).Source }
if ($InspectOnly) {
    & $pythonExe $scriptPath --inspect-only
} else {
    & $pythonExe $scriptPath
}
exit $LASTEXITCODE
