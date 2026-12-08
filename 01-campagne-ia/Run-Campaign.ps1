[CmdletBinding()]
param(
    [ValidateSet("P1", "P2")][string[]]$Variant = @("P1", "P2"),
    [ValidatePattern("^S(0[1-9]|1[0-2])$")][string[]]$Scenario = (1..12 | ForEach-Object { "S{0:D2}" -f $_ }),
    [string]$ResultsRoot = "results/groq-v1",
    [string]$Python = $(if ($IsWindows -or $PSVersionTable.PSVersion.Major -lt 6) { ".venv/Scripts/python.exe" } else { ".venv/bin/python" }),
    [ValidateRange(1, 120)][int]$DelaySeconds = 15,
    [ValidateSet("auto", "json_schema", "json_object", "none")][string]$ResponseFormat = "auto",
    [switch]$Plan
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not [IO.Path]::IsPathRooted($ResultsRoot)) { $ResultsRoot = Join-Path $repo $ResultsRoot }
$root = [IO.Path]::GetFullPath($ResultsRoot)
$model = "openai/gpt-oss-20b"
$baseUrl = "https://api.groq.com/openai/v1"
$scenarioRoot = Join-Path $repo "scenarios"
$selectionFile = Join-Path $root "campaign-selection.json"
$configFile = Join-Path $root "campaign-config.json"
$terminalStatuses = @("tests_passed", "no_patch", "no_failure", "tests_failed", "patch_rejected")

function Read-RunRecords([string]$Name) {
    $directory = Join-Path $root $Name
    if (-not (Test-Path -LiteralPath $directory)) { return }
    Get-ChildItem -LiteralPath $directory -Directory | ForEach-Object {
        $file = Join-Path $_.FullName "result.json"
        if (Test-Path -LiteralPath $file -PathType Leaf) {
            $record = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($record.run_id -ne $_.Name -or $record.run_id -notmatch '^[0-9a-f]{32}$' -or
                $record.model_id -ne $model -or $record.prompt_variant -ne $Name -or
                $record.scenario_id -notmatch '^S(0[1-9]|1[0-2])$') {
                throw "Résultat incompatible avec cette campagne. Dossier $($_.Name)."
            }
            [pscustomobject]@{
                Record = $record
                File = $file
                Created = $_.CreationTimeUtc
                Relative = "$Name/$($_.Name)/result.json"
            }
        }
    }
}

function Get-SelectedRuns {
    foreach ($name in @("P1", "P2")) {
        $rows = @(Read-RunRecords $name)
        foreach ($group in ($rows | Group-Object { $_.Record.scenario_id } | Sort-Object Name)) {
            $completed = @($group.Group | Where-Object { $_.Record.technical_status -in $terminalStatuses })
            if ($completed.Count) {
                $completed | Sort-Object Created, Relative | Select-Object -First 1
            } else {
                $group.Group | Sort-Object Created, Relative -Descending | Select-Object -First 1
            }
        }
    }
}

function Write-AtomicJson($Path, $Data) {
    $tmp = "$Path.$([Guid]::NewGuid().ToString('N')).tmp"
    try {
        [IO.File]::WriteAllText($tmp, ($Data | ConvertTo-Json -Depth 8) + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
        if ([IO.File]::Exists($Path)) {
            [IO.File]::Replace($tmp, $Path, [NullString]::Value)
        } else {
            [IO.File]::Move($tmp, $Path)
        }
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
    }
}

function Save-Selection {
    $selected = @(Get-SelectedRuns)
    if ($selected.Count) {
        Write-AtomicJson $selectionFile ([ordered]@{ schema_version = "1.0"; runs = @($selected.Relative) })
    }
}

function Get-Plan {
    $existing = @{}
    foreach ($item in (Get-SelectedRuns)) {
        $record = $item.Record
        $existing["$($record.prompt_variant)/$($record.scenario_id)"] = $record
    }
    foreach ($name in ($Variant | Select-Object -Unique)) {
        foreach ($id in ($Scenario | Select-Object -Unique)) {
            $prior = $existing["$name/$id"]
            [pscustomobject]@{
                Variant = $name
                Scenario = $id
                Run = ($null -eq $prior -or $prior.technical_status -notin $terminalStatuses)
                PreviousStatus = if ($prior) { $prior.technical_status } else { "absent" }
            }
        }
    }
}

if ($Plan) {
    "Groq / $model / $ResponseFormat / $root"
    Get-Plan | Format-Table Scenario, Variant, Run, PreviousStatus -AutoSize
    return
}
if ([string]::IsNullOrWhiteSpace($env:TESTREPAIR_API_KEY) -and
    [string]::IsNullOrWhiteSpace($env:GROQ_API_KEY)) {
    throw "Identifiant Groq absent de l'environnement de cette session."
}
if (-not [IO.Path]::IsPathRooted($Python)) { $Python = Join-Path $repo $Python }
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw "Python introuvable. Installer le projet ou passer -Python." }

