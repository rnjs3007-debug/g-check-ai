# 화면·서버 연결 명세 v0.1

작성일 2026-09-29, 갱신일 2026-10-01. 프로필·업로드·추출값 확인·공고 목록에 더해 신청·검수·재검수·내부 알림과 로컬 관리자 규칙 후보 조회·승인 API를 구현했다. 실제 공고 두 건은 여전히 미승인이므로 검수 요청이 409로 거절된다. 프로필별 후보 비교, 관심 공고 저장, 마감/새 후보 알림 갱신도 구현했다. 실제 공고의 팀 승인과 화면 통합은 남아 있다.

## 공통 규칙

- 개발 서버 주소는 `http://127.0.0.1:8000`이다. 실행 명령은 `backend/README.md`에 기록했다.
- JSON 필드명은 아래 영문을 공통으로 사용하고 화면 문구는 한국어로 표시한다.
- 날짜는 `YYYY-MM-DD`, 시간은 시간대가 포함된 ISO 8601을 사용한다.
- 결측값은 `null` 또는 미확인 상태다. 필드가 없다고 충족으로 해석하지 않는다.
- 접수 상태는 `open`, `closed`, `scheduled`, `unknown`. 시연용 과거 공고는 `demo_only: true`로 구분한다.
- 검사 상태는 `ok`, `missing`, `mismatch`, `needs_review`와 처리 중 상태를 분리한다.
- 아래 ID·내용은 모두 구조 설명용 합성 예시다.
- 사용자 흐름의 오류 응답은 `{"detail":"한국어 안내"}` 형태다. 잘못된 요청 본문·필수 필드 누락 등의 자동 유효성 오류는 422와 `{"detail":"입력값을 확인해주세요."}`를 반환한다. 문서 내용 확인의 필드 집합 누락은 422와 `{"detail":"문서의 확인 필드를 모두 입력해주세요."}`를 반환한다. 화면은 문자열 `detail`만 사용자에게 표시하고, 관리자 규칙 차단의 구조화된 `detail.review_blockers`는 별도 관리자 화면에서 처리한다.

## 1. 프로필

신청 주체 `applicant_type`은 `individual` 또는 `business`. 개인은 사업자 필드가 필요하지 않다. 같은 사람이 개인·사업자 신청을 따로 관리할 수 있다.

```json
{
  "profile_id": "profile-demo-01",
  "applicant_type": "individual",
  "region": {"province": "경상남도", "city": "진주시"},
  "current_status": "job_seeker",
  "interests": ["취업"],
  "business": null,
  "confirmed": true
}
```

사업자 프로필의 `business`에는 `name`, `registration_number`, `address`, `opened_on`, `business_type`, `business_item`을 둔다. 문서에 없는 값은 null이다. 추출값은 사용자 확인 전 확정값으로 쓰지 않는다. 연령·고용 등 추가 공고 조건은 필요한 시점에 별도 확인한다.

## 2. 추천 후보

현재 `GET /api/notices`는 **승인됨 + 접수 중 + 시연 전용 아님** 조건을 모두 만족하는 공고만 `{"items": [...]}`로 반환한다. 확보한 두 공고는 모두 마감·미승인이므로 결과는 빈 배열이다. `GET /api/admin/notices`는 로컬 검토용으로 두 초안의 메타데이터(`notice_id`, `title`, `issuer`, `source_url`, `source_file`, `applicant_type`, `region`, `application_status`, `opens_on`, `closes_on`, `last_verified_on`, `last_verified_at`, `demo_only`, `approval_status`, `check_supported`, `rules_version`, `review_note`)를 반환한다. 확인 날짜만 기록한 현재 초안의 `last_verified_at`은 `null`이며 임의의 시간을 만들지 않는다. 이 경로에는 아직 인증이 없어 로컬 개발 외에 공개하지 않는다. 진주·창원 규칙 후보 조회와 팀 대조 후 로컬 승인 API는 구현됐으나 실제 승인 기록은 없다. 창원 후보에는 승인 차단 사유 7개가 남는다.

프로필별 추천 결과에는 `notice_id`, `title`, `application_status`, `deadline`, `last_verified_at`, `source_url`, `check_supported`, `demo_only`, `matched_conditions`, `unconfirmed_conditions`, `reason`이 필요하다. 이는 `POST /api/recommendations`의 실제 응답 항목이며 아래 8절에서 사용법을 설명한다.

지역·신청 주체 등 확인한 조건으로 후보를 안내한다. 미확인 조건은 화면에 남기고 최종 자격이나 선정 확률을 보장하지 않는다. 승인되지 않은 공고는 상세 검수 지원으로 표시하지 않는다. 조건에 맞는 현재 공고가 없으면 빈 목록이 정상이다.

## 3. 문서 추출 작업

문서 업로드는 `multipart/form-data`의 `file`, `purpose=profile|application`, 선택 `document_type`을 받는다. 사업자 추출은 `document_type=business_registration`을 지정한다. 10MB 초과는 413, 확장자/시그니처 오류는 415다. `POST /api/documents`는 202와 `document_id`, `job_id`, `state=queued`를 반환한다. 이어서 `GET /api/jobs/{job_id}`를 조회한다. `state`는 `queued`, `running`, `succeeded`, `failed`다. 성공 응답에는 `updated_at`, `pages_read`, `extraction_method`도 포함된다.

완료 결과는 `document_id`, `document_type`, `file_name`, `fields`, `evidence`, `requires_confirmation`이다. 현재 사업자 추출 `fields`는 `name`, `registration_number`, `address`, `opened_on`, `business_type`, `business_item`; 값이 없으면 `null`이다. `evidence`는 필드명별 `{file_name,page,quote}` 객체다. 실패하면 `error: {code,message,next_action}`이 나온다. 텍스트 PDF와 로컬 한국어 RapidOCR 사진·스캔 PDF 추출을 합성 자료로 검증했다. 문자층이 전혀 없는 스캔 PDF는 10쪽까지 처리하며, 초과 시 `SCAN_PDF_TOO_LONG`이다. 한 변이 렌더링 기준 5,000픽셀을 넘으면 `SCAN_PDF_TOO_LARGE`다. 텍스트·스캔 혼합 PDF의 빈 내부 쪽 OCR은 아직 지원하지 않는다. 혼합 PDF는 빈 쪽만으로 실패하지 않으며, 필요한 비교값이 추출되지 않으면 `needs_review`다. `PARTIAL_READABLE_TEXT`는 사용하지 않는다. 다른 PC에서는 `backend/README.md`의 모델 준비가 필요하다. 모델이 없으면 사진·스캔 PDF는 `OCR_UNAVAILABLE`이다. 문장형 필드는 선택적으로 로컬 Ollama를 사용한다. 실행 상태·제한은 아래 10절을 따른다.

