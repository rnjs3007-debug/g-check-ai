param([string]$Version = 'v0.35.0')
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$runtimeDir = Join-Path $projectRoot 'models/ollama-runtime'
$archivePath = Join-Path $projectRoot "runtime/ollama-$Version.zip"
New-Item -ItemType Directory -Force -Path $runtimeDir, (Split-Path $archivePath) | Out-Null
$release = Invoke-RestMethod "https://api.github.com/repos/ollama/ollama/releases/tags/$Version"
$asset = $release.assets | Where-Object { $_.name -eq 'ollama-windows-amd64.zip' }
if (-not $asset -or -not $asset.digest.StartsWith('sha256:')) { throw 'Official SHA-256 digest unavailable.' }
$expectedHash = $asset.digest.Substring(7)
if (-not (Test-Path -LiteralPath $archivePath)) {
    & curl.exe --fail --location --silent --show-error --output $archivePath $asset.browser_download_url
    if ($LASTEXITCODE -ne 0) { throw 'Download failed.' }
}
$actualHash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualHash -ne $expectedHash) { throw 'Downloaded archive SHA-256 mismatch. Inspect the archive before retrying.' }
Expand-Archive -LiteralPath $archivePath -DestinationPath $runtimeDir -Force
@{ version = $Version; url = $asset.browser_download_url; sha256 = $actualHash } |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtimeDir 'download-source.json') -Encoding utf8
Write-Output "Verified portable Ollama: $runtimeDir"
Write-Output 'Next: run backend/scripts/start_local_ai.ps1, then pull qwen3:1.7b on the loopback server.'
