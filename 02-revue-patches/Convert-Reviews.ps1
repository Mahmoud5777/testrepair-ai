[CmdletBinding()]
param(
    [string]$InputCsv = "02-revue-patches/reviews_template.csv",
    [string]$ResultsRoot = "results/groq-v1",
    [string]$Selection,
    [string]$OutputJson = "results/groq-v1-reviews.json"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot

function Resolve-LocalPath([string]$Path) {
    if ([IO.Path]::IsPathRooted($Path)) { return [IO.Path]::GetFullPath($Path) }
    return [IO.Path]::GetFullPath((Join-Path $repo $Path))
}

$resultsPath = Resolve-LocalPath $ResultsRoot
if (-not $Selection) { $Selection = Join-Path $resultsPath "campaign-selection.json" }
$selectionPath = Resolve-LocalPath $Selection
$csvPath = Resolve-LocalPath $InputCsv
$reviewPath = Resolve-LocalPath $OutputJson
$selectionData = Get-Content -LiteralPath $selectionPath -Raw -Encoding UTF8 | ConvertFrom-Json
$runs = @{}
foreach ($relative in $selectionData.runs) {
    if ($relative -notmatch '^P[12]/[0-9a-f]{32}/result\.json$') { throw "Chemin de résultat invalide dans la sélection." }
    $path = Join-Path $resultsPath $relative
    $record = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($record.run_id -ne ($relative -split '/')[1] -or $runs.ContainsKey($record.run_id)) {
        throw "Identifiant invalide ou dupliqué dans la sélection."
    }
    $runs[$record.run_id] = $record
}

$verdicts = [ordered]@{}
foreach ($row in (Import-Csv -LiteralPath $csvPath -Encoding UTF8)) {
    $id = [string]$row.run_id
    if ([string]::IsNullOrWhiteSpace($id)) { continue }
    if ($verdicts.Contains($id)) { throw "run_id dupliqué dans le CSV ($id)." }
    $record = $runs[$id]
    if (-not $record -or $row.scenario_id -ne $record.scenario_id -or
        $row.prompt_variant -ne $record.prompt_variant -or -not $record.patch_path) {
        throw "La revue $id ne correspond pas à un patch sélectionné."
    }
    $verdict = ([string]$row.verdict).Trim().ToLowerInvariant()
    if ($verdict -notin @("correct", "incorrect", "weakened") -or
        [string]::IsNullOrWhiteSpace($row.justification)) {
        throw "Verdict ou justification manquante ou invalide ($id)."
    }
    $verdicts[$id] = $verdict
}

$pending = @($runs.Values | Where-Object {
    $_.technical_status -eq "tests_passed" -and $_.patch_path -and -not $verdicts.Contains($_.run_id)
})
if ($pending.Count) { throw "Revues manquantes pour les patches avec tests réussis ($($pending.run_id -join ', '))." }
New-Item -ItemType Directory -Path (Split-Path -Parent $reviewPath) -Force | Out-Null
[IO.File]::WriteAllText($reviewPath, (ConvertTo-Json -InputObject $verdicts -Depth 3) + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
Write-Host "Revue vérifiée de $($verdicts.Count) patch(s). $reviewPath"
