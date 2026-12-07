# Fallback when Ollama's built-in pull cannot reach the official blob store.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$modelDir = Join-Path $projectRoot 'models/ollama-import'
$modelPath = Join-Path $modelDir 'qwen3-1.7b.gguf'
$expectedHash = '3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6'
$sourceUrl = "https://registry.ollama.ai/v2/library/qwen3/blobs/sha256:$expectedHash"
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
if (-not (Test-Path -LiteralPath $modelPath)) {
    & curl.exe --fail --location --silent --show-error --output $modelPath $sourceUrl
    if ($LASTEXITCODE -ne 0) { throw 'Model download failed.' }
}
$actualHash = (Get-FileHash -LiteralPath $modelPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $expectedHash) { throw 'Model SHA-256 mismatch. Do not import this file.' }
Set-Content -LiteralPath (Join-Path $modelDir 'Modelfile') -Value 'FROM ./qwen3-1.7b.gguf' -Encoding utf8
$env:OLLAMA_HOST = '127.0.0.1:11434'
& (Join-Path $projectRoot 'models/ollama-runtime/ollama.exe') create 'qwen3:1.7b' -f (Join-Path $modelDir 'Modelfile')
if ($LASTEXITCODE -ne 0) { throw 'Local model import failed.' }
@{ model = 'qwen3:1.7b'; source = $sourceUrl; sha256 = $actualHash; imported_from_official_gguf = $true } |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $modelDir 'download-source.json') -Encoding utf8
