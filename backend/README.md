# 서버 작업 공간 — 사용자 담당

2026-09-30 현재 프로필 저장, PDF/JPG/PNG 업로드·추출, 공고 후보, 신청·검수·재검수, 검수 기반 내부 알림과 로컬 관리자 규칙 후보·승인 API가 실행됩니다. 실제 공고 두 건은 아직 미승인으로 검수할 수 없습니다. 프로필별 후보 비교·관심 공고 저장·마감/새 후보 알림 갱신을 구현했습니다. 실제 공고 승인과 화면 통합은 남아 있습니다.

## 실행 (Windows PowerShell, 프로젝트 루트)

```powershell
python -m venv .venv
& .venv/Scripts/python.exe -m pip install -r backend/requirements.txt
& .venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

브라우저 확인: `http://127.0.0.1:8000/docs`, 상태 확인: `http://127.0.0.1:8000/api/health`. 화면 개발 서버는 `localhost:5173` 또는 `127.0.0.1:5173`에서 CORS 허용됩니다. 이 PC에서는 Python 3.12로 실행·검증했습니다.

개발 테스트 의존성은 `backend/requirements-dev.txt`로 설치하고 `python -m unittest discover -s backend/tests -v`를 실행합니다. 테스트 PDF는 가상 이름·번호를 실행 중에 생성합니다.

저장소에 포함된 합성 공고·합성 PDF를 실제 API에 연결해 개인·사업자 누락→불일치→교체 후 정상과 내부 알림 해결을 한 번에 확인하려면 다음 명령을 실행합니다. 임시 DB·업로드 폴더를 만들고 종료 시 지우므로 평소 `runtime/` 데이터에 영향을 주지 않습니다. `requirements-dev.txt`가 설치되어 있어야 합니다.

```powershell
& .venv/Scripts/python.exe -m backend.scripts.verify_demo
```

이 명령은 브라우저 화면 시험이나 실제 공고 규칙 승인을 대신하지 않습니다.

## 현재 동작

- `POST /api/profiles`, `GET/PATCH /api/profiles/{id}`: 개인/사업자 프로필을 로컬 SQLite에 저장·조회·수정. 개인은 사업자 필드가 불필요합니다.
- `POST /api/documents`: `multipart/form-data`에서 `file`, `purpose=profile|application`, 선택 `document_type=business_registration`을 받습니다. 10MB 이하 PDF/JPG/PNG만 받으며 `202`와 `document_id`, `job_id`, `state=queued`를 돌려줍니다.
- `GET /api/jobs/{job_id}`: `queued/running/succeeded/failed`, 오류 코드·다음 조치, 추출 필드·페이지 근거를 돌려줍니다.
- `GET /api/notices`: 승인됐고 현재 접수 중인 공고만 보여줍니다. 현재 등록된 두 공고는 마감·미승인이라 `{"items": []}`입니다.
- `GET /api/admin/notices`: 확보한 공개 공고 2건의 검토용 초안 메타데이터를 보여줍니다.
- `GET /api/admin/notices/{id}/rules`: 진주 16개, 창원 기준표 42개 후보의 ID·출처 대조 결과와 검토 파일 해시를 보여줍니다. 진주는 업로드 서류 5종과 별도로 공식 화면의 시스템 입력 2항목을 각각 사람 확인 규칙으로 포함합니다. 창원은 공고 PDF 근거 36개를 대조했으며 지역 조건 출처와 신청 양식 HWP 서식 6개의 인쇄 쪽 확인이 남아 승인 차단 사유를 반환합니다. `candidate_rule_count`는 기준표 전체, `application_rule_count`는 최초 사업 신청 검수 대상 수입니다.
- `POST /api/admin/notices/{id}/approve`: `G_CHECK_ENABLE_LOCAL_APPROVAL=1`일 때만 사용합니다. 아름·지현이 실제로 원문과 규칙표를 대조한 후 두 이름, 날짜, 검토 메모, 조회 응답의 파일 해시를 보냅니다. 접수 상태·시연 여부는 승인 조건이 아니며 승인 뒤에도 그대로 유지됩니다. 하반기 `changwon-region`의 미확인 지역 조건은 지정된 검토 메모가 있을 때만 경고로 보존하고 자동 적격 판정에 사용하지 않습니다. 인증이 없으므로 외부에 공개하지 않습니다. 지금까지 실제 공고에는 호출하지 않았습니다.

