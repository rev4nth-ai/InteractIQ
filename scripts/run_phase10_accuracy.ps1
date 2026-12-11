# Phase 10 accuracy campaign — immutable P7/P8/P9; writes outputs/phase10 and results/phase10_*
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..
$py = ".\.venv\Scripts\python.exe"
$recs = @("yt_rec_a", "yt_rec_b", "yt_rec_c")

foreach ($rid in $recs) {
  $wav = "data\raw\$rid.wav"
  $out = "outputs\phase10\$rid"
  New-Item -ItemType Directory -Force -Path $out | Out-Null
  Write-Host "=== ANALYZE $rid ==="
  & $py -m classroom_analytics.cli analyze $wav -o $out --recording-id $rid --cpu-threads 4 --preload-models --speaker-count auto --teacher-rule T1+T2
  if ($LASTEXITCODE -ne 0) { throw "analyze failed $rid" }
  Write-Host "=== EVAL $rid ==="
  # CLI writes result.json under OUT when OUT basename == recording_id
  $result = if (Test-Path "$out\result.json") { "$out\result.json" } else { "$out\$rid\result.json" }
  & $py -m classroom_analytics.cli eval $result --labels-dir labels -o "results\phase10_$rid"
  if ($LASTEXITCODE -ne 0) { throw "eval failed $rid" }
}
Write-Host "Phase 10 accuracy campaign complete."
