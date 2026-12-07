# 화면 통합용 합성 공고

이 폴더의 두 PDF와 `backend.scripts.seed_demo`가 만드는 DB 데이터는 전부 가상 자료다. 실제 접수 중인 지원사업이나 진주·창원 실증 공고의 승인 결과가 아니다. 제목에 `[합성 시연]`, `demo_only=true`, `application_status=closed`를 명시한다.

프로젝트 루트에서 아래 한 명령으로 합성 시연 공고를 등록하고 서버를 실행한다. 시연 DB는 `runtime/demo.sqlite3`, 시연 업로드는 `runtime/demo-uploads/`로 일반 실행 데이터와 분리된다. 서버는 `127.0.0.1:8000`에서 열리며 로컬 승인 기능과 선택적 로컬 LLM은 꺼진다.

```powershell
& ./backend/scripts/start_demo.ps1
```

시드 등록만 확인할 때는 `& ./backend/scripts/start_demo.ps1 -PrepareOnly`를 사용한다. 포트 8000이 이미 사용 중이면 `-Port 8011`처럼 지정하고 화면의 `VITE_API_BASE_URL`도 같은 주소로 맞춘다. 기존 방식으로 직접 실행할 때는 DB와 업로드 경로를 모두 지정한다.

```powershell
$env:G_CHECK_DATABASE_PATH = 'runtime/demo.sqlite3'
$env:G_CHECK_UPLOAD_DIR = 'runtime/demo-uploads'
$env:G_CHECK_LOCAL_AI = '0'
$env:G_CHECK_ENABLE_LOCAL_APPROVAL = '0'
& .venv/Scripts/python.exe -m backend.scripts.seed_demo
& .venv/Scripts/python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

시드 명령을 다시 실행해도 기존 두 건을 덮어쓰지 않는다. 현재 공고 `GET /api/notices`에는 표시되지 않고, 확인된 프로필로 `POST /api/recommendations`에 `mode=demo`를 보낼 때만 후보가 나온다.

| 유형 | 프로필 예시 | 파일·유형 | 기대 검수 |
|---|---|---|---|
| 개인 | `individual`, 진주시, 관심 `취업`; `/facts`에서 `applicant_name=가상신청자`, `application_date=2026-09-30` 확인 | `personal_exam_good.pdf`는 `exam_proof`, `residence_good.pdf`는 `residence_record`; 각각 `/content`에서 값 확인 | 누락 → 두 파일 연결 후 확인한 날짜·성명은 `ok`. `personal_exam_bad.pdf` 또는 `residence_previous_month.pdf`로 바꾸면 `mismatch` |
| 사업자 | `business`, 창원시, 관심 `시설개선`, 사업자번호 `123-45-67890`, `confirmed=true` | `business_good.pdf`/`business_mismatch.pdf`는 `business_registration`; `/fields`에서 값 확인 | 누락 → 다른 번호는 `mismatch` → 정상 등록증 교체 후 `ok` |

업로드는 `purpose=application`을 사용한다. 문서 확인 뒤 `PATCH /api/applications/{id}/documents`로 연결하고 `POST /api/applications/{id}/checks`로 검수한다. 실제 파일과 API를 호출해 화면을 연결하되, 시연 영상·발표에서는 반드시 **합성 공고와 합성 증빙**이라고 밝힌다. 진주·창원 실제 공고는 팀 원문 검토·승인 전까지 계속 미승인이다.
