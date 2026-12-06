$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment python not found at $VenvPython"
    exit 1
}

Write-Host "[1/4] Checking Python version..."
& $VenvPython --version
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[2/4] Running backend pytest suite..."
& $VenvPython -m pytest -q
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[3/4] Running CLI sample evaluation..."
$ReportPath = Join-Path $RepoRoot "report.json"
& $VenvPython -m voiceguard.cli --input data/sample_calls.jsonl --output $ReportPath
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[4/4] Verifying report.json structure and sample counts..."
if (-not (Test-Path $ReportPath)) {
    Write-Error "Expected report not found at $ReportPath"
    exit 1
}

$Report = Get-Content -Raw -Path $ReportPath | ConvertFrom-Json
$Summary = $Report.summary

if (
    $Summary.records_total -ne 4 -or
    $Summary.pass -ne 1 -or
    $Summary.review -ne 2 -or
    $Summary.fail -ne 1 -or
    $Summary.violation_count -ne 6
) {
    Write-Error ("Unexpected sample summary: " + ($Summary | ConvertTo-Json -Compress))
    exit 1
}

Write-Host "SMOKE TEST PASSED: records_total=$($Summary.records_total), pass=$($Summary.pass), review=$($Summary.review), fail=$($Summary.fail), violations=$($Summary.violation_count)"
exit 0