사업자등록증 추출 결과를 화면에 보여준 뒤 사용자가 값을 고치고 확인하면 `PATCH /api/documents/{document_id}/fields`를 호출한다. `confirmed`는 반드시 `true`이고 `fields`에는 위 여섯 필드를 모두 넣는다. 읽히지 않은 값은 `null`로 남긴다. 성공 결과는 `GET /api/jobs/{job_id}`와 같은 작업 결과에 `extracted_fields`(원 추출값), `field_sources`(필드별 `extracted` 또는 `user_corrected`), `confirmed_at`이 추가되고 `requires_confirmation=false`가 된다. 사용자가 수정한 필드의 원문 근거는 제거해 수정값이 문서에서 추출된 것처럼 보이지 않게 한다. 이미 확인한 문서는 409이며, 잘못된 문서 ID는 404다. 확인은 값의 진위나 신청 자격 판정이 아니므로 `null` 필드는 추후 검수에서 확인 필요로 다뤄야 한다.

```json
{
  "fields": {
    "name": "확인한 가상상점",
    "registration_number": "123-45-67890",
    "address": null,
    "opened_on": null,
    "business_type": null,
    "business_item": null
  },
  "confirmed": true
}
```

개인 신청 등 일반 증빙은 `purpose=application`과 구체적인 `document_type`으로 올린 뒤, 화면에서 사용자가 파일 종류를 확인하면 `PATCH /api/documents/{document_id}/review`에 `{"confirmed":true,"document_type":"exam_proof"}`를 보낸다. 성공 시 `requires_confirmation=false`, `confirmation_source=user_document_type_review`, `confirmed_at`이 기록된다. 업로드한 유형과 다르면 409다. 이 확인은 **파일 종류에 대한 사용자 확인**이며 내용·자격·원본의 진위를 보증하지 않는다. 사업자등록증은 이 경로를 사용할 수 없고 위 필드 확인 경로를 사용한다. 검수의 일반 증빙 근거에는 파일 이름을 연결하되 특정 내용을 확인하지 않았으면 `page`와 `quote`는 `null`이다.

## 4. 신청·문서 연결과 검수

`POST /api/applications`에 `{"profile_id":"...","notice_id":"..."}`를 보내면 201로 `application_id`, `profile_id`, `notice_id`, `applicant_type`, `demo_only`, `documents: []`, `latest_check_id: null`, `created_at`을 받는다. 프로필·공고가 없으면 404, 신청 주체가 다르면 409다. 초안 공고로도 신청을 생성해 화면을 준비할 수 있지만 승인 전에는 검수할 수 없다. `GET /api/applications/{id}`로 현재 연결 자료와 최근 검수 ID를 조회한다.

신청 서류는 `POST /api/documents`에 `purpose=application`과 구체적인 `document_type`을 지정해 올린다. `GET /api/jobs/{job_id}`가 `succeeded`인 뒤 `PATCH /api/applications/{id}/documents`에 `{"document_id":"..."}`를 보낸다. 응답의 `documents`에는 `document_id`, `document_type`, `revision`, `active`가 있다. 같은 유형을 다시 연결하면 이전 항목은 `active=false`, 새 항목은 다음 revision이 된다. 프로필용·유형 미지정·처리 실패 문서는 연결할 수 없다. 일반 증빙이 연결됐어도 위 유형 확인 전에는 `needs_review`다. 아직 문서 소유자 인증과 중복 연결 차단은 없다.

`POST /api/applications/{id}/checks`는 승인된 공고와 같은 버전의 승인 규칙 세트 및 `confirmed=true`인 신청 프로필이 있어야 201로 동기 검수 결과를 반환한다. 규칙이 미승인이거나 프로필을 확인하지 않았으면 409다. 미확인 프로필의 409 응답은 검사·알림을 만들지 않는다. 현재 이 조건을 만족하는 실제 공고는 없다. 아래는 **합성 승인 공고를 테스트 DB에 넣어 실제 API가 돌려준 구조를 설명하는 예시**다. ID와 문장은 합성 값이며 현재 실증 공고의 판정 결과가 아니다.

```json
{
  "check_id": "check-demo-01",
  "application_id": "application-demo-01",
  "notice_id": "notice-demo-01",
  "rule_version": "v1",
  "state": "succeeded",
  "overall_status": "missing",
  "items": [
    {
      "rule_id": "rule-demo-01",
      "status": "missing",
      "message": "필수 증빙서류가 없습니다.",
      "next_action": "해당 증빙서류를 업로드해주세요.",
      "notice_evidence": {
        "file_name": "합성_공고_예시.pdf",
        "page": 2,
        "quote": "이 문장은 구조 설명을 위한 합성 예시입니다."
      },
      "document_evidence": [],
      "previous_status": null,
      "resolved": false
    }
  ],
  "previous_check_id": null,
  "comparison_basis_changed": false,
  "document_ids": [],
  "checked_at": "2026-09-30T00:00:00+00:00",
  "can_mark_ready": false
}
```

`GET /api/checks/{id}`는 저장된 결과를 돌려준다. 실제 서버 결과에서는 합성 문장·파일을 실증 공고의 원문 증거로 사용하지 않는다. `can_mark_ready`는 누락·불일치·확인 필요·미검증 항목이 남아 있으면 false다. 판독 불가 자료가 포함되면 정상으로 처리하지 않는다.

### 항목별 AI 확인 안내 (요청 시 생성)

`POST /api/checks/{check_id}/items/{rule_id}/guidance`는 저장된 검수에서 `needs_review`인 `manual_review` 항목 하나에 대해서만 안내를 생성한다. 승인된 같은 버전 규칙의 `notice_evidence.quote`·`page`와 `next_action`만 모델에 전달하며, 프로필·서류 값이나 기존 판정은 전달하지 않는다. 원문 인용·쪽·숫자 검증과 1회 재시도를 거치고, 금지된 판정·자격·제외 표현이 있거나 모델을 사용할 수 없으면 규칙 기반 안내로 대체한다. 이 호출은 검수 결과를 저장하거나 변경하지 않는다. 응답 구조는 `{rule_id,guidance:{text,source,model,citation_verified,elapsed_ms,fallback_reason}}`다. `source`는 `llm` 또는 `fallback`이며 `elapsed_ms`는 정수 밀리초다. `fallback_reason`은 LLM 성공 시 `null`, 기본 안내 시 아래 사유 중 하나다.

다음 두 응답은 **임시 DB의 합성 승인 규칙**을 사용해 TestClient로 실제 API를 호출한 예시다. 첫째는 로컬 `qwen3:1.7b` 실제 생성(HTTP 200), 둘째는 `G_CHECK_LOCAL_AI=0` Fallback(HTTP 200)이다. 시간은 해당 실행의 측정값이며 고정값이 아니다.

