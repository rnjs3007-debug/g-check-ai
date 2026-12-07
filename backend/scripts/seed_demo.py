"""Opt-in, clearly fictional notices for UI integration before real rule approval."""

from __future__ import annotations

import json
import os

from pypdf import PdfReader

from backend.app.main import PROJECT_ROOT, _db, _now


VERSION = "synthetic-demo-v1"
NOTICES = (
    {
        "notice_id": "synthetic-demo-personal",
        "title": "[합성 시연] 개인 응시서류 검수",
        "applicant_type": "individual",
        "region": {"province": "경상남도", "city": "진주시"},
        "interests": ["취업"],
        "source_file": "synthetic_personal_notice.pdf",
        "rules": [
            ("exam-date", "date_on_or_after", "exam_proof", "exam_date", "2026-01-01",
             "응시일은 2026-01-01 이후여야 한다."),
            ("exam-name", "field_match", "exam_proof", "applicant_name", "applicant_name",
             "응시확인서 성명은 신청자 성명과 일치해야 한다."),
            ("residence-month", "date_same_month", "residence_record", "issued_on", "application_date",
             "주민등록초본 발급일은 신청월이어야 한다."),
        ],
    },
    {
        "notice_id": "synthetic-demo-business",
        "title": "[합성 시연] 소규모 사업자 서류 검수",
        "applicant_type": "business",
        "region": {"province": "경상남도", "city": "창원시"},
        "interests": ["시설개선"],
        "source_file": "synthetic_business_notice.pdf",
        "rules": [
            ("registration-number", "field_match", "business_registration", "registration_number", "registration_number",
             "사업자등록번호는 신청 정보와 일치해야 한다."),
            ("opened-date", "date_on_or_after", "business_registration", "opened_on", "2024-01-01",
             "개업일은 2024-01-01 이후여야 한다."),
        ],
    },
)


def _records(spec: dict) -> tuple[dict, dict]:
    file_name = spec["source_file"]
    path = PROJECT_ROOT / "data/synthetic/notices" / file_name
    pages = [page.extract_text() or "" for page in PdfReader(path).pages]
    rules = []
    for rule_id, kind, document_type, field, comparison, quote in spec["rules"]:
        if not pages or quote not in pages[0]:
            raise ValueError(f"합성 공고 원문과 규칙 인용이 다릅니다: {rule_id}")
        rule = {
            "rule_id": rule_id, "kind": kind, "document_type": document_type, "field": field,
            "notice_evidence": {"file_name": file_name, "page": 1, "quote": quote},
        }
        rule["expected_key" if kind in {"field_match", "date_same_month"} else "cutoff"] = comparison
        rules.append(rule)
    notice = {
        "notice_id": spec["notice_id"], "title": spec["title"], "issuer": "G-Check 합성 테스트",
        "source_url": None, "source_file": file_name, "applicant_type": spec["applicant_type"],
        "region": spec["region"], "interests": spec["interests"],
        "application_status": "closed", "opens_on": None, "closes_on": None,
        "last_verified_on": None, "last_verified_at": None,
        "demo_only": True, "approval_status": "approved", "check_supported": True,
        "rules_version": VERSION, "review_note": "프로그램으로 만든 합성 시연 자료. 실제 공고가 아님.",
    }
    return notice, {"approval_status": "approved", "version": VERSION, "rules": rules,
                    "synthetic": True}


def run() -> None:
    if not os.getenv("G_CHECK_DATABASE_PATH"):
        raise RuntimeError("합성 시연용 별도 DB 경로를 G_CHECK_DATABASE_PATH로 먼저 지정해주세요.")
    prepared = [_records(spec) for spec in NOTICES]
    with _db() as connection:
        present = [connection.execute("SELECT id FROM notices WHERE id = ?", (notice["notice_id"],)).fetchone()
                   for notice, _ in prepared]
        if any(present):
            if all(present):
                print("합성 시연 공고가 이미 있습니다. 기존 DB를 변경하지 않았습니다.")
                return
            raise RuntimeError("합성 공고가 일부만 존재합니다. DB 상태를 확인해주세요.")
        for notice, rule_set in prepared:
            now = _now()
            connection.execute("INSERT INTO notices (id, payload, updated_at) VALUES (?, ?, ?)",
                               (notice["notice_id"], json.dumps(notice, ensure_ascii=False), now))
            connection.execute("INSERT INTO rule_sets (notice_id, payload, updated_at) VALUES (?, ?, ?)",
                               (notice["notice_id"], json.dumps(rule_set, ensure_ascii=False), now))
    print("합성 시연 공고 2건을 로컬 DB에 등록했습니다. mode=demo에서만 표시됩니다.")


if __name__ == "__main__":
    run()
