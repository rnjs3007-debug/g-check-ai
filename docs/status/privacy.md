# 개인정보 최소 조치와 남은 한계 (2026-10-01)

이 MVP는 합성 데이터 시연용이다. 실제 개인정보를 입력하거나 실제 사용자용 서비스로 운영하지 않는다.

## 현재 동작과 이번 조치

| 항목 | 현재 동작·조치 |
| --- | --- |
| 업로드 | 기본 `uploads/`에 UUID 파일명으로 원본 저장. 처리 뒤 자동 삭제와 보관 기간은 없다. |
| 로컬 DB | 기본 `runtime/g-check.sqlite3`에 프로필·추출값·검수 이력을 원본 값으로 저장. 화면의 일부 마스킹은 저장값을 바꾸지 않는다. |
| 로컬 AI | 코드의 Ollama 호출은 `127.0.0.1:11434`를 사용한다. 프런트 API 주소는 환경변수로 바꿀 수 있으므로 시연 설정을 확인한다. |
| 삭제 | `backend/scripts/purge_user_data.py`가 **명시한 DB와 업로드 폴더**의 사용자 데이터 행과 그 작업 행이 참조하는 UUID 원본 파일을 일괄 삭제한다. 기본은 건수 확인만 한다. |
| 제출 제외 | `.gitignore`에 `evidence/`, `upload_for_review/`를 추가했다. `.env`, `models/`, `runtime/`, `uploads/`도 제외된다. 제출 압축본은 별도로 검수한다. |

## 삭제 스크립트 사용법

인자 없이 실행하면 사용법만 출력하고 아무것도 열거나 삭제하지 않는다. 아래 예시는 **임시 합성 DB**에만 사용한다. 프로젝트 루트에서 실행한다.

```powershell
& .venv/Scripts/python.exe -m backend.scripts.purge_user_data --database <임시-합성-DB.sqlite3> --uploads <임시-합성-업로드-폴더>
& .venv/Scripts/python.exe -m backend.scripts.purge_user_data --database <임시-합성-DB.sqlite3> --uploads <임시-합성-업로드-폴더> --yes
```

첫 명령은 `rows` 테이블별 건수와 `upload_files` 건수만 출력한다. 두 번째 명령에서만 실제 삭제한다. 기본 DB `runtime/g-check.sqlite3`는 `--allow-default-db`가 없으면 거부하며, **이번 작업에서는 기본 DB에 스크립트를 실행하지 않는다.** 삭제 대상은 `checks`, `notifications`, `saved_notices`, `applications`, `jobs`, `profiles`의 모든 행과 `jobs.payload.document_id`가 참조하는 PDF/JPG/JPEG/PNG 원본이다. 공고 `notices`, 승인 규칙·검토 기록 `rule_sets`, 임베딩 인덱스는 삭제하지 않는다. 작업 기록이 없는 고아 업로드와 DB 백업·SQLite WAL의 잔여 데이터까지 안전하게 지우는 도구는 아니다.

## 이번 범위에서 하지 않은 것·한계

- **보관 기간** 및 기간 만료 후 자동 삭제는 없다. 삭제 스크립트는 운영자가 명시적으로 실행하는 일괄 정리 도구다.
- **DB 접근 통제·사용자 인증**과 **저장 데이터 암호화**는 없다. 실제 개인정보를 저장하기에 적합하지 않다.
- 원래 파일명은 작업 결과와 화면에 그대로 표시될 수 있다. 파일명에 이름 등이 있으면 노출될 수 있으며 **원래 파일명 마스킹은 이번 범위에서 하지 않았다.**
- API 응답에는 원본 입력값·문서 근거가 포함될 수 있다. 프런트 마스킹은 일부 숫자의 표시 처리일 뿐이다.
- `evidence/`와 `upload_for_review/`는 Git에서 무시하더라도 로컬 폴더와 수동 제출 압축본에는 남을 수 있다. 증거·제출 파일 목록을 따로 확인한다.