```json
{"rule_id":"synthetic-tax","guidance":{"text":"국세·지방세 완납증명서를 공고문 「국세·지방세 체납 중인 업체」(1쪽)와 대조해 확인해 주세요.","source":"llm","model":"qwen3:1.7b","citation_verified":true,"elapsed_ms":3244,"fallback_reason":null}}
```

```json
{"rule_id":"synthetic-tax","guidance":{"text":"공고문 1쪽과 대조해 확인해 주세요: 국세·지방세 완납증명서.","source":"fallback","model":"","citation_verified":false,"elapsed_ms":0,"fallback_reason":"disabled"}}
```

없는 검수·규칙 ID는 404, 수동 확인 대상이 아니거나 검수와 승인 규칙 버전이 다르면 409다. 프런트는 사용자가 해당 항목의 안내를 요청할 때만 이 API를 호출하고, 기존 `items[].status`와 전체 판정은 그대로 표시한다.

### 종합 보완 계획 (선택 기능)

`G_CHECK_REPAIR_PLAN=1`일 때만 `POST /api/applications/{application_id}/repair-plan`이 등록된다. 기본값 OFF에서는 404다. 요청 본문은 없으며 최신 저장 검수의 `ok`가 아닌 항목만 사용한다. 신청이 없으면 404, 검수 전이거나 현재 승인 규칙과 버전·근거가 다르면 409다. 이 호출은 검수·신청·판정을 변경하거나 계획을 DB에 저장하지 않는다.

응답은 `{source:"ai"|"rule",verified:boolean,summary:string,fallback_reason:string|null,next_step:string,steps:[{order:int,item_id:string,category:string,title:string,reason:string,action:string,documents?:[string,string],evidence:{quote:string,page:int}}]}`다. `category`는 `missing`·`mismatch`·`date`·`manual_review`이며 이 순서만 규칙이 결정한다. `documents`는 필드 불일치에서 서류 종류 표시 이름을 알 수 있을 때 `["신청 정보", "서류 종류 표시 이름"]`으로 표시한다. 이는 두 업로드 서류의 비교가 아니라 신청 정보와 서류 값의 비교다. 날짜 기준은 원래 비교값을 한국어 연·월·일로 표시한다. 사업자등록번호·계좌번호·전화번호·주민등록번호처럼 민감한 비교값은 계획의 문장이나 모델 입력에 넣지 않고 항목명만 표시한다. `evidence`의 공고 원문 인용·쪽은 저장된 규칙 결과 그대로다. 모델은 같은 분류 안의 순서와 문구만 제안하며, 항목 누락·추가, 순서 역전, 금지 결론, 근거 없는 숫자, 필수 서류명·값 누락 시 1회 재시도 후 규칙 계획으로 대체한다. AI가 수행·대행 또는 조치 완료를 주장하면 채택하지 않는다. AI `summary`는 80자 이내 한 문장이며 목록·줄바꿈은 허용하지 않는다. 이 검증은 규칙 기반 기본 문장에는 적용하지 않는다. `fallback_reason`은 AI 성공 시 `null`, 규칙 계획 시 `disabled`·`warming`·`unavailable`·`model_missing`·`timeout`·`validation_failed` 중 하나다. 문제가 없는 검수는 `steps:[]`, `source:"rule"`, `verified:false`, `fallback_reason:null`이다. 기존 검수 응답 필드는 바뀌지 않는다.

다음은 **합성 규칙을 이용한 형식 예시**이며 실제 모델 호출 결과가 아니다.

```json
{"source":"rule","verified":false,"summary":"보완할 항목을 우선순위에 따라 정리했습니다.","fallback_reason":"disabled","next_step":"서류를 교체하면 자동으로 다시 점검됩니다.","steps":[{"order":1,"item_id":"missing-proof","category":"missing","title":"응시확인서","reason":"필수 서류가 아직 연결되지 않았습니다.","action":"응시확인서를 발급받아 업로드하세요.","evidence":{"quote":"① 응시확인서를 제출한다.","page":1}}]}
```

### 검수 응답 추가 필드 (C 단계)

기존 판정 필드를 유지하면서 `steps`, `evidence`, `explanation`, `priority`를 추가했다. `steps[]`는 `{name,status,detail}`이며 상태는 `done`·`skipped`·`fallback`이다. 4단계 이름은 **승인 규칙 근거 조회**이고 `role="규칙"`을 추가로 반환한다. 이는 승인 규칙에 연결된 원문 근거의 직접 조회이며 임베딩 검색이 아니다. `evidence[]`는 항목마다 `{quote,page,notice_id,rule_id}`를 반환하고 없으면 `[]`이다. `explanation`은 우선순위 첫 항목(모두 정상이면 첫 항목)의 설명 `{text,source,citation_verified,model,fallback_reason}`이다. `fallback_reason`은 성공 시 `null`, 실패 시 `warming`·`timeout`·`unavailable`·`model_missing`·`validation_failed`·`disabled` 중 하나다. 서버 시작 시 두 로컬 모델을 백그라운드에서 준비하며 `warming` 중 요청은 즉시 규칙 기반 문장으로 응답한다. LLM이 꺼졌거나 실패하면 `source=fallback`이고 선택 전 실패에는 `model=""`을 반환한다. `priority[]`는 보완 항목만 `{rule_id,level,reason}`으로 반환하며 규칙 판정만으로 **누락 → 불일치 → 날짜 조건 → 수동 확인** 순서다. 같은 버전 재검수에서 해결된 항목은 기존 `items[].resolved=true`를 사용한다. 기존 `previous_check_id`·`previous_status` 등의 `null` 계약은 그대로다. LLM 출력은 `overall_status`, `items[].status`, `priority`를 바꾸지 않는다.

다음은 **임시 DB의 합성 승인 공고**로 `POST /api/applications/{id}/checks`를 실제 호출해 얻은 변경 전 HTTP 201 응답의 추가 필드 발췌다. 이 호출에서는 `G_CHECK_LOCAL_AI=0`이었다. 현재 응답에는 위의 `fallback_reason`이 추가되며 이 경우 값은 `"disabled"`다.

