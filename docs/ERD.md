# G-Check 데이터 모델·ERD

- 버전: 0.2, 2026-10-01
- 기준: [요구사항 명세](REQUIREMENTS.md), [API 계약](API_CONTRACT.md)
- 이 문서는 **MVP 목표 논리 모델**이다. 실제 SQLite에 아직 생성되지 않은 테이블을 구현 완료로 보지 않는다.

## 1. 현재 물리 구조

현재 `backend/app/main.py`의 `_db()`가 생성하는 테이블은 아래 **8개**다. 신청·문서 연결·검사·알림 결과는 JSON으로 저장한다. 외래 키, 사용자 계정, 세분화한 문서·규칙·검사 항목 테이블은 아직 없다.

| 테이블 | 컬럼 | 저장 내용 |
|---|---|---|
| `profiles` | `id TEXT PK`, `payload TEXT`, `updated_at TEXT` | 개인/사업자 입력 전체를 JSON으로 저장 |
| `jobs` | `id TEXT PK`, `state TEXT`, `payload TEXT`, `updated_at TEXT` | 문서 추출 상태·결과·수정값을 JSON으로 저장 |
| `notices` | `id TEXT PK`, `payload TEXT`, `updated_at TEXT` | 공개 공고의 미승인 메타데이터를 JSON으로 저장. `data/public/notice_candidates.json`에서 최초 시드 |
| `rule_sets` | `notice_id TEXT PK`, `payload TEXT`, `updated_at TEXT` | 로컬 승인 API가 팀 검토 후 규칙·해시·버전을 저장. 현재 실증 공고의 승인 기록은 없다 |
| `applications` | `id TEXT PK`, `payload TEXT`, `updated_at TEXT` | 프로필·공고 연결, 문서 유형별 교체 이력, 최근 검사 ID, 사용자 확인 신청자명·신청일 facts |
| `checks` | `id TEXT PK`, `application_id TEXT`, `payload TEXT`, `created_at TEXT` | 검수 결과·근거·규칙 버전·이전 검사 ID. 합성 승인 규칙에서만 실제 검증 |
| `notifications` | `id TEXT PK`, `profile_id TEXT`, `application_id TEXT`, `dedupe_key TEXT UNIQUE`, `payload TEXT`, `updated_at TEXT` | 합성 승인 규칙 검수에서 누락·불일치/확인 필요 알림, 새 후보·마감 알림, 읽음·해결 상태를 JSON으로 저장 |
| `saved_notices` | `profile_id TEXT`, `notice_id TEXT`, `created_at TEXT`, 복합 PK | 관심 공고 저장·해제. 중복 저장 억제 |

업로드 원본은 `uploads/{document_id}.{ext}`에 저장된다. 현재 별도 `documents` 테이블이나 사용자별 접근 통제는 없다. 신청 JSON의 `documents`가 활성 자료와 교체 이력을 보존한다. 파일·SQLite는 Git 공유 대상이 아니다. 아래 목표 모델로 세분화할 때 현 JSON과 파일의 이관·삭제 방식을 결정해야 한다.

## 2. 목표 논리 ERD

```mermaid
erDiagram
    PROFILE ||--o{ APPLICATION : submits
    PROFILE |o--o{ DOCUMENT : uploads
    PROFILE ||--o{ NOTIFICATION : receives
    PROFILE ||--o{ SAVED_NOTICE : saves
    NOTICE ||--o{ SAVED_NOTICE : saved_as
    NOTICE ||--o{ NOTICE_SOURCE : cites
    NOTICE ||--o{ RULE_SET : versions
    NOTICE_SOURCE ||--o{ RULE : grounds
    RULE_SET ||--o{ RULE : defines
    NOTICE ||--o{ APPLICATION : selected_for
    APPLICATION ||--o{ APPLICATION_DOCUMENT : contains
    DOCUMENT ||--o{ APPLICATION_DOCUMENT : attached_as
    DOCUMENT ||--o{ EXTRACTED_FIELD : yields
    DOCUMENT ||--o{ JOB : processed_by
    APPLICATION ||--o{ CHECK_RUN : checked
    RULE_SET ||--o{ CHECK_RUN : applied_to
    CHECK_RUN ||--o{ CHECK_ITEM : reports
    RULE ||--o{ CHECK_ITEM : evaluated_in
    APPLICATION |o--o{ NOTIFICATION : triggers

    SAVED_NOTICE {
        uuid profile_id PK
        uuid notice_id PK
        datetime created_at
    }

    PROFILE {
        uuid profile_id PK
        enum applicant_type
        string province
        string city
        string current_status
        json interests
        json business_confirmed_fields
        datetime updated_at
    }
    NOTICE {
        uuid notice_id PK
        string title
        string issuer
        string source_url
        enum application_status
        date opens_on
        date closes_on
        datetime last_verified_at
        boolean demo_only
    }
    NOTICE_SOURCE {
        uuid source_id PK
        uuid notice_id FK
        string file_name
        string original_url
        string local_path
        string source_kind
        int page_count
    }
    RULE_SET {
        uuid rule_set_id PK
        uuid notice_id FK
        int version
        enum approval_status
        datetime approved_at
    }
    RULE {
        uuid rule_id PK
        uuid rule_set_id FK
        enum rule_type
        json params
        uuid source_id FK
        int source_page
        string source_quote
        boolean auto_checkable
    }
    DOCUMENT {
        uuid document_id PK
        uuid profile_id FK
        enum document_type
        enum purpose
        string stored_path
        string original_name
        string sha256
        datetime uploaded_at
    }
    EXTRACTED_FIELD {
        uuid field_id PK
        uuid document_id FK
        string field_name
        string extracted_value
        string confirmed_value
        enum value_source
        int document_page
        string evidence_quote
        datetime confirmed_at
    }
    JOB {
        uuid job_id PK
        uuid document_id FK
        enum state
        string error_code
        datetime updated_at
    }
    APPLICATION {
        uuid application_id PK
        uuid profile_id FK
        uuid notice_id FK
        enum applicant_type
        datetime created_at
    }
    APPLICATION_DOCUMENT {
        uuid application_document_id PK
        uuid application_id FK
        uuid document_id FK
        string slot_name
        int revision
        boolean active
    }
    CHECK_RUN {
        uuid check_id PK
        uuid application_id FK
        uuid rule_set_id FK
        uuid previous_check_id FK
        enum state
        enum overall_status
        boolean can_mark_ready
        datetime checked_at
    }
    CHECK_ITEM {
        uuid item_id PK
        uuid check_id FK
        uuid rule_id FK
        enum status
        string message
        string next_action
        json compared_values
        json document_evidence
        boolean resolved
    }
    NOTIFICATION {
        uuid notification_id PK
        uuid profile_id FK
        uuid application_id FK
        enum kind
        string dedupe_key
        string message
        datetime created_at
        datetime read_at
    }
```