검토 기록을 제출 소스의 새 DB로 재현할 때는 `data/public/approval_records.example.json`의 자리표시자를 실제 두 팀원의 기록과 현재 조회 해시로 교체한 별도 JSON을 준비하고, `python -m backend.scripts.seed_approved --records <기록.json> --database <새 DB 경로>`를 사용합니다. 스크립트는 기존 DB를 덮어쓰지 않고 승인 API의 검증을 그대로 거칩니다. 예시 파일을 승인 기록으로 사용하지 마세요.
- `PATCH /api/documents/{document_id}/fields`: 완료된 사업자등록증 추출 결과의 여섯 필드를 사용자가 수정·확인합니다. `{"fields": {...}, "confirmed": true}`를 보냅니다. 원 추출값과 사용자 수정 출처를 보존하고, 수정값에 원문 근거를 잘못 붙이지 않습니다. 확인은 자격 판정이 아니며 빈 필드는 이후에도 확인 필요입니다.
- `PATCH /api/documents/{document_id}/review`: 신청용 일반 증빙을 업로드한 뒤 `{"confirmed":true,"document_type":"업로드할_때_지정한_유형"}`으로 파일 종류를 사용자 확인합니다. 확인 전 검수는 `needs_review`입니다. 이는 내용이나 자격의 검증이 아닙니다. 사업자등록증은 `/fields`를 사용합니다.
- `POST /api/applications`, `GET /api/applications/{id}`: 기존 프로필·공고 ID로 신청을 만들고 연결 자료·최근 검수 ID를 조회합니다. 신청 주체가 다르면 409입니다.
- `PATCH /api/applications/{id}/documents`: `purpose=application`으로 업로드해 처리가 완료된 문서 ID를 `{"document_id":"..."}`로 연결합니다. 같은 문서 유형을 교체하면 이전 항목은 비활성, 새 항목은 revision이 증가합니다.
- `POST /api/applications/{id}/checks`, `GET /api/checks/{id}`: 승인된 공고·동일 버전의 승인 규칙 세트·확인 완료 프로필이 있을 때 동기 검수 결과를 저장·조회합니다. 미확인 프로필은 409로 막고 검사·알림을 만들지 않습니다. 누락·불일치·확인 필요와 다음 행동, 근거, 규칙 버전, 재검수 이전 ID·해결 여부를 포함합니다. 실증 공고는 미승인이라 409입니다.
- 텍스트 PDF는 pypdf로 읽습니다. 문자층이 전혀 없는 스캔 PDF는 10쪽 이내에서 PDFium으로 화면을 렌더링해 같은 로컬 RapidOCR로 읽습니다. 텍스트·스캔이 섞인 PDF에서 텍스트 없는 내부 쪽의 자동 OCR은 아직 지원하지 않습니다. 이 혼합 PDF는 빈 쪽 하나만으로 실패 처리하지 않으며, 필수 비교값이 추출되지 않으면 검수에서 `needs_review`로 남습니다. `PARTIAL_READABLE_TEXT` 오류는 사용하지 않습니다. 사업자등록증에서는 라벨이 있는 상호·등록번호·주소·개업일·업태·종목만 추출하며 무조건 사용자 확인이 필요합니다. 읽지 못한 파일은 실패 상태입니다.
- 사진도 로컬 RapidOCR 한국어 모델로 읽습니다. 원본 업로드는 외부 API로 보내지 않습니다. 모델이 없는 PC에서 사진·스캔 PDF는 `OCR_UNAVAILABLE`을 돌려줍니다. 10쪽 초과 스캔 PDF는 `SCAN_PDF_TOO_LONG`, 렌더링 시 한 변이 5,000픽셀을 넘는 페이지는 `SCAN_PDF_TOO_LARGE`로 재업로드를 요청합니다.

처음 사진 OCR을 사용할 PC에서는 다음 명령으로 공개 모델을 한 번 내려받습니다. 모델 파일은 `models/rapidocr/`에 저장되고 Git에 올리지 않습니다. 그 뒤 추론은 로컬에서 실행됩니다.

```powershell
& .venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
& .venv/Scripts/python.exe backend/tests/ocr_smoke.py
```

