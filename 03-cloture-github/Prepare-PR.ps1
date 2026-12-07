[CmdletBinding()]
param([string]$Python = ".venv/Scripts/python.exe")

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    & $Python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Échec de pytest." }
    & $Python -m testrepair.cli verify
    if ($LASTEXITCODE -ne 0) { throw "Échec de testrepair verify." }
    & $Python handoff/partie-a/verify.py
    if ($LASTEXITCODE -ne 0) { throw "Échec des références indépendantes de la remise A." }
    git diff --check
    if ($LASTEXITCODE -ne 0) { throw "Le diff contient des problèmes d'espacement." }
    git status --short --branch
} finally {
    Pop-Location
}
