# 화면 작업 공간 — 지현 담당

React/Vite 화면은 `GET /api/health`로 로컬 backend 연결을 확인하고 개인·사업자 프로필을 생성·조회·수정합니다. 문서 업로드·추출 확인과 합성 시연 공고의 신청·검수 결과까지 실제 API로 연결합니다.

화면의 서비스 설명은 **서류 점검 AI Agent**입니다. 제출서류의 누락·불일치는 규칙 엔진이 검수하고, AI는 결과의 설명·근거·보완 안내를 담당합니다. 검수 결과 화면의 **단계 로그·공고 근거·설명 문장·보완 우선순위**는 기본적으로 실제 backend 응답을 표시합니다. `VITE_USE_MOCK_EXPLAIN=true`로 개발 서버를 시작하면 `src/mocks/mockExplain.js` 예시 화면으로 돌아갑니다. `src/utils/explainAdapter.js`가 실제·예시 응답을 같은 화면 형식으로 변환하며 기존 항목별 판정과 `resolved`는 실제 API 응답을 사용합니다.

시연 화면에는 실제 개인정보를 입력하지 않습니다. 사업자등록번호와 계좌번호는 읽기 화면에서 일부를 가리고 입력 칸에서는 문자 표시를 숨기지만, API로 보내는 값은 사용자가 입력·확인한 원본입니다.

## 실행 (프로젝트 루트에서)

Node.js v24.21.0, npm 11.19.0 환경에서 다음 명령을 확인합니다.

```powershell
cd frontend
npm install
npm run dev
```

브라우저 주소는 `http://127.0.0.1:5173`입니다. 배포용 빌드는 `npm run build`로 확인합니다. API 주소는 `VITE_API_BASE_URL`을 우선 사용하고, 설정이 없으면 `http://127.0.0.1:8000`을 사용합니다. 다른 주소를 쓰려면 개발 서버 실행 전 PowerShell에서 `$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000'`처럼 설정합니다. 프로젝트 루트의 `.env.example`은 변수 이름 참고용이며 frontend 실행 때 자동으로 읽히지 않습니다. backend 실행 명령은 `../backend/README.md`를 따릅니다.

검수 API는 로컬 AI 설명을 기다릴 수 있어 화면에 로딩 문구를 표시하고 요청을 90초로 제한합니다. 시간 초과 시 이전 판정 결과를 새 결과로 덮어쓰지 않고 오류를 보여줍니다. 화면의 `steps`, `evidence`, `explanation`, `priority`는 새 검수 결과 또는 저장된 결과 조회에서 읽습니다.

프로필 화면은 `POST /api/profiles`, `GET/PATCH /api/profiles/{profile_id}`를 사용합니다. 시·도와 시·군은 필수이며 현재 상태, 한 줄에 하나씩 입력하는 관심 분야, 사업자 정보는 선택입니다. `confirmed`는 사용자가 직접 선택하며 기본값은 false입니다. 프로필 ID는 현재 화면에만 보관하므로 새로고침 후에는 표시된 ID를 직접 입력해 다시 조회합니다. 실제 개인정보 대신 합성 값만 사용합니다.

문서 화면은 `POST /api/documents`로 PDF/JPG/PNG를 접수하고 `GET /api/jobs/{job_id}`를 한 번 조회합니다. 처리가 계속 중이면 사용자가 **상태 새로고침**을 눌러 다시 조회합니다. 완료된 사업자등록증은 `/fields`로 여섯 값을 수정·확인합니다. 신청용 일반 증빙은 `/review`로 문서 종류를 먼저 확인한 뒤 `/content`로 추출 내용을 확인합니다. 추출 실패 시 서버의 오류 코드·메시지·다음 행동을 표시합니다. 실제 개인정보 대신 `../data/synthetic/uploads/`의 합성 자료를 사용합니다.

합성 시연 검수는 확인된 프로필에서 `POST /api/recommendations`의 `mode=demo` 후보를 조회해 시작합니다. `mode=current`는 현재 접수 공고를 별도로 조회하며, 응답의 `mode`와 항목의 `demo_only`를 화면에 표시합니다. 시연 전용 후보에 신청을 만들고, 신청 비교값을 확인한 뒤 `purpose=application`으로 업로드·확인한 문서를 연결합니다. 검수 실행과 결과 조회에서 전체·항목별 상태, 근거, 비교값, 다음 행동을 보여줍니다. 개인·사업자 합성 자료를 사용하며 실제 공고 승인은 수행하지 않습니다. 자세한 호출 순서와 합성 파일은 `../docs/status/frontend-api-guide.md`를 따릅니다.