$config = [ordered]@{
    schema_version = "1.0"
    model = $model
    base_url = $baseUrl
    response_format = $ResponseFormat
    pipeline_attempts = 1
    prompt_p1_sha256 = (Get-FileHash -LiteralPath (Join-Path $repo "src/testrepair/ai/prompts/p1.txt")).Hash
    prompt_p2_sha256 = (Get-FileHash -LiteralPath (Join-Path $repo "src/testrepair/ai/prompts/p2.txt")).Hash
}
New-Item -ItemType Directory -Force -Path $root | Out-Null
$lock = [IO.File]::Open((Join-Path $root ".campaign.lock"), "OpenOrCreate", "ReadWrite", "None")
$previousBase = $env:TESTREPAIR_BASE_URL
$previousFormat = $env:TESTREPAIR_RESPONSE_FORMAT
try {
    if (Test-Path -LiteralPath $configFile) {
        $saved = Get-Content -LiteralPath $configFile -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($key in $config.Keys) {
            if ($saved.$key -ne $config[$key]) { throw "Configuration différente ($key). Utiliser un autre dossier de résultats." }
        }
    } else {
        if (@(Get-SelectedRuns).Count) { throw "Résultats préexistants sans configuration. Utiliser un nouveau dossier." }
        Write-AtomicJson $configFile $config
    }
    $env:TESTREPAIR_BASE_URL = $baseUrl
    $env:TESTREPAIR_RESPONSE_FORMAT = $ResponseFormat
    $wait = $false
    foreach ($job in (Get-Plan)) {
        $name = $job.Variant
        $id = $job.Scenario
        if (-not $job.Run) {
            Write-Host "Conservé $name/$id ($($job.PreviousStatus))"
            continue
        }
        if ($wait) { Start-Sleep -Seconds $DelaySeconds }
        $wait = $true
        $destination = Join-Path $root $name
        $before = @((Read-RunRecords $name).Relative)
        & $Python -m testrepair.cli run $id --scenarios $scenarioRoot --backend ai --variant $name --model $model --results $destination --max-attempts 1
        $rows = @(Read-RunRecords $name | Where-Object { $_.Relative -notin $before })
        if ($rows.Count -ne 1 -or $rows[0].Record.scenario_id -ne $id) {
            throw "Résultat final introuvable pour $name/$id."
        }
        $record = $rows[0].Record
        Save-Selection
        if ($record.technical_status -eq "provider_error") {
            $tracePath = Join-Path (Split-Path -Parent $rows[0].File) "attempt-1/analysis.json"
            $code = $null
            if (Test-Path -LiteralPath $tracePath) {
                $trace = Get-Content -LiteralPath $tracePath -Raw -Encoding UTF8 | ConvertFrom-Json
                $code = $trace.analysis.provider_metadata.status_code
            }
            if ($code -ne 400) {
                throw "Campagne interrompue après $name/$id avec provider_error (HTTP $code). Les résultats sont conservés."
            }
        }
    }
    Save-Selection
} finally {
    $env:TESTREPAIR_BASE_URL = $previousBase
    $env:TESTREPAIR_RESPONSE_FORMAT = $previousFormat
    $lock.Dispose()
}
