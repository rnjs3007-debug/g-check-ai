# 오류 기록

| 번호 | 일시 | 증상 | 원인 | 수정 파일 | 재테스트 결과 | 증거 파일명 |
| --- | --- | --- | --- | --- | --- | --- |
| bug01 | 2026-10-01 | 검색 시험 4개가 임시 `source.sqlite3` 파일 잠금으로 오류 | SQLite 연결의 `with`가 거래만 끝내고 연결은 닫지 않아 Windows 임시 폴더 정리가 실패 | `backend/app/retrieval.py`, `backend/tests/test_retrieval.py` | 검색 시험 4 통과·skip 0·실패 0; 전체 43 통과·skip 0·실패 0 | 캡처 없음 |
| bug02 | 2026-10-01 20:50 KST | qwen3:4b가 세 합성 사례에서 설명 대신 시스템 지시문을 반복해 모두 Fallback | 긴 시스템 프롬프트와 스키마 형식 요청에서 지시문이 `text` 응답으로 복제됨; 짧은 요청·실제 근거 예시·JSON 형식으로 변경 | `backend/app/explanation.py` | 최종 4b는 2/3 LLM·1/3 Fallback(숫자 변형 차단), 1.7b는 3/3 LLM·인용 검증 통과; 전체 48 통과·3 skip·실패 0 | 캡처 없음, 텍스트 증거: evidence/bug02_before.txt, bug02_after.txt (`bug02_1.7b.txt`, `bug02_after_trial.txt` 비교 기록) |
| bug03 | 2026-10-01 | C 단계 시험이 `main → explanation → retrieval → main` 순환 import로 시작 전 실패 | `retrieval.py`가 초기화 중인 `main.PROJECT_ROOT`를 참조 | `backend/app/paths.py`, `backend/app/main.py`, `backend/app/retrieval.py`, `backend/tests/test_retrieval.py` | 동일 명령 재실행 11 통과·skip 0·실패 0 | 캡처 없음, 텍스트 증거: evidence/bug03_before.txt, evidence/bug03_after.txt |

bug02는 **해결(한계 기록)**: 같은 합성 3사례를 모델별 5회 반복한 결과, qwen3:4b는 10/15 LLM·인용 통과(금액 사례 숫자 변형 5건 차단), qwen3:1.7b는 15/15 통과했다. 기본 설명 모델을 1.7b로 바꿨고 4b 환경변수 선택을 유지했다. 표본은 3개 합성 사례뿐이므로 실제 사용자 문서의 품질을 보장하지 않는다. 원시 응답: `evidence/bug02_repeat.txt`.

| 번호 | 일시 | 증상 | 원인 | 수정 파일·방법 | 재테스트 결과 | 증거 파일명 |
| --- | --- | --- | --- | --- | --- | --- |
| bug04 | 2026-10-01 | 요청된 지현 브랜치 해시와 원격 끝 커밋 불일치 | 지현이 `41f23559` 뒤에 README 문서 커밋 `48807db6`을 추가 | 코드 수정 없음; 최신 브랜치 차이 확인 후 병합 | 추가 변경은 `frontend/README.md` 1개 파일, 2줄 수정; 충돌 없는 병합 완료 | 캡처 없음, 텍스트 증거: evidence/bug04_before.txt |
| bug06 | 2026-10-01 | 프런트 흐름 파일 패치 문맥 불일치 | 패치의 기대 문구 위치가 실제 파일과 다름 | `frontend/src/components/PersonalCheckFlow.jsx` 최소 문맥으로 재적용 | 프런트 build 통과 | 캡처 없음, 텍스트 증거: evidence/bug06_before.txt |
| bug07 | 2026-10-01 | 첫 프런트 build에서 `vite`를 찾지 못함 | `frontend/node_modules` 미설치 | lockfile 기준 `npm ci` | 프런트 build 통과 | 캡처 없음, 텍스트 증거: evidence/bug07_before.txt |
| bug08 | 2026-10-01 | 샌드박스 `npm ci`가 레지스트리 접근 EACCES로 실패 | npm 패키지 다운로드 권한 부족 | 임시 캐시와 권한 상승으로 `npm ci` 재실행 | 18개 패키지 설치, 프런트 build 통과 | 캡처 없음, 텍스트 증거: evidence/bug08_before.txt |
| bug09 | 2026-10-01 | 하반기 임시 DB 시험 종료 시 SQLite 파일 잠금 | 증거 스크립트의 연결 context가 거래만 종료하고 연결은 닫지 않음 | `evidence/h2_llm_check.py`에서 연결 명시 종료 | 같은 시험 HTTP 201, LLM·인용 검증 통과, 종료 코드 0 | 캡처 없음, 텍스트 증거: evidence/bug09_before.txt |
| bug10 | 2026-10-01 | 삭제 스크립트 시험 3개가 Windows 임시 SQLite 파일 잠금으로 오류 | 시험 준비·조회에서 `with sqlite3.connect()`가 거래만 끝내고 연결을 닫지 않음 | `backend/tests/test_purge_user_data.py`의 연결을 `closing`으로 명시 종료; `backend/scripts/purge_user_data.py`도 동일 방식으로 명시 | 동일 명령 3 통과·건너뜀 0·실패 0 | 캡처 없음, 텍스트 증거: evidence/bug10_before.txt, evidence/bug10_after.txt |
| bug11 | 2026-10-01 | 전체 안전 시험 3개가 승인 API 차단 장치에서 오류 | 시험 실행 범위 문제(제외 누락), 코드 결함 아님 | 코드 수정 없음; `test_synthetic_open_approval_enters_current_recommendations`, `test_synthetic_approval_rejects_invalid_review_records`, `test_synthetic_approval_preserves_review_warning_and_blocks_others` 제외 | 나머지 전체 안전 시험 54 통과·건너뜀 0·실패 0; 정책상 미실행 3 | 캡처 없음, 텍스트 증거: evidence/bug11_before.txt, evidence/bug11_after.txt |
| bug12 | 2026-10-01 | `-text` 추가 후 스테이징된 후보 JSON 해시가 기존 blob 값으로 남음 | 추적 중 파일은 `-text`만으로 blob이 갱신되지 않음 | 작업 파일을 보존한 채 `git rm --cached` 후 `git add`로 인덱스 재등록 | 스테이징 blob·작업 파일·임시 백업 SHA-256 모두 `96cd9400…6144f` 일치 | 캡처 없음, 텍스트 증거: evidence/bug12_before.txt |
| bug13 | 2026-10-01 | `git diff --cached --check`가 승인 JSON의 CRLF를 후행 공백으로 표시 | 정상 경고(스타일 검사), 코드 결함 아님 | 승인된 바이트와 줄바꿈 유지; 파일 내용 수정 없음 | 스테이징 blob과 작업 파일 SHA-256 일치, 이후 두 clone에서 재확인 예정 | 캡처 없음, 텍스트 증거: evidence/bug13_before.txt |
| bug23 | 2026-10-02 | 빈 임시 DB에서 없는 L2 초안 저장 요청이 404 대신 SQLite `no such table: notice_drafts`로 실패 | 저장 경로가 기능 전용 테이블 준비 전에 조회 | `backend/app/notice_draft.py`에서 저장 경로도 테이블을 준비 | 동일 명령 1 통과; 전체 안전 시험 86 통과·skip 0·실패 0, 승인 API 3건 제외 | 캡처 없음, 텍스트 증거: evidence/bug23_before.txt, evidence/bug23_after.txt |
