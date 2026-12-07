# 프론트엔드 API 연결 순서와 실서버 응답

검증일: 2026-10-01. `backend/scripts/start_demo.ps1 -Port 8768`로 실제 Uvicorn 서버를 실행하고, 저장소의 합성 PDF를 HTTP로 업로드해 얻은 응답을 아래에 발췌했다. UUID와 시각은 이 실행의 실제 값이며 재실행하면 달라진다. JSON 예시는 응답에서 화면에 필요한 키만 발췌했으므로 나머지 키와 필드 제약은 `docs/API_CONTRACT.md`를 따른다. **합성 공고·증빙의 결과이며 진주·창원 공고는 승인하지 않았다.** 프론트엔드 파일은 이 작업에서 변경하지 않는다.

프로젝트 루트에서 `& ./backend/scripts/start_demo.ps1 -Port 8768`로 서버를 시작한다. 화면 개발 서버를 포트 5173으로 쓴다면 실행 전에 `VITE_API_BASE_URL=http://127.0.0.1:8768`을 설정한다. 백엔드는 `127.0.0.1:5173`과 `localhost:5173` 출처만 CORS로 허용한다. 기본 시연 명령은 로컬 LLM과 실제 공고 승인 API를 끈다.

## 1. 프로필 확인 → 추천

개인은 `POST /api/profiles`에 아래 본문을 보내고 `profile_id`를 보관한다. 처음에는 `confirmed=false`로 저장해 화면에서 내용을 검토한 뒤 `PATCH /api/profiles/{profile_id}`에 **전체 프로필 본문**을 다시 보내면서 `confirmed=true`로 바꾼다. 개인에게 사업자등록증을 요구하지 않는다.

```json
{"applicant_type":"individual","region":{"province":"경상남도","city":"진주시"},"current_status":"job_seeker","interests":["취업"],"confirmed":false}
```

실제 `POST` 응답 발췌:

```json
{"profile_id":"189c3575-440d-4f8f-9a31-ef0de48612d4","applicant_type":"individual","region":{"province":"경상남도","city":"진주시"},"business":null,"confirmed":false}
```

확인 전 `POST /api/recommendations`에 `{"profile_id":"189c3575-440d-4f8f-9a31-ef0de48612d4","mode":"current"}`를 보내면 실제 응답은 다음과 같다.

```json
{"items":[],"mode":"current","as_of":"2026-10-01","requires_profile_confirmation":true}
```

확인 후 같은 추천 요청의 실제 응답은 `{"items":[],"mode":"current","as_of":"2026-10-01","requires_profile_confirmation":false}`다. 현재 접수 공고가 0건임을 그대로 보여준다. 과거 합성 시연을 명시적으로 선택한 경우에만 `mode:"demo"`를 보낸다. 그 응답에는 `mode:"demo"`, 항목의 `demo_only:true`, `application_status:"closed"`, `eligibility_confirmed:false`가 함께 있어 현재 목록과 구분된다.

```json
{"items":[{"notice_id":"synthetic-demo-personal","title":"[합성 시연] 개인 응시서류 검수","application_status":"closed","demo_only":true,"check_supported":true,"eligibility_confirmed":false,"interest_match_count":1}],"mode":"demo","as_of":"2026-10-01","requires_profile_confirmation":false}
```

`GET /api/notices`의 실제 응답은 `{"items":[]}`이며 이 경로 자체가 **승인·접수 중·비시연** 목록이다. 모드와 빈 목록의 사유를 화면에서 구분해야 할 때는 `POST /api/recommendations`의 `mode`와 `requires_profile_confirmation`을 사용한다. `GET /api/admin/notices`의 실제 두 공고는 `draft`·`closed`·`demo_only`; 관리자 초안으로만 표시하고 검수 가능 공고로 제시하지 않는다.

사업자는 `applicant_type:"business"`와 `business`의 상호·번호 등 확인값으로 같은 프로필 API를 쓴다. 등록증을 먼저 읽는 화면은 `POST /api/documents`에 `purpose=profile`, `document_type=business_registration`을 보내고 아래의 작업 조회와 `/fields` 확인을 거쳐, 확인한 여섯 필드를 `PATCH /api/profiles/{id}`의 `business`에 넣는다. 문서 확인 API가 프로필을 자동으로 갱신하지는 않는다. 이번 실서버의 합성 사업자 프로필은 `region.city="창원시"`, `business.registration_number="123-45-67890"`로 만들었고, `mode=demo` 추천에서 `synthetic-demo-business` 한 건을 받았다.

