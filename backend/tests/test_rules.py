"""Behavioral checks for the internal rules engine, using only fictional notices."""

import unittest

from backend.app.rules import RuleSetNotReady, evaluate_rules


SOURCE = {"file_name": "합성_공고.pdf", "page": 2, "quote": "합성 시험용 조건 문장"}


def rules(*items):
    return {"approval_status": "approved", "version": "test-v1", "rules": list(items)}


def rule(rule_id, kind, document_type, **extra):
    return {"rule_id": rule_id, "kind": kind, "document_type": document_type,
            "notice_evidence": SOURCE, **extra}


class RuleEngineTest(unittest.TestCase):
    def test_individual_missing_unreadable_and_recheck(self):
        check = rules(rule("exam-proof", "required_document", "exam_proof"))
        missing = evaluate_rules(check, {})
        self.assertEqual(missing["overall_status"], "missing")
        self.assertFalse(missing["can_mark_ready"])
        unreadable = evaluate_rules(check, {"exam_proof": {"readable": False}})
        self.assertEqual(unreadable["overall_status"], "needs_review")
        corrected = evaluate_rules(check, {"exam_proof": {"readable": True}})
        self.assertEqual(corrected["overall_status"], "ok")
        self.assertTrue(corrected["can_mark_ready"])
        self.assertEqual(corrected["items"][0]["notice_evidence"], SOURCE)

    def test_business_number_mismatch_and_unknown_are_not_ready(self):
        check = rules(rule("registration", "field_match", "business_registration",
                           field="registration_number", expected_key="registration_number"))
        document = {"business_registration": {"readable": True, "requires_confirmation": False,
                    "fields": {"registration_number": "111-22-33333"},
                    "evidence": {"registration_number": {"file_name": "합성_등록증.pdf", "page": 1,
                                                         "quote": "사업자등록번호: 111-22-33333"}}}}
        mismatch = evaluate_rules(check, document, {"registration_number": "999-88-77777"})
        self.assertEqual(mismatch["items"][0]["status"], "mismatch")
        self.assertEqual(mismatch["items"][0]["compared_values"]["actual"], "111-22-33333")
        self.assertEqual(mismatch["items"][0]["document_evidence"][0]["page"], 1)
        unknown = evaluate_rules(check, document, {})
        self.assertEqual(unknown["overall_status"], "needs_review")
        unconfirmed = evaluate_rules(check, {"business_registration": {
            **document["business_registration"], "requires_confirmation": True,
        }}, {"registration_number": "111-22-33333"})
        self.assertFalse(unconfirmed["can_mark_ready"])

    def test_real_date_comparison(self):
        check = rules(rule("exam-date", "date_on_or_after", "exam_proof",
                           field="exam_date", cutoff="2026-01-01"))
        early = evaluate_rules(check, {"exam_proof": {"readable": True,
                               "fields": {"exam_date": "2025-12-31"}}})
        self.assertEqual(early["overall_status"], "mismatch")
        boundary = evaluate_rules(check, {"exam_proof": {"readable": True,
                                  "fields": {"exam_date": "2026-01-01"}}})
        self.assertTrue(boundary["can_mark_ready"])
        ambiguous = evaluate_rules(check, {"exam_proof": {"readable": True,
                                   "fields": {"exam_date": "2026년 1월"}}})
        self.assertEqual(ambiguous["overall_status"], "needs_review")

    def test_unapproved_or_evidence_free_rules_rejected(self):
        check = rules(rule("r", "required_document", "proof"))
        check["approval_status"] = "draft"
        with self.assertRaises(RuleSetNotReady):
            evaluate_rules(check, {})
        check["approval_status"] = "approved"
        check["rules"][0]["notice_evidence"] = {"file_name": "fake.pdf", "page": None, "quote": ""}
        with self.assertRaises(RuleSetNotReady):
            evaluate_rules(check, {})

    def test_issued_month_checks_year_missing_date_and_future_issuance(self):
        check = rules(rule("issued", "date_same_month", "residence_record", field="issued_on", expected_key="application_date"))
        for value, expected_status in (("2026-09-01", "ok"), ("2025-09-01", "mismatch"),
                                       ("2026-08-31", "mismatch"), ("2026-09-30", "mismatch"),
                                       (None, "needs_review"), ("2026-09-31", "needs_review")):
            document = {"residence_record": {"readable": True, "fields_confirmed": True, "fields": {"issued_on": value}}}
            result = evaluate_rules(check, document, {"application_date": "2026-09-20"})
            self.assertEqual(result["overall_status"], expected_status)
        document = {"residence_record": {"readable": True, "fields_confirmed": True, "fields": {"issued_on": "2026-09-01"}}}
        self.assertEqual(evaluate_rules(check, document)["overall_status"], "needs_review")

    def test_jinju_candidate_month_rules_keep_other_checks_manual(self):
        from backend.app.main import _candidate_review

        reviewed = _candidate_review("jinju-2026-youth-exam-fee")
        self.assertEqual(reviewed["blockers"], [])
        self.assertEqual(reviewed["candidate_rule_count"], 23)
        by_id = {item["rule_id"]: item for item in reviewed["rules"]}
        for manual_id, date_id, document_type in (
            ("jinju-residence-record", "jinju-residence-record-issue-month", "residence_record"),
            ("jinju-insurance", "jinju-insurance-issue-month", "health_insurance_record"),
        ):
            self.assertEqual(by_id[manual_id]["kind"], "manual_review")
            self.assertEqual(by_id[date_id]["kind"], "date_same_month")
            self.assertEqual(by_id[date_id]["document_type"], document_type)
            self.assertEqual(by_id[date_id]["field"], "issued_on")
            self.assertEqual(by_id[date_id]["expected_key"], "application_date")
            self.assertEqual(by_id[date_id]["notice_evidence"]["page"], 2)

    def test_manual_condition_never_becomes_ready_from_document_type_confirmation(self):
        check = rules(rule("residence-history", "manual_review", "residence_record",
                           review_message="주소 이력을 확인해야 합니다.",
                           next_action="시험일과 신청일 사이 주소를 원문과 대조하세요."))
        self.assertEqual(evaluate_rules(check, {})["items"][0]["status"], "missing")
        uploaded = evaluate_rules(check, {"residence_record": {
            "readable": True, "requires_confirmation": False, "file_name": "합성_초본.pdf",
        }})
        self.assertEqual(uploaded["overall_status"], "needs_review")
        self.assertFalse(uploaded["can_mark_ready"])
        self.assertEqual(uploaded["items"][0]["notice_evidence"], SOURCE)


if __name__ == "__main__":
    unittest.main()