이 PC에서 2026-09-30 합성 한국어 등록증 이미지의 상호·등록번호를 읽는 테스트가 통과했습니다. 모델 다운로드 출처: [RapidOCR 프로젝트](https://github.com/RapidAI/RapidOCR), [한국어 인식 모델 목록](https://github.com/RapidAI/RapidOCRDocs/blob/main/docs/model_list.md). 이 결과는 실제 흐린 사진에서의 정확도를 보장하지 않습니다.

자료는 `uploads/`, 상태는 `runtime/g-check.sqlite3`에 저장하며 Git 공유에서 제외됩니다. 현재 사용자 계정·인증·보관기간·삭제 API가 없어 실제 개인정보는 입력하지 말고 합성 자료로 개발합니다.

`backend/app/rules.py`는 필수 자료 누락, 필드 불일치, 실제 날짜 비교, 판독 불가와 근거 누락을 구분합니다. 새 `manual_review` 규칙은 문서가 있어도 정책·내용 확인 전에는 `needs_review`를 유지합니다. 합성 개인·사업자 재검수 및 진주 16개 후보의 합성 DB 승인 흐름을 테스트했습니다. 검수 결과의 누락·불일치/확인 필요는 로컬 내부 알림으로 연결되고 재검수 시 중복을 억제합니다. `GET /api/notifications?profile_id={id}`와 관리자 승인 요청 형식은 `docs/API_CONTRACT.md`에 있습니다. 실제 공고 승인과 실제 증빙 검수 품질은 아직 확인되지 않았습니다.

## 10월 1일 연결 기능

- 개인 증빙(`exam_proof`, `exam_receipt`, `residence_record`, `health_insurance_record`, `bank_account_copy`)과 사업자등록증명(`business_certificate`)의 명시 필드를 추출한다. `PATCH /api/documents/{id}/content`에서 사용자가 내용을 확인하며, `/review`는 문서 종류만 확인한다.
- `PATCH /api/applications/{id}/facts`에서 필요한 신청자 이름과 신청일을 확인한다. 합성 승인 규칙에서 응시 기준일, 이름 일치, 신청월 발급일을 비교하고 자료 교체 후 재검수한다.
- `POST /api/recommendations`는 프로필로 승인·접수 중 공고를 비교한다. `mode=demo`는 승인된 마감 시연 공고만 조회한다. 현재 두 실제 공고는 미승인이라 둘 다 빈 결과다.
- 관심 공고 저장·조회는 `/api/profiles/{id}/saved-notices`, 새 후보·마감 알림 갱신은 `POST /api/notifications/refresh`를 사용한다. 화면이 실행 중일 때 약 60초마다 갱신한다.
- 합성 업로드 자료 11개와 예상 동작은 `data/synthetic/uploads/README.md`를 따른다. API 상세 요청은 `docs/API_CONTRACT.md` 8~12절을 따른다.

## 실제 공고 승인 전 화면 통합 시험

지현이 사용자 화면의 추천→업로드→검수→재검수를 실제 API로 연결할 때는 [합성 공고 실행 안내](../data/synthetic/notices/README.md)를 사용한다. `runtime/demo.sqlite3`라는 별도 DB에 가상 개인·사업자 공고 2건을 **명시적으로** 등록한다. 둘 다 `[합성 시연]` 제목·`demo_only=true`·마감 상태이므로 현재 접수 추천에는 섞이지 않고 `mode=demo`에서만 보인다. 실제 진주·창원 공고의 승인 상태는 바꾸지 않는다.

프로젝트 루트에서 `& ./backend/scripts/start_demo.ps1`을 실행하면 합성 시드와 서버를 한 번에 시작한다. 시연 업로드는 `runtime/demo-uploads/`에 분리되고 로컬 승인 기능은 비활성화된다. 시드만 점검할 때는 `-PrepareOnly`를 붙인다.

## 선택적인 로컬 LLM 실행

정형 라벨 추출은 Ollama가 없어도 작동한다. 문장형 자료의 후보 추출을 사용하려면 PowerShell에서 다음 순서로 실행한다. 첫 준비에 Ollama 실행 파일 약 1.46GB와 모델 약 1.36GB를 내려받는다. 모델과 업로드는 Git에 포함되지 않는다.

```powershell
& ./backend/scripts/setup_local_ai.ps1
& ./backend/scripts/start_local_ai.ps1
```

두 번째 명령은 첫 터미널에 유지한다. 다른 터미널에서 모델을 가져온다. Ollama 기본 pull이 일부 PC에서 모델 저장소에 연결되지 않아 공식 모델 파일을 직접 받아 SHA-256을 대조한 후 로컬로 등록하는 명령을 준비했다.

```powershell
& ./backend/scripts/import_local_model.ps1
$env:G_CHECK_LOCAL_AI = '1'
& .venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

`GET /api/ai/status`로 `ready`를 확인한다. 세 번째 터미널에서 `.venv/Scripts/python.exe -m backend.scripts.local_ai_smoke`로 실제 모델 시험을 실행할 수 있다. 이 PC의 `qwen3:1.7b` 합성 문장형 PDF 시험은 성명·응시일 2/3 필드를 맞혔고 시험명은 근거 검증에서 거절했다. 소요 시간은 해당 실행에서 약 1.2초였으며 장비에 따라 다르다. 근거가 없는 후보는 저장하지 않고 누락 필드는 사용자 확인으로 남긴다. 모델 실행은 127.0.0.1에만 연결하며 `OLLAMA_NO_CLOUD=1`로 서버를 시작한다.

출처: [Ollama Windows 실행 안내](https://docs.ollama.com/windows), [Ollama Chat API](https://docs.ollama.com/api/chat), [Qwen3 모델 원본](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF).

구현 전 `../docs/API_CONTRACT.md`를 확인합니다. 로컬 LLM은 후보 추출, 날짜·필드 비교는 코드로 처리합니다. 읽지 못한 자료는 확인 필요 상태입니다.