```json
{
  "overall_status": "missing",
  "items": [{"rule_id": "synthetic-proof", "status": "missing", "resolved": false}, {"rule_id": "synthetic-manual", "status": "needs_review", "resolved": false}],
  "steps": [
    {"name": "공고 선택", "status": "done", "detail": "검토 완료된 공고의 승인 규칙을 사용했습니다."},
    {"name": "서류 추출", "status": "skipped", "detail": "연결된 서류가 없습니다."},
    {"name": "규칙 판정", "status": "done", "detail": "승인 규칙 2개를 계산했습니다."},
    {"name": "승인 규칙 근거 조회", "role": "규칙", "status": "done", "detail": "[규칙] 승인 규칙의 원문 근거 2건을 조회했습니다."},
    {"name": "설명 생성·검증", "status": "fallback", "detail": "규칙 기반 설명을 사용했습니다."},
    {"name": "우선순위 계산", "status": "done", "detail": "보완 항목 2건을 판정 결과로 정렬했습니다."}
  ],
  "evidence": [{"quote": "① 응시확인서", "page": 1, "notice_id": "synthetic-check-response", "rule_id": "synthetic-proof"}, {"quote": "② 별도 확인", "page": 2, "notice_id": "synthetic-check-response", "rule_id": "synthetic-manual"}],
  "explanation": {"text": "응시확인서: 누락 · 공고문 1쪽 ①", "source": "fallback", "citation_verified": false, "model": ""},
  "priority": [{"rule_id": "synthetic-proof", "level": "missing", "reason": "필수 자료 누락: 자료를 먼저 연결해 주세요."}, {"rule_id": "synthetic-manual", "level": "manual_review", "reason": "자동 확인이 어려운 항목을 사람이 확인해 주세요."}]
}
```

## 5. 재검수·내부 알림

파일 교체 후 검수를 다시 요청하면 새 결과의 `previous_check_id`가 이전 검사를 가리킨다. 같은 규칙 버전·규칙 ID의 이전 상태는 항목별 `previous_status`, 해결 여부는 `resolved`로 표시한다. 버전이 다르면 `comparison_basis_changed=true`, `previous_status=null`, `resolved=false`이며 동일 기준으로 해결됐다고 주장하지 않는다. 실제 API에서 합성 사업자 공고의 누락 → 불일치 → 교체 후 정상과 버전 변경을 검증했다.

검수 알림은 **승인된 규칙의 검수 결과**에서 생성한다. `missing` 항목이 있으면 `missing_document`, `mismatch` 또는 `needs_review`가 있으면 `recheck_needed` 알림을 해당 신청에 하나씩 둔다. 같은 신청·종류의 재검수는 알림을 중복 생성하지 않고 최신 `check_id`와 건수만 갱신한다. 해당 문제가 해결되면 `resolved_at`을 기록하고 기본 목록에서 숨긴다. 미승인 공고의 409 응답은 알림을 생성하지 않는다. 마감(`deadline`)과 새 후보(`new_candidate`) 알림은 아래 8절의 저장·갱신 API로 생성한다.

`GET /api/notifications?profile_id={id}`는 활성 알림을 `{"items":[...]}`로 반환하며, `include_resolved=true`를 추가하면 해결된 항목도 포함한다. 없는 프로필은 404다. 항목에는 `notification_id`, `profile_id`, `application_id`, `check_id`, `kind`, `message`, `created_at`, `read_at`, `resolved_at`이 있다. `PATCH /api/notifications/{notification_id}`에 `{"profile_id":"...","read":true}`를 보내면 읽음 시각을 기록한다. 다른 프로필 ID나 없는 알림은 404다. 인증은 아직 없으므로 로컬 합성 개발 환경에서만 사용한다.

## 6. 관리자 규칙 후보와 팀 승인

하반기 창원시 공고 `changwon-2026h2-environment`는 공고문 PDF의 2026-09-28~10-12 접수기간을 바탕으로 `application_status=open`, `demo_only=false`로 등록했다. 현재 `approval_status=draft`, `check_supported=false`이며 `GET /api/admin/notices`와 규칙 후보 조회에서 볼 수 있다. `GET /api/notices`와 `mode=current` 추천은 승인된 공고만 반환하므로 이 후보는 아직 표시되지 않고, 이 공고로 만든 신청의 검수 요청은 409다. 공식 수정 공지·접수 지속 여부와 창원시 소재 직접 요건은 팀 확인 전이다.

`GET /api/admin/notices/{notice_id}/rules`는 현재 공고 승인 상태, 최초 신청 검수 대상 `rules`, `blockers`, `candidate_rule_count`, `application_rule_count`, `deferred_rule_ids`, `candidate_sha256`, `source_sha256`를 돌려준다. 진주는 기준표의 16개 ID와 공식 PDF의 쪽·인용을 대조한다. `jinju-system-application`과 `jinju-system-consent`는 공식 신청 화면의 사업 신청서·유의사항 확인서 작성 여부를 각각 사람이 확인하는 항목이며 업로드 서류로 요구하지 않는다. 창원은 기준표 42개 중 공고 PDF 근거 36개를 대조했다. 최초 신청 검수 대상은 35개이며 지원금 신청 단계 6개와 참고용 지원대상 수 1개는 `deferred_rule_ids`로 분리한다. 지역 조건의 별도 안내 출처와 신청 양식 HWP 6개 서식의 실제 인쇄 쪽을 확인하지 못해 창원 `blockers` 7개가 남는다. 진주 후보의 문서 연결 `manual_review`는 관련 문서가 없으면 `missing`, 있어도 원문 조건을 사람이 확인할 때까지 `needs_review`다. 문서 유형을 확인한 사실만으로 `ok`가 되지 않는다.

`source_sha256`은 진주의 경우 공고 PDF 단일 파일 해시다. 창원은 공고 PDF와 신청 양식 HWP의 파일명·바이트를 정렬해 결합한 해시이므로 두 원본 중 하나가 바뀌어도 기존 검토 기록을 재사용하지 못한다. 창원은 `blockers`가 남아 있는 동안 승인 API가 409를 반환한다.

`POST /api/admin/notices/{notice_id}/approve`는 인증이 없는 **로컬 관리자용**이므로 `G_CHECK_ENABLE_LOCAL_APPROVAL=1`일 때만 쓴다. 접수 상태나 `demo_only` 값은 승인 자체를 막지 않는다. 요청에는 두 팀원이 실제로 검토한 뒤 `reviewers: ["아름", "지현"]`, 미래가 아닌 `reviewed_on`, 10자 이상의 `review_note`, 후보 조회 응답과 일치하는 두 SHA-256 값을 보낸다. 후보·원문 변경, 출처·쪽·인용 불일치, 남은 차단 사유와 중복 승인은 409다. 하반기 창원 `changwon-region`만 검토 메모에 “직접 지역 요건은 확인되지 않았으므로 자동 적격 판정에 사용하지 않는다”를 명시하면 `unresolved_source`를 비차단 경고로 옮긴다. 다른 미확인 출처는 계속 차단한다.

