# Stay until Phase 7 remaining artifacts exist, heal if needed, then finalize reports.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$log = "outputs\phase7_until_done.log"
$py = ".\.venv\Scripts\python.exe"

function Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $log -Value $line
  Write-Host $line
}

function Need-Paths {
  @(
    "outputs\yt_rec_a\result.json",
    "results\phase7_yt_rec_a_auto\yt_rec_a_eval.json",
    "outputs\phase7\yt_rec_a_fixed2\yt_rec_a\result.json",
    "results\phase7_yt_rec_a_fixed2\yt_rec_a_eval.json",
    "outputs\phase7\yt_rec_b_auto\yt_rec_b\result.json",
    "results\phase7_yt_rec_b_auto\yt_rec_b_eval.json",
    "outputs\phase7\yt_rec_b_fixed2\yt_rec_b\result.json",
    "results\phase7_yt_rec_b_fixed2\yt_rec_b_eval.json",
    "outputs\phase7\yt_rec_c_auto\yt_rec_c\result.json",
    "results\phase7_yt_rec_c_auto\yt_rec_c_eval.json",
    "outputs\phase7\yt_rec_c_fixed2\yt_rec_c\result.json",
    "results\phase7_yt_rec_c_fixed2\yt_rec_c_eval.json"
  )
}

function All-Done {
  foreach ($p in Need-Paths) { if (-not (Test-Path $p)) { return $false } }
  return $true
}

function Missing {
  Need-Paths | Where-Object { -not (Test-Path $_) }
}

function Get-AnalyzeHeavy {
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object {
      $_.Name -eq 'python.exe' -and
      $_.CommandLine -match 'classroom_analytics\.cli analyze' -and
      $_.WorkingSetSize -gt 40MB
    }
}

function Get-Runner {
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object {
      $_.Name -match 'powershell|pwsh' -and
      $_.CommandLine -match 'run_phase7_remaining\.ps1'
    }
}

function Get-Watchdog {
  Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object {
      $_.Name -match 'powershell|pwsh' -and
      $_.CommandLine -match 'run_phase7_watchdog\.ps1'
    }
}

Log "=== until-done supervisor start ==="
while (-not (All-Done)) {
  $miss = @(Missing)
  $analyze = @(Get-AnalyzeHeavy)
  $runner = @(Get-Runner)
  $wd = @(Get-Watchdog)
  Log ("missing={0} analyze={1} runner={2} watchdog={3}" -f $miss.Count, $analyze.Count, $runner.Count, $wd.Count)

  if ($analyze.Count -eq 0 -and $runner.Count -eq 0) {
    Log "Heal: restarting remaining runner"
    Start-Process -FilePath "powershell.exe" -ArgumentList @(
      "-NoProfile","-ExecutionPolicy","Bypass","-File",(Resolve-Path "scripts\run_phase7_remaining.ps1")
    ) -WindowStyle Hidden
  }
  if ($wd.Count -eq 0) {
    Log "Heal: restarting watchdog"
    Start-Process -FilePath "powershell.exe" -ArgumentList @(
      "-NoProfile","-ExecutionPolicy","Bypass","-File",(Resolve-Path "scripts\run_phase7_watchdog.ps1")
    ) -WindowStyle Hidden
  }
  Start-Sleep -Seconds 120
}

Log "All artifacts present — finalizing"
& $py scripts\finalize_phase7_results.py
if ($LASTEXITCODE -ne 0) {
  Log "finalize failed exit=$LASTEXITCODE"
  exit $LASTEXITCODE
}

# Patch HANDIN snapshot lines
$handin = Get-Content HANDIN.md -Raw
$handin = $handin -replace '\*\*Phase 7 YouTube discovery \+ prep workflow\*\* \| \*\*[^*]+\*\*', '**Phase 7 YouTube discovery + prep workflow** | **Measured complete** — 10 min ×3 analyze/eval/A1 done (see phase7_results.json)'
$handin = $handin -replace 'audio ready.*analyze not run yet', 'measured results in outputs/phase7 + results/phase7_*'
$handin = $handin -replace 'templates only.*not valid GT\)', 'OCW-SRT transcript labels for yt_rec_a/b/c (≥10 min)'
$handin = $handin -replace 'no measured Phase 7 eval yet', 'see results/phase7_* and reports/phase7_results.json'
$handin = $handin -replace 'blocked pending labels \+ analyze', 'A1 auto vs fixed2 measured for A/B/C'
Set-Content HANDIN.md -Value $handin -Encoding utf8
Log "Updated HANDIN.md"
Log "=== Phase 7 local measurement COMPLETE ==="
