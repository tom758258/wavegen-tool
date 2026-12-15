#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
$Repo = Split-Path $PSScriptRoot
Push-Location $Repo
try {
    $Python = Join-Path $Repo '.venv/Scripts/python.exe'
    & $Python scripts/packaging_acceptance.py build-release
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
