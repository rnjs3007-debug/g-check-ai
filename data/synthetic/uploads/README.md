# 화면 연결용 합성 업로드 자료

모든 PDF는 프로그램으로 만든 가상의 테스트 자료이며 실제 증빙이 아니다. `manifest.json`의 `purpose=application`, `document_type`으로 업로드한다. 이 파일들은 실제 공고의 서식·전체 조건을 충족하는 정답 증빙이 아니다.

| 파일 | 확인할 동작 | 제한 |
|---|---|---|
| personal_exam_good.pdf | 성명·시험명·2026-01-01 추출 | 실증 공고의 지원과목·응시 진위는 별도 확인 |
| personal_exam_bad.pdf | 다른이름·2025-12-31 추출 후 이름/기준일 불일치 | 자동 비교 규칙이 연결된 합성 시험에서 검증 |
| personal_exam_ambiguous.pdf | 일자가 없는 날짜는 null·확인 필요 | 누락된 날짜를 임의로 보완하지 않음 |
| personal_exam_prose.pdf | 로컬 LLM의 문장형 필드 후보 추출·근거 검증 | 현재 실제 시험에서는 성명·응시일 2개가 통과하고 시험명은 근거 검증에서 거절됨. `G_CHECK_LOCAL_AI=1`과 모델 실행 필요 |
| residence_good.pdf | 2026-09-01 발급일 추출 | 신청일을 2026-09-30으로 설정한 월 비교 사례. 주소 이력 없음 |
| residence_previous_month.pdf | 2026-08-31 발급일, 신청월 불일치 | 신청일을 2026-09-30으로 설정 |
| receipt.pdf | 성명·과목·25,000원 → 25000 | 실제 결제 영수증 아님 |
| business_good.pdf | 가상상점·123-45-67890 추출 | 합성 프로필 번호와 비교 |
| business_mismatch.pdf | 999-88-77777 추출 | 프로필 번호 123-45-67890과 불일치 |
| business_scanned.pdf | 문자층이 없는 합성 스캔 PDF에서 상호·등록번호를 로컬 OCR로 추출 | OCR 모델 필요. 다른 필드는 문서에 없어 null·확인 필요 |
| business_certificate.pdf | 사업자등록증명 유형과 발급일 | 등록증 유형을 대신하지 않음 |

개인 비교값 예시: `applicant_name=가상신청자`, `application_date=2026-09-30`. `/content`로 추출값을 확인한 뒤 비교한다. 파일 이름의 good은 예시의 해당 필드가 정상이라는 의미이며 전체 신청 준비 완료가 아니다.

재생성: 프로젝트 루트에서 `.venv/Scripts/python.exe -m backend.scripts.generate_samples`.
전체 서버 시험: `.venv/Scripts/python.exe -m unittest discover -s backend/tests -v`.
실제 로컬 모델 시험: `.venv/Scripts/python.exe -m backend.scripts.local_ai_smoke`.
