param([string]$TextFile, [string]$Out, [string]$Culture = "es-MX", [int]$Rate = 0)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$prefix = $Culture.Split("-")[0]
$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name.StartsWith($prefix) } | Select-Object -First 1
if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }
$s.Rate = $Rate
$s.SetOutputToWaveFile($Out)
$s.Speak([IO.File]::ReadAllText($TextFile, [Text.Encoding]::UTF8))
$s.Dispose()
