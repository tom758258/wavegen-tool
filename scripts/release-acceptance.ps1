#Requires -Version 5.1
param(
    [ValidateSet('Auto', 'Full')][string]$TestMode = 'Auto',
    [string]$OutputRoot = '.tmp_tests/release_acceptance'
)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot
Push-Location $Repo
try {
    $Python = Join-Path $Repo '.venv/Scripts/python.exe'
    $TestMode = if ($TestMode -ieq 'Full') { 'Full' } else { 'Auto' }
    & $Python scripts/packaging_acceptance.py acceptance --test-mode $TestMode --output-root $OutputRoot
    if ($LASTEXITCODE -ne 0) { throw 'Windows artifact acceptance failed.' }
} finally {
    Pop-Location
}
