# Watchdog: keep Phase 7 remaining work alive until all result/eval files exist.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
$log = "outputs\phase7_watchdog.log"
$runnerScript = "scripts\run_phase7_remaining.ps1"

function Log($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
  Add-Content -Path $log -Value $line
  Write-Host $line
}

function All-Done {
  $need = @(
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
  foreach ($p in $need) {
    if (-not (Test-Path $p)) { return $false }
  }
  return $true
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

Log "=== Watchdog start ==="
while (-not (All-Done)) {
  $analyze = @(Get-AnalyzeHeavy)
  $runner = @(Get-Runner)

  if ($analyze.Count -gt 0) {
    Log ("OK analyze running pids={0}" -f (($analyze | ForEach-Object ProcessId) -join ','))
  }
  elseif ($runner.Count -gt 0) {
    Log ("OK runner alive (between steps) pids={0}" -f (($runner | ForEach-Object ProcessId) -join ','))
  }
  else {
    Log "ISSUE: nothing running and work remains — restarting remaining runner"
    Start-Process -FilePath "powershell.exe" -ArgumentList @(
      "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Resolve-Path $runnerScript)
    ) -WindowStyle Hidden
    Start-Sleep -Seconds 20
  }
  Start-Sleep -Seconds 90
}
Log "=== Watchdog: all Phase7 analyze/eval artifacts present ==="
