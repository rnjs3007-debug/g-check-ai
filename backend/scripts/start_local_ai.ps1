$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$ollamaBinary = Join-Path $projectRoot 'models/ollama-runtime/ollama.exe'
if (-not (Test-Path -LiteralPath $ollamaBinary)) { throw 'Run setup_local_ai.ps1 first.' }
$env:OLLAMA_MODELS = Join-Path $projectRoot 'models/ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
& $ollamaBinary serve
