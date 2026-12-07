# G-Check AI — 지원사업 제출 서류 사전 점검 에이전트

경남 공공지원사업에 신청하려는 개인·소상공인이 **제출 전에** 서류의 누락·불일치·날짜 조건을 점검하고, 공고 원문 근거와 함께 무엇을 보완해야 하는지 확인하도록 돕는 로컬 AI 에이전트입니다.

> 2026 제4회 경남 AI·SW 경진대회 출품작 · 2인 팀 · 개발 기간 2026.09.29 ~ 10.05

## 팀 구성

| 이름 | 역할 |
| --- | --- |
| 권아름 | 기획, 공고 분석·규칙 설계, 백엔드(API·서류 추출·규칙 엔진), 로컬 AI 기능(설명·보완 계획·질의응답·공고 후보 추출), 시험·기술 문서 |
| 지현 | 프론트엔드(신청자·담당자 화면, API 연동), 화면 시험 |

## 핵심 설계: 판정은 코드가, 설명은 AI가

공공지원사업 서류 점검에서 가장 위험한 것은 AI가 자격 조건을 지어내거나 판정을 바꾸는 것입니다. 그래서 역할을 나눴습니다.

- **규칙 엔진(코드)** 이 검수 상태를 판정합니다. 승인된 규칙만 사용하고, 날짜·문자열·필수 서류 비교는 모두 코드로 처리합니다. 결과는 `missing` · `mismatch` · `needs_review` · `ok`.
- **로컬 LLM** 은 설명·보완 계획·질의응답·담당자용 공고 점검 항목 후보 제안·문장형 서류 필드 보조 추출만 맡습니다.
- AI 출력은 **코드가 다시 검증**합니다. 인용문이 공고 원문(PDF 쪽·문장)에 실제로 있는지, 숫자가 바뀌지 않았는지, 금지 표현이 없는지 확인하고, 실패하면 규칙 문장으로 대체(Fallback)합니다.
- 자격·선정 여부는 판단하지 않으며, 개발·시연에는 합성 데이터만 사용합니다. 외부 유료 API 없이 `127.0.0.1`의 Ollama로만 추론합니다.

## 주요 기능

| 기능 | 구현 위치 | 내용 |
| --- | --- | --- |
| 서류 추출 | `backend/app/extract.py`, `local_ai.py` | 텍스트 PDF 추출, 사진·스캔 PDF 로컬 OCR(RapidOCR), 문장형 서류는 LLM 후보값 → 원문 쪽·인용 일치 시에만 채택 |
| 규칙 검수·재검수 | `rules.py`, `main.py` | 공고별 승인 규칙으로 항목별 판정, 공고 파일·쪽·조건 문장과 서류 비교값을 근거로 반환. 서류 교체 후 재검수 시 이전 결과와 해결/미해결 비교 |
| AI 설명 | `explanation.py` | 판정 결과를 쉬운 문장으로 설명, 인용·숫자 검증 실패 시 규칙 문장으로 대체 |
| 보완 계획 | `repair_plan.py` | 누락·불일치 항목별 다음 행동 제안, 민감 정보 비교값 노출 차단 |
| 질의응답 | `ask.py`, `retrieval.py` | 신청 관련 질문을 도구로 라우팅, bge-m3 임베딩으로 승인 규칙 검색 후 원문 근거로 답변 |
| 공고 점검 항목 초안 | `notice_draft.py` | 담당자가 올린 공고 PDF에서 필요 서류 후보 제안, 인용 검증 통과 후보만 미승인 초안으로 저장 |
| 규칙 승인 | `main.py`, `docs/RULE_APPROVAL.md` | 공고 원문·기준표 해시를 대조하고 두 검토자 확인을 거친 규칙만 추천·검수에 사용 |
| 화면 | `frontend/src/` | 신청자(개인·사업자) 단계별 점검 흐름, 담당자 공고 관리 화면 |

## 화면

합성 개인 공고로 실행한 화면입니다. 위 4장은 로컬 AI를 끈 규칙 기반 모드, 아래 2장은 로컬 LLM(qwen3:1.7b)을 켠 화면입니다.

| 공고 선택 | 서류 업로드 · 읽은 값 확인 |
| --- | --- |
| ![공고 선택](images/01_notice_select.png) | ![서류 업로드](images/02_upload_read.png) |

| 검수: 보완 필요 3건 (공고 근거 · 서류 근거 · 비교값) | 서류 교체 후 재검수: 3건 해결 |
| --- | --- |
| ![검수 결과](images/03_check_mismatch.png) | ![재검수 결과](images/04_recheck_resolved.png) |

| AI 보완 계획 (형식·근거 검증 통과 후 표시) | 담당자: AI가 공고 PDF에서 찾은 점검 항목 후보 (원문 인용 확인) |
| --- | --- |
| ![AI 보완 계획](images/05_ai_repair_plan.png) | ![AI 공고 후보](images/06_ai_notice_candidates.png) |

## 구조

