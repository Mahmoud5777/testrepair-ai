[CmdletBinding()]
param(
    [string]$ResultsRoot = "results/groq-v1",
    [string]$Selection,
    [string]$Reviews,
    [string]$Output = "reports/groq-v1",
    [string]$Python = ".venv/Scripts/python.exe"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

Push-Location $repo
try {
    $reportArgs = @("report", "--results", $ResultsRoot, "--labels", "evaluation/labels.json", "--output", $Output)
    if ($Selection) { $reportArgs += @("--selection", $Selection) }
    if ($Reviews) { $reportArgs += @("--reviews", $Reviews) }
    & $Python -m testrepair.cli @reportArgs
    if ($LASTEXITCODE -ne 0) { throw "La génération du rapport a échoué (code $LASTEXITCODE)." }
} finally {
    Pop-Location
}
