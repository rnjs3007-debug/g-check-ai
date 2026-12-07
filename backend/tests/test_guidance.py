"""On-demand guidance tests use only a temporary DB and synthetic rules."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import explanation, local_ai, main


QUOTE = "국세·지방세 체납 중인 업체"
ACTION = "국세·지방세 완납증명서"
RULE = {"quote": QUOTE, "page": 1, "next_action": ACTION}
GOOD_TEXT = f"국세·지방세 완납증명서를 「{QUOTE}」(1쪽)와 대조해 확인해 주세요."


def answer(text: str) -> dict:
    return {"message": {"content": json.dumps({"text": text}, ensure_ascii=False)}}


class GuidanceTest(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, {
            "G_CHECK_LOCAL_AI": "1", "G_CHECK_EXPLANATION_MODEL": "qwen3:1.7b",
            "OLLAMA_MODELS": str(main.PROJECT_ROOT / "models/ollama"),
        })
        settings.start()
        self.addCleanup(settings.stop)

    def test_normal_llm_guidance_has_literal_citation_and_no_decision(self):
        with patch.object(local_ai, "_request", side_effect=[
                {"models": [{"name": "qwen3:1.7b"}]}, answer(GOOD_TEXT)]) as request:
            result = explanation.generate_guidance(RULE)
        self.assertEqual(set(result), {"text", "source", "model", "citation_verified",
                                       "elapsed_ms", "fallback_reason"})
        self.assertIsNone(result["fallback_reason"])
        self.assertEqual((result["text"], result["source"], result["citation_verified"]),
                         (GOOD_TEXT, "llm", True))
        self.assertEqual(request.call_count, 2)
        prompt = request.call_args.args[1]["messages"][1]["content"]
        self.assertIn(QUOTE, prompt)
        self.assertIn(ACTION, prompt)
        self.assertNotIn("123-45-67890", prompt)
        self.assertNotIn("확정 판정", prompt)

    def test_forbidden_conclusion_falls_back_without_retry(self):
        for phrase in explanation._GUIDANCE_FORBIDDEN:
            with self.subTest(phrase=phrase):
                forbidden = f"{phrase}. 「{QUOTE}」(1쪽)를 확인해 주세요."
                with patch.object(local_ai, "_request", side_effect=[
                        {"models": [{"name": "qwen3:1.7b"}]}, answer(forbidden)]) as request:
                    result = explanation.generate_guidance(RULE)
                self.assertEqual(request.call_count, 2)
                self.assertEqual(result["source"], "fallback")
                self.assertFalse(result["citation_verified"])
                self.assertIn(ACTION, result["text"])
                self.assertFalse(explanation._guidance_has_conclusion(result["text"]))

    def test_disabled_or_timed_out_llm_uses_fallback(self):
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}), \
                patch.object(local_ai, "_request") as request:
            disabled = explanation.generate_guidance(RULE)
        request.assert_not_called()
        self.assertEqual((disabled["source"], disabled["model"]), ("fallback", ""))
        self.assertEqual(disabled["fallback_reason"], "disabled")
        with patch.object(local_ai, "_request", side_effect=[
                {"models": [{"name": "qwen3:1.7b"}]}, TimeoutError("local timeout")]):
            timed_out = explanation.generate_guidance(RULE)
        self.assertEqual(timed_out["source"], "fallback")
        self.assertEqual(timed_out["model"], "qwen3:1.7b")
        self.assertEqual(timed_out["fallback_reason"], "timeout")
        dated = explanation.fallback_guidance("2026.9.28 기준 자료를 확인하세요. 지원 불가", 2)
        self.assertIn("2026.9.28", dated)
        self.assertFalse(explanation._guidance_has_conclusion(dated))

    def test_invalid_citation_retries_once_then_falls_back(self):
        wrong = "국세·지방세 완납증명서를 「없는 문장」(1쪽)와 대조해 확인해 주세요."
        with patch.object(local_ai, "_request", side_effect=[
                {"models": [{"name": "qwen3:1.7b"}]}, answer(wrong), answer(wrong)]) as request:
            result = explanation.generate_guidance(RULE)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(result["source"], "fallback")
        self.assertFalse(result["citation_verified"])
        self.assertEqual(result["fallback_reason"], "validation_failed")


class GuidanceApiTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        db_patch = patch.object(main, "DB_PATH", Path(temporary.name) / "guidance.sqlite3")
        db_patch.start()
        self.addCleanup(db_patch.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.check_id = "synthetic-guidance-check"
        self.notice_id = "synthetic-guidance-notice"
        self.rule_id = "synthetic-tax"
        notice = {"notice_id": self.notice_id, "approval_status": "approved",
                  "check_supported": True, "rules_version": "synthetic-v1"}
        rule_set = {"approval_status": "approved", "version": "synthetic-v1", "rules": [
            {"rule_id": self.rule_id, "kind": "manual_review", "next_action": ACTION,
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 1, "quote": QUOTE}},
            {"rule_id": "synthetic-ok", "kind": "manual_review", "next_action": "서류 확인",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 2, "quote": "서류를 확인한다"}},
            {"rule_id": "synthetic-missing", "kind": "manual_review", "next_action": "자료 확인",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 2, "quote": "자료를 제출한다"}},
            {"rule_id": "synthetic-required", "kind": "required_document", "document_type": "proof",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 3, "quote": "증명서를 제출한다"}},
        ]}
        check = {"check_id": self.check_id, "notice_id": self.notice_id,
                 "rule_version": "synthetic-v1", "overall_status": "needs_review",
                 "steps": [], "evidence": [], "explanation": {"text": "기존 설명"}, "priority": [],
                 "items": [{"rule_id": self.rule_id, "status": "needs_review"},
                           {"rule_id": "synthetic-ok", "status": "ok"},
                           {"rule_id": "synthetic-missing", "status": "missing"},
                           {"rule_id": "synthetic-required", "status": "missing"}]}
        with main._db() as connection:
            connection.execute("INSERT INTO notices (id,payload,updated_at) VALUES (?,?,?)",
                               (self.notice_id, json.dumps(notice), "synthetic"))
            connection.execute("INSERT INTO rule_sets (notice_id,payload,updated_at) VALUES (?,?,?)",
                               (self.notice_id, json.dumps(rule_set), "synthetic"))
            connection.execute("INSERT INTO checks (id,application_id,payload,created_at) VALUES (?,?,?,?)",
                               (self.check_id, "synthetic-application", json.dumps(check), "synthetic"))

    def test_endpoint_contract_one_rule_and_existing_check_unchanged(self):
        before = self.client.get(f"/api/checks/{self.check_id}").json()
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1",
                                      "G_CHECK_EXPLANATION_MODEL": "qwen3:1.7b",
                                      "OLLAMA_MODELS": str(main.PROJECT_ROOT / "models/ollama")}), \
                patch.object(local_ai, "_request", side_effect=[
                    {"models": [{"name": "qwen3:1.7b"}]}, answer(GOOD_TEXT)]) as request:
            response = self.client.post(f"/api/checks/{self.check_id}/items/{self.rule_id}/guidance")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"rule_id", "guidance"})
        self.assertEqual(set(response.json()["guidance"]),
                         {"text", "source", "model", "citation_verified", "elapsed_ms",
                          "fallback_reason"})
        self.assertIsNone(response.json()["guidance"]["fallback_reason"])
        self.assertEqual((response.json()["guidance"]["text"], response.json()["guidance"]["source"]),
                         (GOOD_TEXT, "llm"))
        self.assertEqual(request.call_count, 2)
        prompt = request.call_args.args[1]["messages"][1]["content"]
        self.assertNotIn("서류를 확인한다", prompt)
        self.assertNotIn("자료를 제출한다", prompt)
        self.assertNotIn("synthetic-guidance-check", prompt)
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
            fallback = self.client.post(f"/api/checks/{self.check_id}/items/{self.rule_id}/guidance")
        self.assertEqual(fallback.status_code, 200)
        self.assertEqual(fallback.json()["guidance"]["source"], "fallback")
        self.assertEqual(fallback.json()["guidance"]["fallback_reason"], "disabled")
        self.assertEqual(self.client.get(f"/api/checks/{self.check_id}").json(), before)

    def test_missing_or_non_manual_items_and_version_mismatch_return_4xx(self):
        cases = [("absent-check", self.rule_id, 404), (self.check_id, "absent-rule", 404),
                 (self.check_id, "synthetic-ok", 409), (self.check_id, "synthetic-missing", 409),
                 (self.check_id, "synthetic-required", 409)]
        for check_id, rule_id, expected in cases:
            with self.subTest(check_id=check_id, rule_id=rule_id):
                response = self.client.post(f"/api/checks/{check_id}/items/{rule_id}/guidance")
                self.assertEqual(response.status_code, expected)
        with main._db() as connection:
            row = connection.execute("SELECT payload FROM notices WHERE id=?", (self.notice_id,)).fetchone()
            notice = json.loads(row["payload"])
            notice["rules_version"] = "synthetic-v2"
            connection.execute("UPDATE notices SET payload=? WHERE id=?", (json.dumps(notice), self.notice_id))
        response = self.client.post(f"/api/checks/{self.check_id}/items/{self.rule_id}/guidance")
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