같은 신청에 동일 유형의 새 문서를 업로드·확인해 다시 연결하면 이전 연결은 비활성화되고 revision이 증가합니다. 합성 신청 ID로 기존 신청을 다시 조회할 수 있고, 화면은 교체 전후 문서 ID와 이전·새 검수 결과를 구분합니다. 관심 공고는 신청과 별도로 `saved-notices` API로 명시적으로 저장·조회·해제합니다. 내부 알림 화면은 목록 조회와 조건 refresh, 읽음 처리, 해결된 알림 포함 조회를 제공합니다. 해결 상태는 backend의 검수·공고 조건 변화 결과로만 표시합니다. 관리자 화면은 공고 초안과 규칙 후보의 **조회 전용**이며 승인·공고 생성·수정 버튼은 없습니다. 현재 backend의 합성 시연 공고는 관리자 규칙 후보 조회 응답에 후보 규칙이 없으므로, 이 화면에서 합성 규칙 내용을 보여주지 않습니다.

`../docs/API_CONTRACT.md`와 실제 서버 응답에 맞춰 연결합니다. 합성 시연 공고와 실제 접수 공고를 구분하고 개인에게 사업자등록증을 요구하지 않습니다.


## 새 Windows PC에서 합성 사업자 시연 준비 (PowerShell)

필요한 프로그램은 Git, Python 3.12, Node.js와 npm입니다. 현재 `package-lock.json`의 Vite 8.3.1은 Node.js `^20.19.0 || >=22.12.0`을 요구합니다. 이 작업 PC에서는 Python 3.12.14, Node.js v24.21.0, npm 11.19.0으로 실행했습니다.

저장소를 clone한 뒤, 프로젝트 루트에서 실행합니다.

```powershell
git clone https://github.com/rnjs3007-debug/g-check-ai.git
cd g-check-ai
python --version
node --version
npm --version
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
cd frontend
npm install
cd ..
```

PowerShell에서 가상환경을 활성화하려면 프로젝트 루트에서 `.\.venv\Scripts\Activate.ps1`을 사용합니다. 위 명령과 아래 시연 스크립트는 `.venv`의 Python을 직접 호출하므로 활성화는 필수가 아닙니다. `python` 명령이 인식되지 않으면 Python 3.12 설치와 PATH를 먼저 확인합니다. 전역 Python에 `pip`로 패키지를 설치하지 않습니다.

첫 번째 PowerShell 터미널의 프로젝트 루트에서 시연 서버를 시작합니다. 저장소의 `backend/scripts/start_demo.ps1`이 합성 공고를 `runtime/demo.sqlite3`에 등록하고 업로드를 `runtime/demo-uploads/`에 분리하며, 로컬 AI와 관리자 승인을 끕니다. 일반 실행 DB인 `runtime/g-check.sqlite3`는 사용하지 않습니다.

```powershell
& .\backend\scripts\start_demo.ps1
```

두 번째 PowerShell 터미널의 프로젝트 루트에서 health를 확인하고 화면을 시작합니다.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
cd frontend
npm run dev
```

브라우저에서 `http://127.0.0.1:5173`을 엽니다. 기본 API 주소는 `http://127.0.0.1:8000`이므로 `.env` 파일은 필요하지 않습니다. backend를 다른 포트로 실행했다면 frontend 개발 서버를 시작하기 전에 두 번째 터미널에서 `$env:VITE_API_BASE_URL = 'http://127.0.0.1:포트'`로 주소를 지정합니다.

화면에서 **사업자**를 선택합니다. `data/synthetic/uploads/business_good.pdf`를 `프로필 정보 추출` / `사업자등록증`으로 업로드하고 job 완료·추출 필드를 확인한 다음, 그 값을 사업자 프로필에 입력합니다. 지역은 `경상남도` / `창원시`, 관심 분야는 `시설개선`, 사업자등록번호는 합성 파일의 `123-45-67890`을 사용하고 `confirmed`를 사용자가 확인합니다. `합성 시연 공고` 모드에서 `[합성 시연] 소규모 사업자 서류 검수`를 선택해 신청을 생성합니다. 이어 `data/synthetic/uploads/business_mismatch.pdf`를 `신청 증빙` / `사업자등록증`으로 업로드·확인·연결하면 최초 검수에서 등록번호 불일치를 확인할 수 있습니다. 같은 목적·유형으로 `business_good.pdf`를 다시 업로드·확인해 교체 연결하면 revision이 증가하고, 재검수에서 이전 불일치와 새 제출서류 확인 완료 결과를 나란히 볼 수 있습니다. 합성 검수 결과는 실제 공고 자격이나 접수 완료를 증명하지 않습니다.

이 흐름의 PDF는 문자층이 있어 로컬 OCR 모델 없이 시험할 수 있습니다. OCR 모델이 없는 환경에서 사진·스캔 PDF 경로는 여기서 검증하지 않습니다. 작업이 끝나면 각 터미널에서 `Ctrl+C`로 frontend와 backend를 종료합니다. `runtime/demo.sqlite3`와 `runtime/demo-uploads/`는 로컬 시연 데이터로 남으며 Git에 포함되지 않습니다.
