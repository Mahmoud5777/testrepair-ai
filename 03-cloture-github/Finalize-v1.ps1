[CmdletBinding()]
param(
    [string]$Python = $(if ($IsWindows -or $PSVersionTable.PSVersion.Major -lt 6) { ".venv/Scripts/python.exe" } else { ".venv/bin/python" }),
    [string]$Output = "dist/testrepair-ai-v1.0-candidate.zip",
    [string[]]$IncludeResults = @()
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
    $archiveArgs = @("--output", $Output)
    foreach ($path in $IncludeResults) {
        if (Test-Path -LiteralPath $path -PathType Container) { $archiveArgs += @("--results", $path) }
        else { Write-Warning "Dossier de résultats absent du ZIP ($path)." }
    }
    & $Python "03-cloture-github/build_archive.py" @archiveArgs
    if ($LASTEXITCODE -ne 0) { throw "La construction du ZIP a échoué." }
} finally {
    Pop-Location
}
