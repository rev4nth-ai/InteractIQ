# Phase 7 remaining analyze/eval with retries. Idempotent (skips completed work).
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$log = "outputs\phase7_runner.log"
New-Item -ItemType Directory -Force -Path outputs\phase7, results | Out-Null
$MaxRetries = 3

function Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $log -Value $line
  Write-Host $line
}

function Get-AnalyzeProcs {
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object {
      $_.Name -eq 'python.exe' -and
      $_.CommandLine -match 'classroom_analytics\.cli analyze' -and
      $_.WorkingSetSize -gt 40MB
    }
}

function Wait-NoAnalyze {
  while ($true) {
    $busy = @(Get-AnalyzeProcs)
    if ($busy.Count -eq 0) { return }
    Log ("Waiting for existing analyze (pids={0})" -f (($busy | ForEach-Object ProcessId) -join ','))
    Start-Sleep -Seconds 45
  }
}

function Ensure-Analyze([string]$id, [string]$mode, [string]$outRoot) {
  $result = Join-Path $outRoot "$id\result.json"
  if (Test-Path $result) {
    Log "SKIP analyze $id $mode (exists)"
    return $result
  }
  for ($attempt = 1; $attempt -le $MaxRetries; $attempt++) {
    Wait-NoAnalyze
    # clean partial output dir for this recording if previous crash
    $partial = Join-Path $outRoot $id
    if ((Test-Path $partial) -and -not (Test-Path $result)) {
      Log "Cleaning partial $partial before retry $attempt"
      Remove-Item -Recurse -Force $partial -ErrorAction SilentlyContinue
    }
    Log "START analyze $id $mode attempt=$attempt/$MaxRetries -> $outRoot"
    & $py -m classroom_analytics.cli analyze "data\raw\$id.wav" -o $outRoot `
      --recording-id $id --asr-model nano --language en --device cpu `
      --speaker-count $mode --asr-mode full_file
    $code = $LASTEXITCODE
    if (($code -eq 0) -and (Test-Path $result)) {
      Log "DONE analyze $id $mode"
      return $result
    }
    Log "FAIL analyze $id $mode exit=$code attempt=$attempt — will retry"
    Start-Sleep -Seconds 15
  }
  throw "analyze failed permanently $id $mode after $MaxRetries attempts"
}

function Ensure-Eval([string]$id, [string]$tag, [string]$resultPath) {
  $evalJson = "results\phase7_${id}_${tag}\${id}_eval.json"
  if (Test-Path $evalJson) {
    Log "SKIP eval $id $tag"
    return
  }
  if (-not (Test-Path $resultPath)) {
    throw "cannot eval $id $tag — missing $resultPath"
  }
  for ($attempt = 1; $attempt -le $MaxRetries; $attempt++) {
    Log "START eval $id $tag attempt=$attempt"
    & $py -m classroom_analytics.cli eval $resultPath --labels-dir labels -o "results\phase7_${id}_${tag}"
    if (($LASTEXITCODE -eq 0) -and (Test-Path $evalJson)) {
      Log "DONE eval $id $tag"
      return
    }
    Log "FAIL eval $id $tag attempt=$attempt — retry"
    Start-Sleep -Seconds 5
  }
  throw "eval failed permanently $id $tag"
}

Log "=== Phase7 remaining runner start (retries=$MaxRetries) ==="

Ensure-Eval "yt_rec_a" "auto" "outputs\yt_rec_a\result.json"
Wait-NoAnalyze
Ensure-Analyze "yt_rec_a" "fixed2" "outputs\phase7\yt_rec_a_fixed2"
Ensure-Eval "yt_rec_a" "fixed2" "outputs\phase7\yt_rec_a_fixed2\yt_rec_a\result.json"

foreach ($id in @("yt_rec_b", "yt_rec_c")) {
  Ensure-Analyze $id "auto" "outputs\phase7\${id}_auto"
  Ensure-Eval $id "auto" "outputs\phase7\${id}_auto\$id\result.json"
  Ensure-Analyze $id "fixed2" "outputs\phase7\${id}_fixed2"
  Ensure-Eval $id "fixed2" "outputs\phase7\${id}_fixed2\$id\result.json"
}

Log "=== Phase7 remaining runner finished ==="
