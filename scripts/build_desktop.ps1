#Requires -Version 5.1
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot
Push-Location $Repo
try {
    $Python = Join-Path $Repo '.venv/Scripts/python.exe'
    & $Python scripts/packaging_acceptance.py build-desktop
    if ($LASTEXITCODE -ne 0) { throw 'Windows desktop build failed.' }
} finally {
    Pop-Location
}