승인 결과는 로컬 SQLite의 `rule_sets`와 공고 상태에 저장되고 원래 `application_status`·`demo_only` 값은 유지된다. 경고가 있으면 응답과 승인 기록의 `review_warnings`에 보존하며, 이후 검수에서도 승인 당시의 검토 메모로 같은 출처 조건을 다시 확인한다. 접수 중·비시연 공고는 승인 후 현재 목록 후보가 된다. 다른 PC로 공유할 때는 실제 팀 검토 기록 JSON을 입력받아 동일 승인 API 검증을 거치는 `backend.scripts.seed_approved`로 새 DB를 만든다. 예시 파일은 유효한 승인 기록이 아니므로 실제 검토 값과 조회 당시 해시로 채워야 한다. 실제 공고 승인 호출은 아직 하지 않았다.

## 7. 최소 API 제안

| 기능 | 제안 경로 | 결과 |
|---|---|---|
| 프로필 저장·조회·수정 ✅ | `POST /api/profiles`, `GET/PATCH /api/profiles/{id}` | 로컬 SQLite 프로필 |
| 문서 업로드 ✅ | `POST /api/documents` | document_id·job_id·state |
| 작업 진행 조회 ✅ | `GET /api/jobs/{id}` | 처리 상태와 완료 결과 |
| 추출값 수정·확인 ✅ | `PATCH /api/documents/{id}/fields` | 사업자등록증 사용자 확인값·수정 출처 |
| 일반 증빙 유형 확인 ✅ | `PATCH /api/documents/{id}/review` | 신청용 일반 문서의 유형을 사용자 확인. 내용의 진위 확인은 아님 |
| 상태 확인 ✅ | `GET /api/health` | 서버 상태 |
| 승인된 현재 공고 조회 ✅ | `GET /api/notices` | 승인·접수 중·비시연 공고 목록. 현재 빈 배열 |
| 로컬 관리자 공고 초안 조회 ✅ | `GET /api/admin/notices` | 미승인·마감 공고 메타데이터 2건 |
| 프로필별 후보 비교 ✅ | `POST /api/recommendations` | 추천 이유·미확인 조건·현재/과거 시연 모드 |
| 신청 생성·조회 ✅ | `POST /api/applications`, `GET /api/applications/{id}` | 신청 ID·연결 자료·최근 검수 ID |
| 검수·결과 조회 ✅ | `POST /api/applications/{id}/checks`, `GET /api/checks/{id}` | 동기 검수 결과. 실제 공고는 미승인으로 409 |
| 자료 연결·교체 ✅ | `PATCH /api/applications/{id}/documents` | 연결 자료·revision·active. 이후 새 검수 요청 |
| 검수 알림 조회·읽음 ✅ | `GET /api/notifications?profile_id={id}`, `PATCH /api/notifications/{id}` | 누락·불일치/확인 필요 알림, 중복 억제, 해결 표시. 마감·새 후보 알림은 별도 refresh로 갱신 |
| 로컬 관리자 규칙 후보·승인 ✅ | `GET /api/admin/notices/{id}/rules`, `POST /api/admin/notices/{id}/approve` | 진주 16개·창원 42개 기준표 후보와 출처·누락 확인, 두 팀원 검토 기록과 해시 확인 후 SQLite 승인. 실제 승인 전이며 창원에는 차단 사유 7개가 남음 |

✅ 표시가 없는 행은 제안이고 호출하면 404다. ✅ 검수 API도 실증 공고 승인 전에는 409다. UI 작업에 합성 예시를 사용할 때 개발용임을 구분하고 통합 때 실제 API 응답으로 교체한다. API가 바뀌면 상대 작업 전에 이 문서를 갱신한다.


## 8. 후보 비교와 관심 공고 및 알림 갱신

`POST /api/recommendations`에 `{"profile_id":"...","mode":"current"}`를 보낸다. 응답은 `items`, `mode`, 한국 날짜 `as_of`, `requires_profile_confirmation`이다. 프로필이 미확인이면 빈 목록이다. 신청 유형과 명시된 지역이 다르면 제외하고 관심사 일치 수로 정렬한다. 관심사가 다르다는 이유만으로 자격 부적합으로 판단하지 않는다. 각 후보의 `eligibility_confirmed`는 항상 false이며 미확인 조건을 함께 표시한다. `mode:"demo"`는 **승인된 마감 시연 공고만** 반환한다. 실제 두 공고는 아직 미승인이므로 기본 DB에서 두 모드 모두 빈 목록이 정상이다. 12절의 선택적 합성 시드를 실행한 별도 DB에서는 `mode=demo`에만 합성 공고가 나타난다.

후보에는 기존 필드를 유지하면서 `rule_document_types: string[]`를 추가한다. 승인된 같은 버전의 `rule_sets.rules`에서 `document_type`이 있는 값만 중복 제거해 문자열 순으로 반환한다. 이는 **규칙이 참조하는 문서 종류**이며 모두 필수라는 뜻이 아니다. 승인·버전 일치 규칙이 없으면 빈 배열이다. 공고 원본에 값이 있을 때만 `applicant_type`, `region`, `opens_on`, `closes_on`도 반환한다. 형식 예시(합성 값, 실제 응답 아님): `{"notice_id":"synthetic-example","rule_document_types":["exam_proof","residence_record"],"applicant_type":"individual","region":{"province":"경상남도","city":"진주시"},"opens_on":"2026-09-01","closes_on":"2026-10-02"}`. 시행 기간은 별도 데이터가 없어 제공하지 않는다.

접수 상태 `open`이어도 종료일이 한국 기준 오늘보다 과거면 제외한다. 시작일 전·잘못된 날짜도 현재 추천에서 제외한다. 공식 조기마감 상태 `closed`는 예정 종료일보다 우선한다. 이 처리는 외부 사이트를 자동 갱신하는 수집 기능이 아니다.

`PATCH /api/profiles/{profile_id}/saved-notices/{notice_id}`에 `{"saved":true}`로 관심 공고를 저장하고 false로 해제한다. 중복 저장은 한 건으로 유지된다. 미승인 공고 저장은 409다. `GET /api/profiles/{profile_id}/saved-notices`로 저장 목록을 조회한다.

`POST /api/notifications/refresh`에 `{"profile_id":"..."}`를 보내면 현재 활성 알림을 반환한다. 화면 진입과 앱이 켜져 있는 동안 약 60초마다 호출한다. 프로필 저장·수정과 관심 공고 저장·해제 시에도 갱신한다. 앱 종료 후 동작하는 스케줄러는 없다.

