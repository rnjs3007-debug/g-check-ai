# 의존성·모델·데이터 출처

기준: `backend/requirements.txt`, `backend/requirements-dev.txt`, `frontend/package.json`의 고정 버전. 라이선스 표기는 이 PC의 설치 패키지 메타데이터에서 확인한 값이며, 재배포 조건 전체의 법률 검토를 대신하지 않는다. 하위 의존성은 별도 확인 필요하다.

| 영역 | 패키지 | 버전 | 코드에서의 용도 | 설치 메타데이터의 라이선스 |
| --- | --- | --- | --- | --- |
| 백엔드 | fastapi | 0.142.1 | HTTP API | MIT |
| 백엔드 | uvicorn | 0.54.0 | ASGI 서버 | BSD-3-Clause |
| 백엔드 | python-multipart | 0.0.32 | 파일 업로드 폼 | Apache-2.0 |
| 백엔드 | pypdf | 6.19.0 | PDF 문자층 추출 | BSD-3-Clause |
| 백엔드 | pypdfium2 | 5.13.0 | 스캔 PDF 렌더링 | BSD-3-Clause, Apache-2.0 및 의존성 라이선스 |
| 백엔드 | rapidocr | 3.9.2 | 이미지 문자 인식 | Apache-2.0 |
| 백엔드 | onnxruntime | 1.30.0 | OCR 모델 추론 | MIT License |
| 개발 시험 | httpx | 0.28.1 | API 시험 클라이언트 | BSD-3-Clause |
| 개발 시험 | reportlab | 5.0.1 | 합성 시험 PDF 생성 | BSD license; 설치 배포본의 license.txt 참조 |
| 프런트 | react | 19.3.0 | 화면 컴포넌트 | MIT |
| 프런트 | react-dom | 19.3.0 | 브라우저 렌더링 | MIT |
| 프런트 개발 | vite | 8.3.1 | 개발 서버·빌드 | MIT |

## 로컬 AI

| 모델·실행기 | 사용 확인 | 가중치·실행기 라이선스 |
| --- | --- | --- |
| Ollama | `backend/scripts/start_local_ai.ps1`이 `127.0.0.1:11434`에서 실행; `backend/app/local_ai.py`가 로컬 API를 호출 | 공식 배포처 확인 필요 |
| qwen3:1.7b | `backend/app/explanation.py`의 설명·안내, `repair_plan.py`의 계획, `ask.py`의 질의응답, `notice_draft.py`의 담당자 후보 제안, `extract.py`→`local_ai.py`의 규칙 파서 누락 필드 보조 추출에 기본 사용. 환경변수로 일부 기능의 모델을 바꿀 수 있음 | Apache 2.0. 작성자 확인, 제출 전 공식 모델 카드로 재확인 필요 |
| bge-m3 | `backend/app/ai_runtime.py`의 시작 시 `/api/embed` 워밍업. `retrieval.py`에 승인 규칙 임베딩·SQLite 색인·검색 함수가 구현되어 있으나 현재 신청 점검 경로에서는 호출되지 않음 | MIT. 작성자 확인, 제출 전 공식 모델 카드로 재확인 필요 |

현재 신청 점검은 승인 규칙의 근거를 직접 조회한다. 따라서 점검·설명·질의응답 흐름에서 RAG 검색은 사용하지 않는다. 별도의 벡터 DB 서비스는 없으며, `backend/app/retrieval.py`의 SQLite 임베딩 색인 코드는 현재 흐름과 분리되어 있다.

## 데이터 출처

| 자료 | 출처 | Git 추적 |
| --- | --- | --- |
| `data/synthetic/notices/`, `data/synthetic/uploads/`의 합성 공고·서류 | 자체 제작 합성 데이터 | 기본 합성 PDF는 추적됨. 미추적 합성 PDF는 별도 확인 필요 |
| `data/public/jinju_2026_youth_exam_fee_notice.pdf` | 진주시 청년 자격증 응시료 공고 (`data/public/jinju_2026_youth_exam_fee.md`에 공식 출처 기록) | 추적 중 |
| `data/public/changwon_2026h2_environment_notice.pdf`, `data/public/changwon_2026h2_environment_application.pdf` | 창원시 하반기 소상공인 경영환경 개선 공고·신청 양식 | 추적 중 |
| `data/public/changwon_2026_environment_notice_converted.pdf` | 창원시 상반기 공고 HWP를 변환한 PDF (`data/public/changwon_2026_environment.md` 참고) | 추적 중 |

공개 공고의 저작권·재배포 가능 범위와 모델 가중치 라이선스는 제출 전에 공식 배포처 확인 필요.
