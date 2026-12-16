#Requires -Version 5.1
[CmdletBinding()]
param(
    [string]$OutputRoot = '.tmp_tests/release_acceptance'
)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot
Push-Location $Repo
try {
    $Python = Join-Path $Repo '.venv/Scripts/python.exe'
    & $Python scripts/packaging_acceptance.py acceptance --output-root $OutputRoot
    if ($LASTEXITCODE -ne 0) { throw 'Windows artifact acceptance failed.' }
} finally {
    Pop-Location
}