- `new_candidate`: 확인한 프로필과 맞는 승인·접수 중·비시연 공고를 처음 발견하면 생성. 외부 사이트 신규 게시 시각을 감시했다는 의미가 아니다.
- `deadline`: 저장한 승인·접수 중·비시연 공고의 예정 마감일까지 0~3일이면 생성. 마감일 당일도 포함한다.
- 판정 시점은 서버의 **한국 날짜**다. 예를 들어 예정 마감일이 10월 4일이면 9월 30일(D-4)에는 없고, 10월 1일(D-3)부터 10월 4일(D-day)까지 `refresh` 호출 시 활성화된다. 정확히 자정에 발송하는 예약 작업은 없다. `created_at`은 조건이 참인 상태에서 **처음 refresh가 실행된 실제 시각**이며, 예정 발송 시각이 아니다. 화면에는 `deadline`과 `message`를 표시하고, 앱 진입 시/약 60초마다 refresh 결과의 `kind=deadline`을 확인한다. 앱이 닫혀 있으면 사전 알림을 따로 보내지 않는다.
- 같은 프로필·공고·알림 종류는 ID를 유지하고 중복 생성하지 않는다. 마감·승인 철회·후보 제외·저장 해제로 해당 조건이 사라지면 해결 처리한다. 읽음 상태는 반복 갱신에서 유지하되 해결 후 다시 발생하거나 마감일이 바뀌면 읽지 않음으로 되돌린다.
- 두 종류는 `notice_id`, `deadline`이 있고 `application_id`와 `check_id`는 null이다. 기존 검수 알림 두 종류의 구조는 그대로다.

## 9. 개인 증빙 내용 확인과 신청 비교값

완료된 업로드 응답의 `fields`는 다음과 같다. 값을 읽지 못하면 null이다. `field_issues`의 `invalid_format`, `conflicting_values`, `ai_evidence_rejected`는 원문을 다시 확인하라는 뜻이다.

| document_type | fields |
|---|---|
| `exam_proof` | `applicant_name`, `exam_name`, `exam_date` |
| `exam_receipt` | `applicant_name`, `exam_name`, `paid_amount` |
| `residence_record`, `health_insurance_record` | `issued_on` |
| `bank_account_copy` | `account_holder` |
| `business_certificate` | 등록증의 여섯 필드와 `issued_on`; 등록증과 다른 문서 유형 |

`PATCH /api/documents/{id}/content`는 위 신청 증빙의 필드를 사용자가 확인하는 API다. 해당 유형의 **모든 필드**와 `confirmed:true`를 보낸다. 필드 부족·추가, 존재하지 않는 날짜는 422다. 날짜는 `YYYY-MM-DD`, 금액은 쉼표·원 표시 없는 숫자 문자열이다. 모르는 값은 null로 남긴다. 사업자등록증은 기존 `/fields`를 사용한다.

```json
{"fields":{"applicant_name":"가상신청자","exam_name":"합성시험","exam_date":"2026-01-01"},"confirmed":true}
```

성공하면 `fields_confirmed=true`, `requires_confirmation=false`, `confirmation_source=user_field_review`가 된다. 수정값은 `field_sources=user_corrected`이고 해당 원문 근거를 제거한다. `/review`로 **문서 종류만** 확인한 경우 `fields_confirmed=false`이므로 이름·날짜 비교는 `needs_review`다. 유형 확인 뒤 내용 확인은 가능하다. 내용 확인 뒤 재수정은 새 파일을 올려 교체한다.

신청자 이름·신청 예정일은 필요한 신청에서만 `PATCH /api/applications/{id}/facts`로 확인한다. 개인 프로필 가입 단계에서는 요구하지 않는다.

```json
{"applicant_name":"가상신청자","application_date":"2026-09-30","confirmed":true}
```

`application_date`는 사용자가 확인한 신청일로서 공식 접수 완료일을 증명하지 않는다. null을 허용하고, 값이 없으면 관련 판정은 확인 필요다. 이름은 `field_match`, 응시 기준일은 `date_on_or_after`, 신청월 발급 조건은 `date_same_month` 규칙으로 계산할 수 있다. 월 비교는 연도도 비교하며 신청일 뒤의 발급일은 불일치다. 실제 진주 후보의 응시일 한 항목과 초본·건강보험 문서의 발급월 두 항목은 날짜 비교로 연결했지만 팀 승인 전이며 주소 이력·전체 조회 내역·실제 응시 여부는 별도 사람 확인이다. 창원 후보도 아직 승인 전이다.

## 10. 로컬 AI 후보 추출

`GET /api/ai/status`는 기존 `enabled`, `model`, 루프백 `endpoint`에 더해 `state`(`warming`·`ready`·`unavailable`·`disabled`), `embedding_model`, `loaded`를 반환한다. `loaded`는 Ollama `/api/ps`에서 설명·임베딩 두 모델의 적재를 확인한 `true`/`false`이며 조회할 수 없으면 `null`이다. 서버 시작 시 `G_CHECK_LOCAL_AI=1`이면 백그라운드 스레드가 `qwen3:1.7b`와 `bge-m3`를 순서대로 준비한다. 준비 실패에도 서버는 시작된다. Ollama 모델 요청에는 `keep_alive: "30m"`를 사용한다. 설명 요청 제한 시간은 `G_CHECK_EXPLAIN_TIMEOUT_SECONDS`로 변경할 수 있고 기본 20초다(기존 `G_CHECK_EXPLANATION_TIMEOUT_SECONDS`도 별칭으로 허용). 정형 라벨 추출에서 빠진 지원 필드만 로컬 모델로 보완하고 충돌·형식 오류로 표시된 필드는 AI가 임의로 덮어쓰지 않는다.

작업 결과 `extraction_sources`는 필드별 `label_parser` 또는 `local_llm`이다. `ai.state`는 `disabled`, `not_needed`, `succeeded`, `unavailable_or_invalid`다. 모델 연결 실패·시간초과가 나도 읽은 텍스트와 정형 후보를 보존하고 확인 필요로 둔다. 모델이 반환한 페이지·원문 인용·값이 실제 문서에 없으면 채택하지 않는다. 이는 의미 정확도나 진위의 보장이 아니므로 모든 후보값은 사용자 확인이 필요하다. 앞 4,000자만 분석했으면 `ai.input_truncated=true`다.

## 11. 화면 연결용 자료

`data/synthetic/uploads/manifest.json`의 11개 PDF는 모두 합성 자료다. `purpose`와 `document_type`을 그대로 사용하고, 파일의 good/bad 이름을 실제 공고의 전체 적합 판정으로 표시하지 않는다. `business_scanned.pdf`는 문자층이 없는 로컬 OCR 시험용이다. 설명과 예상 결과는 `data/synthetic/uploads/README.md`를 따른다.

## 12. 선택적 합성 시연 공고

