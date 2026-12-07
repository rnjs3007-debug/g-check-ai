"""Validation tests use mocked model output; the real smoke test is separate."""

import json
import os
import unittest
from unittest.mock import patch

from backend.app.local_ai import extract_candidates, validate_candidates


class LocalAiTest(unittest.TestCase):
    def test_business_values_require_their_own_nearby_label(self):
        page = "G-Check 합성 시험 자료 — 실제 증빙이 아닙니다.\n상호: 가상상점\n사업자등록번호: 999-88-77777\n개업일: 2024-03-01"
        wrong = [
            {"field": "address", "raw_value": "가상상점", "quote": "상호: 가상상점", "page": 1},
            {"field": "business_type", "raw_value": "G-Check 합성 시험 자료", "quote": page.splitlines()[0], "page": 1},
        ]
        values, _, issues = validate_candidates({"fields": wrong}, [page], ["address", "business_type"], "business_mismatch.pdf")
        self.assertEqual(values, {})
        self.assertEqual(issues, {"address": "ai_evidence_rejected", "business_type": "ai_evidence_rejected"})

    def test_business_values_beside_labels_are_accepted(self):
        page = "사업장 주소:\n가상시 가상로 1\n업태: 도소매업"
        entries = [
            {"field": "address", "raw_value": "가상시 가상로 1", "quote": "가상시 가상로 1", "page": 1},
            {"field": "business_type", "raw_value": "도소매업", "quote": "업태: 도소매업", "page": 1},
        ]
        values, _, issues = validate_candidates({"fields": entries}, [page], ["address", "business_type"], "synthetic.pdf")
        self.assertEqual(values, {"address": "가상시 가상로 1", "business_type": "도소매업"})
        self.assertEqual(issues, {})

    def test_label_must_belong_to_the_cited_occurrence(self):
        page = "상호: 가상상점\n사업장 주소: 가상상점"
        wrong_quote = {"fields": [{"field": "address", "raw_value": "가상상점", "quote": "상호: 가상상점", "page": 1}]}
        values, _, issues = validate_candidates(wrong_quote, [page], ["address"], "synthetic.pdf")
        self.assertEqual(values, {})
        self.assertEqual(issues["address"], "ai_evidence_rejected")

    def test_invented_quotes_pages_values_and_conflicts_are_discarded(self):
        pages = ["가상신청자는 2026년 1월 1일 합성시험에 응시했습니다."]
        good = {"field": "exam_date", "raw_value": "2026년 1월 1일", "quote": pages[0], "page": 1}
        values, evidence, issues = validate_candidates({"fields": [good]}, pages, ["exam_date"], "합성.pdf")
        self.assertEqual(values["exam_date"], "2026년 1월 1일")
        self.assertEqual(evidence["exam_date"]["page"], 1)
        self.assertEqual(issues, {})
        for altered in ({"page": 2}, {"page": True}, {"quote": "문서에 없는 문장"}, {"raw_value": "2026-03-01"}):
            self.assertEqual(validate_candidates({"fields": [{**good, **altered}]}, pages, ["exam_date"], "합성.pdf")[0], {})
        conflict = {**good, "raw_value": "2026년"}
        self.assertEqual(validate_candidates({"fields": [good, conflict]}, pages, ["exam_date"], "합성.pdf")[0], {})

    def test_service_failure_and_disabled_setting_do_not_invent_fields(self):
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}), patch("backend.app.local_ai._request") as request:
            self.assertEqual(extract_candidates(["합성 자료"], ["exam_date"], "합성.pdf")["state"], "disabled")
            request.assert_not_called()
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1"}), patch("backend.app.local_ai._request", side_effect=OSError):
            result = extract_candidates(["합성 자료"], ["exam_date"], "합성.pdf")
            self.assertEqual(result["state"], "unavailable_or_invalid")
            self.assertEqual(result["fields"], {})

    def test_local_response_has_grounded_values_only(self):
        text = "가상신청자는 2026년 1월 1일 합성시험에 응시했습니다."
        response = {"message": {"content": json.dumps({"fields": [{"field": "exam_date", "raw_value": "2026년 1월 1일", "quote": text, "page": 1}]})}}
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1"}), patch("backend.app.local_ai._request", return_value=response):
            result = extract_candidates([text], ["exam_date"], "합성.pdf")
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["fields"]["exam_date"], "2026년 1월 1일")


if __name__ == "__main__":
    unittest.main()
