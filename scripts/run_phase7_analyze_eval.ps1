# Sequential Phase 7 analyze (auto + fixed2) + eval for remaining recordings.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".\.venv\Scripts\python.exe"
$out = "outputs\phase7"
New-Item -ItemType Directory -Force -Path $out, results | Out-Null

function Run-One([string]$id) {
  Write-Host "=== ANALYZE auto $id ==="
  & $py -m classroom_analytics.cli analyze "data\raw\$id.wav" -o "$out\${id}_auto" `
    --recording-id $id --asr-model nano --language en --device cpu `
    --speaker-count auto --asr-mode full_file
  if ($LASTEXITCODE -ne 0) { throw "analyze auto failed $id" }

  Write-Host "=== ANALYZE fixed2 $id ==="
  & $py -m classroom_analytics.cli analyze "data\raw\$id.wav" -o "$out\${id}_fixed2" `
    --recording-id $id --asr-model nano --language en --device cpu `
    --speaker-count fixed2 --asr-mode full_file
  if ($LASTEXITCODE -ne 0) { throw "analyze fixed2 failed $id" }

  Write-Host "=== EVAL auto $id ==="
  & $py -m classroom_analytics.cli eval "$out\${id}_auto\$id\result.json" `
    --labels-dir labels -o "results\phase7_${id}_auto"
  Write-Host "=== EVAL fixed2 $id ==="
  & $py -m classroom_analytics.cli eval "$out\${id}_fixed2\$id\result.json" `
    --labels-dir labels -o "results\phase7_${id}_fixed2"
}

foreach ($id in @("yt_rec_b", "yt_rec_c")) {
  Run-One $id
}
Write-Host "Phase7 B/C analyze+eval complete."