`data/synthetic/notices/`에는 개인·사업자용 **가상 공고 PDF**가 한 건씩 있다. 실제 공고 승인에 앞서 화면과 API를 연결할 때 `backend.scripts.seed_demo`를 실행하면 별도 로컬 DB에 두 공고와 PDF 문장에 근거한 합성 규칙이 들어간다. 명령과 예상 검수 사례는 [합성 공고 안내](../data/synthetic/notices/README.md)에 있다. 시드 실행은 실제 진주·창원 공고의 승인 상태를 바꾸지 않는다. 두 제목은 `[합성 시연]`으로 시작하고 `demo_only=true`, `application_status=closed`이므로 현재 공고 목록과 `mode=current`에는 나오지 않는다. 별도 DB와 `mode=demo`에서만 연결 시험에 사용한다.

## 13. L2 슬림: 합성 공고 PDF 후보와 미승인 초안 저장

서버 시작 전에 `G_CHECK_NOTICE_DRAFT=1`을 지정했을 때만 아래 세 라우트가 등록된다. 기본 OFF에서는 세 경로 모두 404이며 `notice_drafts` 테이블도 생성하지 않는다. 로컬 AI를 사용하려면 `G_CHECK_LOCAL_AI=1`도 지정한다. 서버 실행 전 `G_CHECK_DATABASE_PATH`를 별도 **합성 시연 DB**로 지정해야 원본 DB를 사용하지 않는다. 업로드 PDF는 원래 파일명 대신 UUID 파일명으로 `runtime/l2-uploads/`에 저장되며 SHA-256은 같은 DB의 `notice_drafts` 테이블에 보관된다. 선택·저장 API는 승인과 무관하며 사용자 추천 노출이나 검수 규칙을 만들지 않는다. 관리자 인증·선택 UI는 아직 없으므로 로컬 합성 시연 전용이다.

| 메서드·경로 | 요청 | 응답·오류 |
| --- | --- | --- |
| `POST /api/admin/notice-drafts` | `multipart/form-data`: `file` PDF, `title` 문자열 | `201` 아래 JSON. PDF 외 파일·잘못된 PDF·10MB 초과·20쪽 초과는 `400`. |
| `GET /api/admin/notice-drafts/{draft_id}` | 없음 | 저장된 미리보기 JSON. 저장 뒤에는 `saved_notice_id`, `selections`가 추가되고 두 마지막 단계가 `done`. ID가 없으면 `404`. |
| `POST /api/admin/notice-drafts/{draft_id}/save` | `{"selections":[{"candidate_id":"c1","document_type":"business_registration"}]}` | 검증 통과 후보만 미승인 초안으로 저장해 `201` 아래 저장 응답. 빈 목록·검증 실패 후보·지원 외 유형·중복 후보는 `400`, 없는 초안은 `404`, 이미 저장된 초안은 `409`. |

아래는 **합성 PDF와 모킹한 로컬 AI로 검증한 형식 예시**이며 실제 공고나 운영 모델 출력이 아니다.

```json
{
  "draft_id": "00000000-0000-4000-8000-000000000001",
  "title": "[합성] 시험 공고",
  "status": "candidates_ready",
  "candidates": [{
    "candidate_id": "c1",
    "suggested_document_type": "business_registration",
    "page": 1,
    "quote": "사업자등록증을 제출한다.",
    "validation_status": "verified",
    "validation_reason": ""
  }],
  "steps": [
    {"name":"공고 업로드","role":"사람","status":"done","detail":"PDF 접수 (synthetic.pdf)"},
    {"name":"텍스트 추출","role":"도구","status":"done","detail":"1쪽"},
    {"name":"후보 제안","role":"AI(LLM)","status":"done","detail":"제안 1건 → 중복 제거 0건 → 최종 후보 1건"},
    {"name":"인용 검증","role":"검증","status":"done","detail":"검증 통과 1건/실패 0건 (서류명 없음 0건, 지시문 0건) → 최종 통과 1건/실패 0건 (서류명 없음 0건, 지시문 0건)"},
    {"name":"재시도","role":"AI(LLM)","status":"skipped","detail":"인용 실패 없음"},
    {"name":"담당자 선택","role":"사람","status":"waiting","detail":"담당자 선택 기능은 다음 단계입니다."},
    {"name":"초안 저장","role":"규칙","status":"waiting","detail":"초안 저장 기능은 다음 단계입니다."}
  ]
}
```

`status`는 `candidates_ready`, `ai_unavailable`, `no_text` 중 하나다. AI가 꺼져 있거나 실패하면 후보는 빈 배열이고 후보 제안 단계는 `failed`다. 텍스트가 전혀 없는 PDF는 `no_text`다. 인용은 해당 쪽 텍스트와 공백·줄바꿈만 정리해 비교한다. 실패 후보가 있으면 한 번만 재시도하고, 여전히 일치하지 않으면 후보의 `validation_status=failed`와 `validation_reason`을 유지한다. 허용된 문서 종류는 `business_registration`, `business_certificate`, `exam_proof`, `exam_receipt`, `residence_record`, `health_insurance_record`, `bank_account_copy`이며 그 밖의 AI 제안은 `null`로 정규화한다. AI 제안은 규칙·승인이 아니다.

추가 교차 확인은 AI가 제안한 서류 종류의 이름이 **해당 후보의 인용문 안에** 있는지 검사한다(인용문의 공백·줄바꿈만 정리). 없으면 `validation_reason="인용문에 해당 서류 이름이 없음"`으로 재시도한다. 사업자등록증과 사업자등록증명은 띄어쓰기 변형을 허용하면서도 서로 구분한다. 인용에 명령형 지시문이 섞이면 `validation_reason="지시문 형태의 문구(프롬프트 인젝션 의심)"`으로 재시도하고, 남으면 실패로 둔다. 같은 서류 종류·인용 조합은 하나로 줄인다. 단계 로그는 `제안 N건 → 중복 제거 M건 → 최종 후보 K건`, 최초 검증 통과·실패, 재시도 후 최종 통과·실패를 구분한다. 최종 통과+실패는 `candidates` 길이와 같다. **`verified`는 원문 인용과 인용문 안 서류명 키워드 확인일 뿐 서류 필요성의 의미 판단이나 승인 결과가 아니다.** 실제 qwen3:1.7b 합성 시험에서는 표제 문장을 근거로 한 중복 후보가 여전히 나와 담당자 확인이 필요했다.

저장 시 담당자는 고정 7종 안에서 AI 제안과 다른 `document_type`을 선택할 수 있다. 저장 응답의 `selections`는 `candidate_id`, `ai_suggested_type`, `selected_type`, `changed_by_human`을 포함한다. 선택은 `notice_drafts`에도 남고 `notices`에는 새 `synthetic-upload-…` ID, `approval_status=draft`, `check_supported=false`, `demo_only=true`, `applicant_type=null`, `application_status=closed`로 등록된다. `rule_sets`에는 넣지 않는다. 같은 초안의 재저장은 선택 결과를 덮어쓰지 않기 위해 `409`다. 기존 합성 PDF 저장 호출의 응답 형식에 새 단계 로그 표기를 적용한 예시는 다음과 같다.