```mermaid
flowchart LR
    U[신청자 / 담당자] --> FE[React 화면]
    FE --> API[FastAPI]
    API --> EX[서류 추출<br/>pypdf · RapidOCR]
    API --> RE[규칙 엔진<br/>판정]
    RE --> DB[(SQLite)]
    API --> AI[AI 기능<br/>설명 · 보완 계획 · 질의응답 · 공고 후보]
    AI --> OL[로컬 Ollama<br/>qwen3:1.7b · bge-m3]
    AI --> VF[코드 검증<br/>인용 · 숫자 · 금지 표현]
    VF -- 실패 --> FB[규칙 문장 Fallback]
```

## 기술 스택

- **Backend**: Python 3.12, FastAPI, Uvicorn, SQLite
- **문서 처리**: pypdf, pypdfium2, RapidOCR, ONNX Runtime
- **로컬 AI**: Ollama, qwen3:1.7b(설명·추출), bge-m3(규칙 검색 임베딩)
- **Frontend**: React 19, Vite 8
- **시험**: unittest, reportlab(합성 PDF 생성)

## 검증 결과

- **백엔드 자동 시험 161개 통과**(OCR 모델이 없는 환경에서 4개 건너뜀), 프론트엔드 빌드 통과.
- **설명 모델 선택**: 합성 누락·불일치·금액 초과 사례를 모델별 5회 반복 측정한 결과, qwen3:4b는 금액 사례에서 숫자를 바꿔 10/15만 검증 통과, qwen3:1.7b는 15/15 통과(평균 2.8초)로 기본 모델을 1.7b로 정했습니다. → `docs/status/model-comparison.md`
- **규칙 검색**: 창원시 공고 규칙 47개에 대한 질문 5개에서 bge-m3 상위 1위 적중 5/5(소규모 시험).
- **처리 시간(합성 시연, 10회 중앙값)**: 업로드 후 판독 52ms, 첫 검수 1.25초, 재검수 1.17초, 보완 계획 3.46초. → `evidence/tc-final-20261005.json`
- 개발 중 발견한 문제와 해결 과정은 `docs/status/bug-log.md`에 기록했습니다.

## 실행 방법 (Windows PowerShell)

프로젝트 루트에서 시작한다. 명령은 `backend/scripts/start_local_ai.ps1`, `backend/scripts/start_demo.ps1`, `frontend/package.json`, `docs/demo-startup.md`와 맞췄다. 실행 파일·모델·가상환경·프런트 패키지는 저장소에 포함되지 않으므로 최초 1회 준비가 필요하다. 아래 세 서버는 각각 별도 PowerShell 창에서 실행한다. 실행 정책이 스크립트를 막으면 각 창을 `powershell.exe -NoProfile -ExecutionPolicy Bypass`로 열고 아래 명령을 실행한다.

### 1. 의존성과 Ollama 준비 (127.0.0.1:11434)

```powershell
python -m venv .venv
& ./.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
cd frontend
npm ci
cd ..
& ./backend/scripts/setup_local_ai.ps1
& ./backend/scripts/start_local_ai.ps1
```

마지막 명령은 Ollama 서버를 실행하며 해당 창을 열어 둔다. 다른 창에서 다음 명령으로 기본 설명 모델을 로컬 저장소에 등록한다. 스크립트는 내려받은 가중치의 SHA-256을 대조한다. `bge-m3`는 별도로 Ollama에 준비해야 하며, 설치 경로·가중치 라이선스는 공식 배포처 확인 필요다.

```powershell
& ./backend/scripts/import_local_model.ps1
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = Join-Path (Resolve-Path .).Path 'models/ollama'
& ./models/ollama-runtime/ollama.exe pull bge-m3
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:11434/api/tags
```

모델 파일은 프로젝트의 `models/ollama`에 둔다. `qwen3:1.7b`와 `bge-m3`가 `/api/tags`에 보이는지 확인한다. 다운로드에는 인터넷 연결이 필요하며 이후 모델 호출은 로컬 Ollama를 사용한다.

### 2. 합성 데모 백엔드 (127.0.0.1:18081)

기본 DB 대신 분리된 `runtime/demo.sqlite3`에 합성 공고 2건을 시드한다. 아래 명령은 합성 DB를 만들거나 갱신하므로 기존 시연 DB를 보존하려면 먼저 별도 백업을 사용한다. 승인 API는 비활성화한다.

```powershell
$root = (Resolve-Path .).Path
$env:G_CHECK_DATABASE_PATH = Join-Path $root 'runtime/demo.sqlite3'
$env:G_CHECK_UPLOAD_DIR = Join-Path $root 'runtime/demo-uploads'
$env:G_CHECK_LOCAL_AI = '1'
$env:G_CHECK_NOTICE_DRAFT = '1'
$env:G_CHECK_REPAIR_PLAN = '1'
$env:G_CHECK_ASK = '1'
$env:G_CHECK_ENABLE_LOCAL_APPROVAL = '0'
$env:G_CHECK_EXPLANATION_MODEL = 'qwen3:1.7b'
$env:OLLAMA_MODELS = Join-Path $root 'models/ollama'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
& ./.venv/Scripts/python.exe -m backend.scripts.seed_demo
& ./.venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 18081
```