## 2. 신청 생성 → 업로드 → 필드 확인

선택한 공고로 `POST /api/applications`에 `{"profile_id":"189c3575-440d-4f8f-9a31-ef0de48612d4","notice_id":"synthetic-demo-personal"}`를 보낸다. 실제 응답 발췌:

```json
{"application_id":"c2a402cf-4779-45ec-8bb2-b8dc11068779","notice_id":"synthetic-demo-personal","applicant_type":"individual","demo_only":true,"documents":[],"latest_check_id":null}
```

개인의 이름·신청일 비교가 필요한 경우 `PATCH /api/applications/{id}/facts`에 `{"applicant_name":"가상신청자","application_date":"2026-09-30","confirmed":true}`를 보낸다. 실제 응답의 `facts`는 다음과 같았다. 이 날짜는 사용자가 확인한 비교값이며 공식 접수 완료일의 증거가 아니다.

```json
{"applicant_name":"가상신청자","application_date":"2026-09-30","confirmed":true,"confirmed_at":"2026-10-01T04:33:01.053768+00:00"}
```

파일은 `POST /api/documents`의 `multipart/form-data`로 올린다. 개인 예시는 `file=personal_exam_bad.pdf`, `purpose=application`, `document_type=exam_proof`다. 202 응답의 실제 값:

```json
{"document_id":"542e9e71-0db3-4afd-8601-60d2e194c022","job_id":"f9b7fd8e-67b3-45e6-bb71-1bcbff1389d0","state":"queued"}
```

`GET /api/jobs/{job_id}`를 `succeeded` 또는 `failed`까지 조회한다. 실제 성공 응답 발췌:

```json
{"state":"succeeded","document_type":"exam_proof","fields":{"applicant_name":"다른이름","exam_name":"합성시험","exam_date":"2025-12-31"},"evidence":{"exam_date":{"file_name":"personal_exam_bad.pdf","page":1,"quote":"응시일: 2025-12-31"}},"requires_confirmation":true,"pages_read":1,"extraction_method":"pdf_text"}
```

일반 증빙은 먼저 `PATCH /api/documents/{document_id}/review`에 `{"confirmed":true,"document_type":"exam_proof"}`로 **문서 종류**를 확인한다. 이름·날짜 비교에는 이어서 `PATCH /api/documents/{document_id}/content`에 `{"fields":{"applicant_name":"다른이름","exam_name":"합성시험","exam_date":"2025-12-31"},"confirmed":true}`를 보낸다. 이 실제 응답에는 `fields_confirmed:true`, `requires_confirmation:false`, `confirmation_source:"user_field_review"`가 있었다. 읽지 못한 필드도 키를 생략하지 말고 `null`로 보낸다.

사업자등록증은 `/review`나 `/content` 대신 `PATCH /api/documents/{id}/fields`에 여섯 필드(`name`, `registration_number`, `address`, `opened_on`, `business_type`, `business_item`)를 모두 보낸다. 합성 `business_mismatch.pdf`의 실제 확인 응답 발췌:

```json
{"state":"succeeded","document_type":"business_registration","fields":{"name":"가상상점","registration_number":"999-88-77777","address":null,"opened_on":"2024-03-01","business_type":null,"business_item":null},"requires_confirmation":false,"confirmation_source":"user_field_review"}
```

확인한 문서는 `PATCH /api/applications/{id}/documents`에 `{"document_id":"542e9e71-0db3-4afd-8601-60d2e194c022"}`로 연결한다. 응답의 `documents`는 실제로 `[ {"document_id":"542e9e71-0db3-4afd-8601-60d2e194c022","document_type":"exam_proof","revision":1,"active":true} ]`였다. 사업자 프로필에 썼던 `purpose=profile` 업로드는 신청에 연결할 수 없으므로, 신청 검수용은 `purpose=application`으로 별도 업로드한다.

## 3. 검수 → 교체·재검수 → 알림

`POST /api/applications/{id}/checks`는 확인한 프로필과 승인 규칙이 필요하다. 문서 없는 합성 개인 신청의 실제 응답 발췌:

C 단계 응답에는 기존 `items`와 `overall_status`에 더해 `steps[]`, 항목별 공고 근거 `evidence[]`, 우선 보완 항목 `priority[]`, 최우선 항목의 `explanation`이 들어간다. 화면은 `explanation.source=fallback`이어도 규칙 판정과 우선순위를 그대로 표시하면 된다. `steps`는 `name`, `status(done|skipped|fallback)`, `detail`; `evidence`는 `quote`, `page`, `notice_id`, `rule_id`; `priority`는 `rule_id`, `level(missing|mismatch|date|manual_review)`, `reason`을 사용한다. 새 필드의 빈 값은 `[]` 또는 `""`이며 기존 ID 필드의 `null`은 유지한다. 4단계 `승인 규칙 근거 조회`는 임베딩 검색이 아닌 규칙 원문 직접 조회이며 `role="규칙"`을 반환한다. 기존 화면이 단계 이름별 역할을 하드코딩한다면 새 이름의 역할 배지는 별도 프런트 연결이 필요하다.

사용자가 `needs_review`인 `manual_review` 항목 한 개의 확인 방법을 요청하면 `POST /api/checks/{check_id}/items/{rule_id}/guidance`를 호출한다(요청 본문 없음). 응답은 `{rule_id,guidance:{text,source,model,citation_verified,elapsed_ms}}`이며 `source`는 `llm|fallback`이다. 기존 검수 응답의 판정·항목은 바뀌지 않는다. 없는 검수·항목은 404, 자동 판정 항목이나 버전 불일치는 409다. 임시 DB와 로컬 모델로 받은 실제 합성 응답 예시는 [API 계약 문서](../API_CONTRACT.md#항목별-ai-확인-안내-요청-시-생성)에 있다.

아래는 임시 DB의 **합성 승인 공고**와 LLM off 상태에서 실제 POST 응답을 받은 추가 필드 발췌다.

```json
{"overall_status":"missing","steps":[{"name":"공고 선택","status":"done","detail":"검토 완료된 공고의 승인 규칙을 사용했습니다."},{"name":"서류 추출","status":"skipped","detail":"연결된 서류가 없습니다."},{"name":"규칙 판정","status":"done","detail":"승인 규칙 2개를 계산했습니다."},{"name":"승인 규칙 근거 조회","role":"규칙","status":"done","detail":"[규칙] 승인 규칙의 원문 근거 2건을 조회했습니다."},{"name":"설명 생성·검증","status":"fallback","detail":"규칙 기반 설명을 사용했습니다."},{"name":"우선순위 계산","status":"done","detail":"보완 항목 2건을 판정 결과로 정렬했습니다."}],"evidence":[{"quote":"① 응시확인서","page":1,"notice_id":"synthetic-check-response","rule_id":"synthetic-proof"},{"quote":"② 별도 확인","page":2,"notice_id":"synthetic-check-response","rule_id":"synthetic-manual"}],"explanation":{"text":"응시확인서: 누락 · 공고문 1쪽 ①","source":"fallback","citation_verified":false,"model":""},"priority":[{"rule_id":"synthetic-proof","level":"missing","reason":"필수 자료 누락: 자료를 먼저 연결해 주세요."},{"rule_id":"synthetic-manual","level":"manual_review","reason":"자동 확인이 어려운 항목을 사람이 확인해 주세요."}]}
```

```json
{"check_id":"d65f3387-e6f4-46c2-bc41-8204afeb01e5","overall_status":"missing","can_mark_ready":false,"items":[{"rule_id":"exam-date","status":"missing"},{"rule_id":"exam-name","status":"missing"},{"rule_id":"residence-month","status":"missing"}]}
```

`personal_exam_bad.pdf`와 `residence_previous_month.pdf`를 각각 업로드·확인·연결하고 재검수한 실제 응답은 `overall_status:"mismatch"`였다. `exam-date`의 `compared_values`는 `{"cutoff":"2026-01-01","actual":"2025-12-31"}`, 공고 근거는 `synthetic_personal_notice.pdf` 1쪽, 문서 근거는 `personal_exam_bad.pdf` 1쪽이었다. 사업자 `business_mismatch.pdf`의 `registration-number` 비교는 `{"expected":"123-45-67890","actual":"999-88-77777"}`로 `mismatch`였다.

교체 파일을 동일 문서 유형으로 새로 업로드·확인하고 같은 신청에 연결하면 이전 문서는 `active:false`, 새 문서는 `revision:2`가 된다. `personal_exam_good.pdf`와 `residence_good.pdf`로 바꾸고 재검수한 실제 응답 발췌:

```json
{"check_id":"a7e867a9-7783-4b86-a7a4-25bfbbe4436d","previous_check_id":"8abd8408-f454-4742-ada3-ef57002a0153","overall_status":"ok","can_mark_ready":true,"items":[{"rule_id":"exam-date","status":"ok","resolved":true},{"rule_id":"exam-name","status":"ok","resolved":true},{"rule_id":"residence-month","status":"ok","resolved":true}]}
```

합성 사업자도 `business_good.pdf`로 교체 후 `overall_status:"ok"`, `can_mark_ready:true`였다. `ok`는 **합성 승인 규칙의 확인 항목**에 한정되며 공식 자격 확정이나 실제 접수 완료가 아니다. 연결 후에도 이전 검사 결과의 `latest_check_id`가 남아 있으므로 새 결과를 보여주려면 `/checks`를 다시 호출한다.

누락·불일치 뒤 `GET /api/notifications?profile_id={id}`를 조회한다. 실제 불일치 알림 발췌:

```json
{"items":[{"notification_id":"d5975a6a-148c-490e-b65e-0fab1b528144","kind":"recheck_needed","message":"불일치 또는 확인 필요 항목 3건을 검토하고 다시 검사해주세요.","read_at":null,"resolved_at":null}]}
```

정상 재검수 후 기본 알림 목록에서는 해결 항목이 사라진다. `include_resolved=true`로 조회하면 같은 알림의 `resolved_at`이 채워진 것을 확인할 수 있다. 읽음 표시는 `PATCH /api/notifications/{notification_id}`에 `{"profile_id":"...","read":true}`를 보낸다. 화면 진입과 실행 중 약 60초마다 `POST /api/notifications/refresh`에 `{"profile_id":"..."}`를 보내 새 후보·마감 알림을 갱신한다. 현재 실제·합성 공고는 모두 마감이라 이번 실서버에서는 `deadline` 알림이 생기지 않는다.

## 오류 응답과 화면 표시

사용자 흐름에서 없는 작업 ID의 실제 응답은 404 `{"detail":"작업을 찾지 못했습니다."}`, 이미 내용을 확인한 문서의 재확인은 409 `{"detail":"이미 내용을 확인했습니다. 변경할 자료를 다시 올려주세요."}`였다. 확인 전 프로필의 검수는 409 `{"detail":"프로필 정보를 확인한 뒤 검수해주세요."}`이며 검사를 저장하지 않는다. 잘못된 본문은 변경 후 422 `{"detail":"입력값을 확인해주세요."}`, `/content` 필드 집합 부족은 422 `{"detail":"문서의 확인 필드를 모두 입력해주세요."}`를 반환한다. 413·415의 `detail`도 한국어다.

화면은 `detail`이 문자열인 경우에만 그대로 표시한다. 알 수 없는 경로의 기본 404나 관리자 규칙 차단의 객체형 `detail.review_blockers`를 사용자 화면에 그대로 출력하지 않는다. 작업 응답의 `state:"failed"`는 HTTP 오류와 별개이므로 `error.message`와 `error.next_action`을 보여준다. `needs_review`는 읽지 못했거나 확인이 필요한 검수 항목이지 업로드 실패가 아니다.

## 바로 쓸 합성 파일

모든 파일은 `data/synthetic/uploads/`에 있으며 `manifest.json`의 `purpose=application`을 사용한다. 개인 검수: `personal_exam_bad.pdf` → `personal_exam_good.pdf` (`exam_proof`), `residence_previous_month.pdf` → `residence_good.pdf` (`residence_record`); 추가 유형 `receipt.pdf` (`exam_receipt`), 모호한 날짜 `personal_exam_ambiguous.pdf`, 선택적 로컬 LLM 시험 `personal_exam_prose.pdf`. 사업자 검수: `business_mismatch.pdf` → `business_good.pdf` (`business_registration`); 스캔 OCR `business_scanned.pdf`, 별개 유형의 등록증명 `business_certificate.pdf`. 합성 공고 PDF는 `data/synthetic/notices/synthetic_personal_notice.pdf`와 `synthetic_business_notice.pdf`이며 `seed_demo`로 별도 DB에 등록한다. 파일 이름의 `good`은 합성 규칙 비교값에만 해당한다.

남은 연결 확인: 실제 프론트엔드의 개인·사업자 전체 흐름, OCR 모델이 없는 PC의 오류 표시, 새 PC 재현. 실제 진주·창원 공고의 팀 승인 전에는 이 두 공고로 검수 성공 화면을 만들지 않는다.
