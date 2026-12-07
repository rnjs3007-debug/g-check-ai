param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000,
    [switch]$PrepareOnly
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $projectRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Python 가상환경을 찾지 못했습니다: $python. backend/README.md의 설치 절차를 먼저 실행해주세요."
}

$previous = @{}
foreach ($name in @('G_CHECK_DATABASE_PATH', 'G_CHECK_UPLOAD_DIR', 'G_CHECK_LOCAL_AI', 'G_CHECK_ENABLE_LOCAL_APPROVAL')) {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}

try {
    $env:G_CHECK_DATABASE_PATH = Join-Path $projectRoot 'runtime/demo.sqlite3'
    $env:G_CHECK_UPLOAD_DIR = Join-Path $projectRoot 'runtime/demo-uploads'
    $env:G_CHECK_LOCAL_AI = '0'
    $env:G_CHECK_ENABLE_LOCAL_APPROVAL = '0'

    Push-Location $projectRoot
    try {
        & $python -m backend.scripts.seed_demo
        if ($LASTEXITCODE -ne 0) {
            throw '합성 시연 공고 등록에 실패했습니다.'
        }

        Write-Host "시연 DB: $env:G_CHECK_DATABASE_PATH"
        Write-Host "시연 업로드: $env:G_CHECK_UPLOAD_DIR"
        if (-not $PrepareOnly) {
            & $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port $Port
            if ($LASTEXITCODE -notin @(0, -1, 130)) {
                throw "시연 서버가 종료 코드 $LASTEXITCODE(으)로 종료됐습니다."
            }
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
}
