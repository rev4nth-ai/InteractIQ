$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$md = Get-Content "deliverables\video_assets\narration_script.md" -Raw
$plain = $md -replace '(?m)^#+.*$', '' -replace '(?m)^On-screen:.*$', '' -replace '\*\*', ''
$plainPath = "deliverables\video_assets\narration_plain.txt"
Set-Content -Path $plainPath -Value $plain -Encoding UTF8
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = -1
$wav = Join-Path (Get-Location) "deliverables\video_assets\narration.wav"
$synth.SetOutputToWaveFile($wav)
$synth.Speak([IO.File]::ReadAllText((Join-Path (Get-Location) $plainPath)))
$synth.Dispose()
Write-Host "Wrote $wav bytes=$((Get-Item $wav).Length)"