## 3. 관계와 주요 제약

| 관계·제약 | 이유 |
|---|---|
| `PROFILE 1:N APPLICATION` | 같은 사람이 서로 다른 공고나 신청 주체로 여러 신청을 관리할 수 있음. 인증 계정과 프로필은 별개 |
| `PROFILE 0..1:N DOCUMENT` | 가입 단계 등록증도 소유 프로필에 연결. 업로드 직후 아직 프로필이 없을 때는 임시 문서로 두고 확인 후 연결·미연결 파일 정리 |
| `NOTICE 1:N RULE_SET`, `RULE_SET 1:N RULE` | 공고 조건 변경 때 새 승인 버전을 만들고 과거 검수의 기준을 보존 |
| `RULE.source_id/page/quote` | 원문·쪽·조건 문장이 확인된 규칙만 자동 판정에 사용. 출처가 없거나 미승인인 규칙은 확인 필요 |
| `APPLICATION N:M DOCUMENT` via `APPLICATION_DOCUMENT` | 여러 증빙을 한 신청에 연결하고 교체 이력을 유지. 같은 문서를 재사용할지 여부는 구현 시 결정 |
| `CHECK_RUN.previous_check_id` | 재검수의 이전 결과 연결. 같은 신청 안의 검사만 연결하고 규칙 버전 차이를 표시 |
| `CHECK_ITEM.rule_id` | 각 판정이 승인된 정확한 규칙과 연결. 파일 비교값은 `document_evidence`에 별도 기록 |
| `EXTRACTED_FIELD.extracted_value/confirmed_value/value_source` | OCR 결과와 사용자가 수정한 값을 구분. 수정값에 OCR 원문 근거를 귀속시키지 않음 |
| `NOTIFICATION.dedupe_key` | 현재 물리 구조는 신청 ID·종류로 중복 알림 억제. 마감·새 후보는 프로필 ID·공고 ID·종류로 중복 억제 |

`RULE_SET` 승인 조건은 모든 자동 규칙에 실재하는 `NOTICE_SOURCE`, 1부터 시작하는 쪽, 대조된 원문 문장이 있어야 한다는 것이다. HWP를 PDF로 바꾼 경우 원본 출처와 변환본 쪽 번호를 혼동하지 않도록 `source_kind`와 출처 설명을 기록한다. `NOTICE.application_status`는 예정 종료일만으로 계산하지 않고 공식 페이지의 마감·조기 종료를 갱신한 값이다.

## 4. 구현 순서와 이관 메모

1. **현재**: 7개 JSON 테이블과 관심 공고 테이블로 프로필·업로드·미승인 공고 목록, 신청·문서 교체·합성 규칙 검수·검수 알림을 시연한다. 실증 공고는 승인 전이라 검수 409다. 합성 자료만 사용한다.
2. **첫 실증 검수**: 진주 규칙 후보와 로컬 승인 경로는 구현됐다. 팀이 원문·별첨을 확인한 뒤 출처·페이지·해시·버전을 보존하며 실제 승인을 실행한다. 승인 규칙 하나도 없으면 검수 API는 409를 반환한다. 세분화한 `NOTICE_SOURCE`, `RULE`, `DOCUMENT`, `APPLICATION_DOCUMENT`, `CHECK_ITEM` 모델 도입은 실제 데이터 요구에 맞춰 결정한다.
3. **알림·운영 데이터**: 검수 알림 JSON은 구현됐다. 마감·새 후보 알림과 관심 공고 저장도 구현됐다. 해당 알림의 JSON application_id/check_id는 null, 기존 물리 notifications.application_id에는 빈 문자열을 사용한다. 보관·삭제 정책은 남아 있다. 현재 문서 revision, `previous_check_id`, 버전 변경 표시는 JSON 결과에 구현됐다.
4. 기존 JSON의 프로필·작업 응답 형태는 [API 계약](API_CONTRACT.md)에 맞춰 유지한다. 새 저장 방식 도입 시 마이그레이션/초기화 방법을 `backend/README.md`에 적는다.

**보안 경계:** 현재 인증과 접근 제어가 없으므로 목표 ERD의 `PROFILE`은 온라인 서비스의 사용자 계정이 아니다. 여러 실제 사용자 자료를 저장하거나 외부에 공개하기 전 인증, 소유권 검사, 삭제·보존 정책이 별도로 필요하다.