하나의 저장 요청에서 같은 `document_type`을 두 후보에 선택하면 `400`으로 전체 저장을 거부한다. 서로 다른 후보 ID라도 같은 점검 문서 종류의 중복 초안을 만들지 않는다.

```json
{
  "notice_id": "synthetic-upload-0eac32b5-e907-439d-b230-670d0c3b4f85",
  "approval_status": "draft",
  "check_supported": false,
  "demo_only": true,
  "selections": [{"candidate_id":"c2","ai_suggested_type":"exam_proof","selected_type":"exam_proof","changed_by_human":false}],
  "steps": [
    {"name":"공고 업로드","role":"사람","status":"done","detail":"PDF 접수 (synthetic_personal_notice.pdf)"},
    {"name":"텍스트 추출","role":"도구","status":"done","detail":"1쪽"},
    {"name":"후보 제안","role":"AI(LLM)","status":"done","detail":"제안 5건 → 중복 제거 1건 → 최종 후보 4건"},
    {"name":"인용 검증","role":"검증","status":"done","detail":"검증 통과 3건/실패 2건 (서류명 없음 2건, 지시문 0건) → 재시도 후 통과 4건/실패 0건 (서류명 없음 0건, 지시문 0건)"},
    {"name":"재시도","role":"AI(LLM)","status":"done","detail":"1회 재시도, 최종 후보 4건 중 실패 0건"},
    {"name":"담당자 선택","role":"사람","status":"done","detail":"서류 종류 1건 선택"},
    {"name":"초안 저장","role":"규칙","status":"done","detail":"미승인 초안으로 저장"}
  ]
}
```

## 14. 신청별 AI 질의응답 (선택 기능)

서버 시작 전에 `G_CHECK_ASK=1`을 설정한 경우에만 `POST /api/applications/{application_id}/ask`가 등록된다. 기본 OFF에서는 경로가 없어서 404다. 요청 본문은 `{"question":"응시확인서 누락은 어떻게 보완하나요?"}`이며 질문은 공백 제거 후 1~200자다(초과하면 422). 신청이 없으면 404, 최신 검수가 없거나 현재 승인 규칙과 버전이 다르면 409다. 이 API는 DB를 읽기 전용으로 열며 검수 판정이나 저장 데이터를 바꾸지 않는다.

응답 형식은 다음과 같다. 이 예시는 **모킹한 모델과 합성 검수 데이터로 시험한 형식 예시**다.

```json
{
  "source": "ai",
  "verified": true,
  "fallback_reason": null,
  "scope": "in_scope",
  "answer": "응시확인서가 없습니다. 제출 서류를 확인하세요.",
  "citations": [{"item_id":"missing-proof","title":"응시확인서","page":1}],
  "suggested_questions": [],
  "steps": [
    {"order":1,"kind":"verify","name":"AI 시도 검증","summary":"검증 통과","stage":"router","attempt":1,"reason_code":""},
    {"order":2,"kind":"ai","name":"도구 선택","summary":"허용 도구를 검증했습니다."},
    {"order":3,"kind":"tool","name":"get_item_detail","summary":"읽기 전용 결과를 조회했습니다."},
    {"order":4,"kind":"verify","name":"AI 시도 검증","summary":"검증 통과","stage":"answer","attempt":1,"reason_code":""},
    {"order":5,"kind":"ai","name":"답변 생성","summary":"도구 결과로 답변을 작성했습니다."},
    {"order":6,"kind":"verify","name":"답변 검증","summary":"근거·수치·표현을 검증했습니다."}
  ]
}
```

허용된 도구는 `get_check_summary`, `get_item_detail(item_id)`, `get_repair_plan`, `get_previous_result(item_id)` 네 가지이며 최대 3개만 선택한다. 이유·우선순위·재검사처럼 뜻이 명확한 질문은 코드가 읽기 전용 도구를 선택하고, 나머지 질문은 모델 출력을 허용 목록과 실제 검수 항목 ID로 검증한 후 필요하면 한 번 재시도한다. 답변 모델은 도구 결과만 받으며 항목 인용·숫자·날짜·금지된 자격/선정 결론·완료 주장·민감값을 검사한다. 답변 검증 실패 시 한 번 재시도한 뒤 규칙 문장으로 대체한다. `source`는 `ai|rule`, `verified`는 AI 답변 검증 통과 여부, `scope`는 `in_scope|out_of_scope`다. 범위 밖 질문과 지시문 형태 질문은 LLM을 호출하지 않고 고정 거절 문구를 반환한다. `fallback_reason`은 성공 시 null이며 대체 시 `out_of_scope`, `disabled`, `router_invalid`, `timeout`, `unavailable`, `answer_invalid`, `budget_exceeded`, `no_unresolved_items` 중 하나다. `G_CHECK_LOCAL_AI=0` 또는 Ollama 불가여도 규칙 답변을 반환한다. 기본 모델은 `qwen3:1.7b`이고 `G_CHECK_ASK_MODEL`로만 이 기능의 모델을 덮어쓸 수 있다.

라우터·답변 검증을 시도한 `steps` 항목에는 기존 `order`, `kind`, `name`, `summary` 외에 `stage`(`router|answer`), `attempt`(1 또는 2), `reason_code`, 단계별 `elapsed_ms`를 추가한다. 통과 시 `reason_code`는 빈 문자열이고 실패 시 `format_error`, `invalid_tool`, `invalid_args`, `item_out_of_scope`, `ungrounded_number_or_date`, `ungrounded_document`, `forbidden_conclusion`, `completed_claim`, `timeout`, `unavailable`, `budget_exceeded` 중 해당 코드를 쓴다. 원문 입력값이나 모델 원문은 이 진단 항목에 포함하지 않는다. 모델에는 실제 항목 ID 대신 1부터 시작하는 항목 번호를 제공하고 코드가 검증된 번호만 ID로 변환한다. 전체 요청은 12초 예산을 적용하며 초과 시 규칙 답변으로 대체한다. 검증을 통과한 답변만 `source=ai`, `verified=true`로 표시한다. 범위 밖 응답에만 `suggested_questions` 최대 3개를 제공하며 범위 안에서는 빈 배열이다. 규칙 대체 답변은 최신 검수의 미해결 항목을 우선순위대로 사용하고, 질문이 이유·우선순위·재검사 중 무엇을 묻는지에 따라 문장을 고른다.
