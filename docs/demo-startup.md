# G-Check 로컬 시연 시작 절차

프로젝트 루트에서 실행한다. 합성 자료와 `runtime/demo-run.sqlite3`만 사용하고, 원본 `runtime/g-check.sqlite3`는 시연 서버에 연결하지 않는다. 각 서버는 별도 터미널에서 실행하며 모두 `127.0.0.1`에만 바인딩한다.

## 1. Ollama 시작

`backend/scripts/start_local_ai.ps1`은 프로젝트의 `models/ollama-runtime/ollama.exe serve`를 실행하며 다음 값을 설정한다. 이미 11434에서 실행 중이면 중복 실행하지 않는다.

| 변수 | 값 |
| --- | --- |
| `OLLAMA_MODELS` | `<프로젝트 루트>/models/ollama` |
| `OLLAMA_HOST` | `127.0.0.1:11434` |
| `OLLAMA_NO_CLOUD` | `1` |

```powershell
& ./backend/scripts/start_local_ai.ps1
```

이 터미널을 열어 둔다. 다른 터미널에서 `Invoke-WebRequest -UseBasicParsing http://127.0.0.1:11434/api/tags`가 200이고 `qwen3:1.7b`가 모델 목록에 있는지 확인한다.

## 2. 모델 워밍업

콜드 스타트에는 모델 적재 시간이 들어간다. 백엔드는 시작 후 백그라운드에서 설명·임베딩 모델을 자동 워밍업하며 그동안 `/api/ai/status`는 `warming`이다. 아래 수동 요청은 서버 시작 전 선택 사항이며, 자동 워밍업을 쓴다면 `ready`와 `loaded`를 확인한 뒤 검수한다. 이전 TC-05의 첫 직접 호출은 약 40초였다.

```powershell
$body = @{
  model = 'qwen3:1.7b'; stream = $false; think = $false
  messages = @(@{ role = 'user'; content = '안녕하세요. 한 문장으로 답하세요.' })
  options = @{ temperature = 0; num_predict = 32 }
} | ConvertTo-Json -Depth 8
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:11434/api/chat' -Body $body -ContentType 'application/json; charset=utf-8' -TimeoutSec 120
$env:OLLAMA_HOST = '127.0.0.1:11434'
& ./models/ollama-runtime/ollama.exe ps
```

기본 모델 유지 시간이 지나면 다음 요청이 다시 콜드 스타트가 될 수 있다. `OLLAMA_KEEP_ALIVE` 또는 요청의 `keep_alive`로 유지 시간을 늘리는 방법은 **제안일 뿐**이며 이 시연에서는 설정하거나 검증하지 않았다. 워밍업 직후 검수 설명의 `source`가 `llm`인지 확인한다.

## 3. 백엔드 시작

Ollama와 **백엔드 양쪽**에 같은 `OLLAMA_MODELS` 경로가 필요하다. 설명 기본 모델은 `qwen3:1.7b`, 제한 시간은 20초다. 아래 값에는 키나 비밀값이 없다.

```powershell
$projectRoot = (Resolve-Path .).Path
$env:G_CHECK_DATABASE_PATH = Join-Path $projectRoot 'runtime/demo-run.sqlite3'
$env:G_CHECK_UPLOAD_DIR = Join-Path $projectRoot 'runtime/demo-uploads'
$env:G_CHECK_LOCAL_AI = '1'
$env:G_CHECK_NOTICE_DRAFT = '1'
$env:G_CHECK_ENABLE_LOCAL_APPROVAL = '0'
$env:OLLAMA_MODELS = Join-Path $projectRoot 'models/ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
$env:G_CHECK_EXPLANATION_MODEL = 'qwen3:1.7b'
$env:G_CHECK_EXPLANATION_TIMEOUT_SECONDS = '20'
& ./.venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 18080
```

`G_CHECK_OCR_MODEL_DIR`은 스캔 PDF OCR 모델을 별도로 지정할 때만 필요하다. 이 시연 시작 명령에서는 설정하지 않는다. `/api/health`가 200이고 `/api/ai/status`가 `enabled: true`, `state: ready`인지 확인한다. `ready`는 모델 연결만 뜻한다. 합성 신청을 검수하여 `explanation.source: llm`, `model: qwen3:1.7b`, `citation_verified: true`까지 확인해야 설명 경로가 정상이다. `fallback`이면 모델 적재 상태와 백엔드의 `OLLAMA_MODELS`를 먼저 확인한다.

## 4. 프런트 시작

```powershell
cd frontend
$env:VITE_API_BASE_URL = 'http://127.0.0.1:18080'
$env:VITE_ENABLE_GUIDANCE = 'true'
$env:VITE_USE_MOCK_EXPLAIN = 'false'
npm run dev -- --host 127.0.0.1 --port 5173
```

`http://127.0.0.1:5173`에서 합성 신청의 검수 결과와 설명 출처를 확인한다.

## 데모 DB를 깨끗한 상태로 되돌리기

서버 실행 전 `demo-run.sqlite3`의 검증된 백업을 별도 파일로 보관한다. 실행 중 백업에는 SQLite `backup()` API를 사용하고 `PRAGMA integrity_check`가 `ok`인지 확인한다. 복원할 때는 **백엔드를 먼저 종료**하고 `runtime/demo-run.sqlite3`와 연결된 SQLite 프로세스가 없는지 확인한 뒤, 보관한 데모 백업을 같은 경로에 복원한다. 다시 시작하기 전 무결성 및 필요한 승인 공고·합성 공고의 상태를 읽기 전용으로 확인한다. 복원 대상은 데모 DB뿐이며 `runtime/g-check.sqlite3`를 덮어쓰거나 승인 API·시드를 실행하지 않는다. 백업 시점 이후의 합성 신청·검수·L2 초안 기록은 복원 시 사라진다.

```powershell
# 백엔드 종료 후 실행. 반드시 시연 전의 깨끗한 데모 백업을 지정한다.
$backup = '<검증된 데모 백업의 절대 경로>'
$demo = Join-Path (Resolve-Path .).Path 'runtime/demo-run.sqlite3'
if (-not (Test-Path -LiteralPath $backup)) { throw '데모 백업을 찾지 못했습니다.' }
$restore = @'
import sqlite3, sys
from pathlib import Path
source = sqlite3.connect(Path(sys.argv[1]).as_uri() + '?mode=ro', uri=True)
target = sqlite3.connect(sys.argv[2])
source.backup(target)
target.close()
source.close()
check = sqlite3.connect(Path(sys.argv[2]).as_uri() + '?mode=ro', uri=True)
print('integrity:', check.execute('PRAGMA integrity_check').fetchone()[0])
check.close()
'@
$restore | & ./.venv/Scripts/python.exe - $backup $demo
```