`http://127.0.0.1:18081/api/health`의 200 응답과 `http://127.0.0.1:18081/api/ai/status`의 `ready`를 확인한다. 처음 시작할 때는 모델 워밍업 동안 `warming`일 수 있다. `ready`는 설명 품질의 보증이 아니다.

### 3. 프런트 (127.0.0.1:5173)

```powershell
cd frontend
$env:VITE_API_BASE_URL = 'http://127.0.0.1:18081'
$env:VITE_ENABLE_GUIDANCE = 'true'
$env:VITE_ENABLE_NOTICE_DRAFT = 'true'
$env:VITE_ENABLE_REPAIR_PLAN = 'true'
$env:VITE_USE_MOCK_EXPLAIN = 'false'
$env:VITE_USE_MOCK_REPAIR_PLAN = 'false'
$env:VITE_USE_MOCK_ASK = 'false'
$env:VITE_STEP_VIEW = 'true'
npm run dev
```

브라우저에서 `http://127.0.0.1:5173`을 연다. 합성 공고는 공고 범위 **시연용**에서 조회한다. 실제 공고의 승인 기록은 새 합성 DB에 자동으로 들어오지 않는다.

## 시연 자료와 시험

- 합성 공고: `data/synthetic/notices/synthetic_personal_notice.pdf`, `data/synthetic/notices/synthetic_business_notice.pdf`.
- 합성 서류: `data/synthetic/uploads/personal_exam_bad.pdf`, `personal_exam_good.pdf`, `residence_good.pdf`, `residence_previous_month.pdf`, `business_good.pdf`, `business_mismatch.pdf`. 종류·기대 결과는 `data/synthetic/uploads/README.md` 참고.
- API 계약은 `docs/API_CONTRACT.md`, 시연 서버 운용 시 주의사항은 `docs/demo-startup.md` 참고.

백엔드 시험은 `backend/requirements-dev.txt`로 설치한 뒤 프로젝트 루트에서 실행한다. 다음 명령은 승인 API를 실제로 호출하는 시험 3건을 제외한다. 승인 기능을 비활성화한 시연 환경을 유지하고 기존 승인 기록을 건드리지 않기 위한 작업 범위 제한이다. 이 3건의 통과를 주장하지 않는다.

로컬 OCR 모델이 준비되지 않은 새 환경에서는 `test_local_korean_ocr_image`와 `test_scanned_pdf_uses_local_ocr_and_keeps_page_evidence` 시험이 건너뜀으로 표시된다.

```powershell
@'
import unittest
suite = unittest.TestLoader().discover('backend/tests')
excluded = {
    'test_synthetic_open_approval_enters_current_recommendations',
    'test_synthetic_approval_rejects_invalid_review_records',
    'test_synthetic_approval_preserves_review_warning_and_blocks_others',
}
def safe(test):
    if isinstance(test, unittest.TestSuite):
        return unittest.TestSuite(safe(t) for t in test)
    return unittest.TestSuite() if test._testMethodName in excluded else unittest.TestSuite([test])
result = unittest.TextTestRunner(verbosity=1).run(safe(suite))
raise SystemExit(not result.wasSuccessful())
'@ | & ./.venv/Scripts/python.exe -
cd frontend
npm run build
```

## 폴더 구조

| 경로 | 내용 |
| --- | --- |
| `backend/app/` | API, 서류 추출, 규칙 검수, AI 설명·보완 계획·질의응답·공고 후보 |
| `backend/scripts/` | 합성 시연·로컬 모델 준비 스크립트 |
| `backend/tests/` | 백엔드 단위·API 시험 |
| `frontend/src/` | 신청자·담당자 화면 |
| `data/synthetic/` | 자체 제작 합성 공고·서류 |
| `data/public/` | 공개 공고 원문과 검토용 규칙 후보 |
| `docs/` | 요구사항·시스템 설계·ERD·API 계약·규칙 승인 기준·모델 비교·버그 기록 |
| `evidence/` | 합성 시연 측정 원자료 |
| `runtime/`, `models/` | 로컬 DB·업로드·모델(저장소 제외) |

## 알려진 한계

- 실제 공개 공고에서는 점검 항목 후보 추출이 기대만큼 되지 않았습니다. 합성 공고 1회 측정에서는 후보 5건 중 3건이 인용 검증을 통과했습니다.
- AI 출력 검증은 형식·근거·금지 표현 확인이며 내용의 정확성 보증이 아닙니다. 담당자 확인이 필요합니다.
- 신청자 화면에서 확정한 신청 정보는 다시 편집할 수 없습니다. 잘못 입력하면 새 신청으로 시작합니다.
- 업로드 원본은 UUID 파일명으로 로컬 폴더에 저장되고 자동 삭제는 없습니다. 사용자 인증이 없으므로 합성 자료로만 사용합니다.

## 데이터 출처

- `data/synthetic/`: 자체 제작 합성 공고·서류(실제 증빙 아님)
- `data/public/`: 진주시·창원시가 공개한 지원사업 공고와 신청 양식. 출처 URL과 확보일은 각 공고의 `.md` 기준표에 기록
- 사용 라이브러리·모델 출처는 `docs/DEPENDENCIES.md` 참고
