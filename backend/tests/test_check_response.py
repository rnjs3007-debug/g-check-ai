"""Check response integration with a synthetic notice and an isolated temporary DB."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main


class CheckResponseTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for target, name, value in (
            (main, "DB_PATH", Path(temporary.name) / "isolated.sqlite3"),
            (main, "UPLOAD_DIR", Path(temporary.name) / "uploads"),
        ):
            setting = patch.object(target, name, value)
            setting.start()
            self.addCleanup(setting.stop)
        ai = patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0", "G_CHECK_ENABLE_LOCAL_APPROVAL": "0"})
        ai.start()
        self.addCleanup(ai.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.notice_id = "synthetic-check-response"
        notice = {"notice_id": self.notice_id, "applicant_type": "individual",
                  "approval_status": "approved", "check_supported": True,
                  "application_status": "closed", "demo_only": True, "rules_version": "synthetic-v1"}
        rules = {"approval_status": "approved", "version": "synthetic-v1", "rules": [
            {"rule_id": "synthetic-proof", "kind": "required_document", "document_type": "exam_proof",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 1, "quote": "① 응시확인서"}},
            {"rule_id": "synthetic-manual", "kind": "manual_review", "document_type": None,
             "review_message": "직접 확인이 필요합니다.", "next_action": "공고를 확인하세요.",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 2, "quote": "② 별도 확인"}},
        ]}
        with main._db() as connection:
            for table, key, payload in (("notices", "id", notice), ("rule_sets", "notice_id", rules)):
                connection.execute(f"INSERT INTO {table} ({key}, payload, updated_at) VALUES (?, ?, ?)",
                                   (self.notice_id, json.dumps(payload, ensure_ascii=False), "synthetic"))
        profile = self.client.post("/api/profiles", json={"applicant_type": "individual",
            "region": {"province": "경상남도", "city": "진주시"}, "confirmed": True}).json()
        application = self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": self.notice_id}).json()
        self.check_url = f"/api/applications/{application['application_id']}/checks"
        self.application_id = application["application_id"]

    def test_fields_fallback_priority_and_resolved_recheck(self):
        first_response = self.client.post(self.check_url)
        self.assertEqual(first_response.status_code, 201)
        first = first_response.json()
        self.assertEqual(first["overall_status"], "missing")
        self.assertNotIn("comparison_summary", first)
        self.assertEqual(first["priority"], [
            {"rule_id": "synthetic-proof", "level": "missing", "reason": "필수 자료 누락: 자료를 먼저 연결해 주세요."},
            {"rule_id": "synthetic-manual", "level": "manual_review",
             "reason": "자동 확인이 어려운 항목을 사람이 확인해 주세요."}])
        self.assertEqual(first["evidence"], [
            {"quote": "① 응시확인서", "page": 1, "notice_id": self.notice_id, "rule_id": "synthetic-proof"},
            {"quote": "② 별도 확인", "page": 2, "notice_id": self.notice_id, "rule_id": "synthetic-manual"}])
        self.assertEqual(first["explanation"]["source"], "fallback")
        self.assertFalse(first["explanation"]["citation_verified"])
        self.assertEqual(first["explanation"]["model"], "")
        self.assertEqual(first["explanation"]["fallback_reason"], "disabled")
        self.assertEqual(first["explanation"]["text"],
                         "응시확인서가 누락입니다. 공고 근거는 「① 응시확인서」(1쪽)입니다. 해당 자료를 올려주세요.")
        self.assertEqual([step["name"] for step in first["steps"]], [
            "공고 선택", "서류 추출", "규칙 판정", "승인 규칙 근거 조회", "설명 생성·검증", "우선순위 계산"])
        self.assertEqual(first["steps"][3]["role"], "규칙")
        self.assertIn("[규칙]", first["steps"][3]["detail"])
        self.assertEqual(first["steps"][1]["status"], "skipped")
        self.assertEqual(first["steps"][4]["status"], "fallback")
        self.assertEqual(self.client.get(f"/api/checks/{first['check_id']}").json(), first)

        document = {"document_id": "synthetic-doc", "purpose": "application", "document_type": "exam_proof",
                    "file_name": "synthetic-upload.pdf", "pages_read": 1, "requires_confirmation": False,
                    "fields_confirmed": True, "fields": {}, "evidence": {}}
        with main._db() as connection:
            connection.execute("INSERT INTO jobs (id, state, payload, updated_at) VALUES (?, ?, ?, ?)",
                               ("synthetic-job", "succeeded", json.dumps(document), "synthetic"))
        attached = self.client.patch(f"/api/applications/{self.application_id}/documents",
                                     json={"document_id": "synthetic-doc"})
        self.assertEqual(attached.status_code, 200)
        second_response = self.client.post(self.check_url)
        self.assertEqual(second_response.status_code, 201)
        second = second_response.json()
        self.assertEqual(second["items"][0]["status"], "ok")
        self.assertTrue(second["items"][0]["resolved"])
        self.assertEqual(second["previous_check_id"], first["check_id"])
        self.assertEqual(second["comparison_summary"],
                         {"previous_issue_count": 2, "current_issue_count": 1})
        self.assertEqual(second["priority"][0]["rule_id"], "synthetic-manual")
        self.assertEqual(second["explanation"]["source"], "fallback")

    def test_empty_evidence_is_array_and_has_fallback(self):
        additions = main._check_additions(self.notice_id, {"rules": []}, {"items": []}, 0)
        self.assertEqual(additions["evidence"], [])
        self.assertEqual(additions["priority"], [])
        self.assertEqual(additions["explanation"], {"text": "", "source": "fallback",
            "citation_verified": False, "model": "", "fallback_reason": None})


if __name__ == "__main__":
    unittest.main()
