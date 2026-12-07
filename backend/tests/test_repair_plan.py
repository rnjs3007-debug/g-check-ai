"""Repair-plan validation and optional API against synthetic checks only."""

from __future__ import annotations

import copy
import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import repair_plan


def _data() -> tuple[dict, dict]:
    rules = [
        {"rule_id": "missing-proof", "kind": "required_document", "document_type": "exam_proof",
         "notice_evidence": {"file_name": "synthetic.pdf", "page": 1, "quote": "① 응시확인서를 제출한다."}},
        {"rule_id": "number-match", "kind": "field_match", "document_type": "business_registration",
         "field": "registration_number", "expected_key": "registration_number",
         "notice_evidence": {"file_name": "synthetic.pdf", "page": 2,
                             "quote": "② 사업자등록번호가 신청 정보와 일치해야 한다."}},
        {"rule_id": "residence-month", "kind": "date_same_month", "document_type": "residence_record",
         "field": "issued_on", "expected_key": "application_date",
         "notice_evidence": {"file_name": "synthetic.pdf", "page": 3,
                             "quote": "③ 주민등록초본은 신청월에 발급한다."}},
        {"rule_id": "human-condition", "kind": "manual_review", "document_type": None,
         "review_message": "사람 확인 필요", "next_action": "공고 조건을 직접 확인하세요.",
         "notice_evidence": {"file_name": "synthetic.pdf", "page": 4,
                             "quote": "④ 나머지 조건은 직접 확인한다."}},
    ]
    items = [
        {"rule_id": "missing-proof", "status": "missing", "message": "필수 자료가 없습니다.",
         "next_action": "해당 자료를 올려주세요.", "notice_evidence": rules[0]["notice_evidence"],
         "document_evidence": [], "compared_values": {}},
        {"rule_id": "number-match", "status": "mismatch", "message": "값이 다릅니다.",
         "next_action": "다시 확인하세요.", "notice_evidence": rules[1]["notice_evidence"],
         "document_evidence": [{"file_name": "합성사업자등록증.pdf", "page": 1}],
         "compared_values": {"expected": "123-45-67890", "actual": "123-45-67891"}},
        {"rule_id": "residence-month", "status": "mismatch", "message": "신청월이 아닙니다.",
         "next_action": "새 서류로 교체하세요.", "notice_evidence": rules[2]["notice_evidence"],
         "document_evidence": [{"file_name": "합성초본.pdf", "page": 1}],
         "compared_values": {"expected": "2026-09-30", "actual": "2026-08-31"}},
        {"rule_id": "human-condition", "status": "needs_review", "message": "확인이 필요합니다.",
         "next_action": "공고를 확인하세요.", "notice_evidence": rules[3]["notice_evidence"],
         "document_evidence": [], "compared_values": {}},
        {"rule_id": "already-ok", "status": "ok", "message": "확인됨", "next_action": "",
         "notice_evidence": {"file_name": "synthetic.pdf", "page": 5, "quote": "⑤ 확인됨"},
         "document_evidence": [], "compared_values": {}},
    ]
    return {"approval_status": "approved", "version": "synthetic-v1", "rules": rules}, {
        "check_id": "synthetic-check", "application_id": "synthetic-application",
        "notice_id": "synthetic-notice", "rule_version": "synthetic-v1", "items": items,
    }


def _proposal(baseline: dict) -> dict:
    return {"summary": "보완할 항목을 우선순위에 따라 확인하세요.",
            "steps": [{key: step[key] for key in ("item_id", "reason", "action")}
                      for step in baseline["steps"]]}


def _reply(proposal: dict) -> dict:
    return {"message": {"content": json.dumps(proposal, ensure_ascii=False)}}


class RepairPlanTest(unittest.TestCase):
    def setUp(self):
        self.rule_set, self.check = _data()
        self.original = copy.deepcopy(self.check)
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
            self.baseline = repair_plan.build_plan(self.check, self.rule_set)
        self.assertEqual([step["category"] for step in self.baseline["steps"]],
                         ["missing", "mismatch", "date", "manual_review"])

    def _run_mock(self, proposal: dict | None = None, *, error: Exception | None = None) -> tuple[dict, int]:
        with (patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1"}),
              patch.object(repair_plan.ai_runtime, "phase", return_value="ready"),
              patch.object(repair_plan.retrieval, "_model_location_is_allowed", return_value=True),
              patch.object(repair_plan, "_available_model", return_value="qwen3:1.7b"),
              patch.object(repair_plan.local_ai, "_request",
                           side_effect=error if error else None,
                           return_value=_reply(proposal or _proposal(self.baseline))) as request):
            actual = repair_plan.build_plan(self.check, self.rule_set)
        self.assertEqual(self.check, self.original, "LLM path changed the stored check")
        return actual, request.call_count

    def _invalid(self, mutate) -> None:
        proposal = _proposal(self.baseline)
        mutate(proposal)
        result, calls = self._run_mock(proposal)
        self.assertEqual(calls, 2, "invalid proposal must be retried exactly once")
        self.assertEqual(result["source"], "rule")
        self.assertFalse(result["verified"])
        self.assertEqual(result["fallback_reason"], "validation_failed")
        self.assertEqual(result["steps"], self.baseline["steps"])

    def test_valid_ai_json(self):
        result, calls = self._run_mock()
        self.assertEqual(calls, 1)
        self.assertEqual(result["source"], "ai")
        self.assertTrue(result["verified"])
        self.assertEqual(result["next_step"], repair_plan.NEXT_STEP)
        self.assertEqual(result["steps"][0]["evidence"],
                         {"quote": "① 응시확인서를 제출한다.", "page": 1})
        self.assertEqual(result["steps"][1]["documents"], ["신청 정보", "사업자등록증"])
        self.assertEqual(len(result["steps"]), 4, "ok item must be omitted")
        self.assertEqual(result["summary"], self.baseline["summary"])

    def test_summary_uses_rule_counts_and_omits_zero_categories(self):
        self.assertEqual(self.baseline["summary"],
                         "보완·확인할 항목 4건이에요. (누락 1 · 값 불일치 1 · 날짜 조건 1 · 직접 확인 1)")
        proposal = _proposal(self.baseline)
        proposal["summary"] = "다른 말로 요약하세요."
        result, _ = self._run_mock(proposal)
        self.assertEqual(result["source"], "ai")
        self.assertEqual(result["summary"], self.baseline["summary"])
        rules, check = _data()
        rules["rules"] = [rules["rules"][1]]
        check["items"] = [check["items"][1]]
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
            one = repair_plan.build_plan(check, rules)
        self.assertEqual(one["summary"], "보완·확인할 항목 1건이에요. (값 불일치 1)")

    def test_non_sensitive_mismatch_labels_both_values(self):
        rules, check = _data()
        rules["rules"] = [rules["rules"][1]]
        rules["rules"][0]["field"] = "applicant_name"
        check["items"] = [check["items"][1]]
        check["items"][0]["compared_values"] = {"expected": "가상신청자", "actual": "다른이름"}
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
            result = repair_plan.build_plan(check, rules)
        action = result["steps"][0]["action"]
        self.assertEqual(action, "신청 정보의 이름이 틀렸다면 새 신청으로 다시 시작하고, 서류가 틀렸다면 맞는 서류를 다시 올리세요.")

    def test_name_mismatch_rule_action_is_accepted_without_completion_claim(self):
        rules, check = _data()
        rules["rules"] = [rules["rules"][1]]
        rules["rules"][0]["field"] = "applicant_name"
        check["items"] = [check["items"][1]]
        check["items"][0]["compared_values"] = {"expected": "가상신청자", "actual": "다른이름"}
        step, protected = repair_plan._skeleton(check["items"][0], rules["rules"][0])
        proposal = {"summary": "서류 값을 확인하고 필요한 조치를 하세요.",
                    "steps": [{"item_id": step["item_id"], "reason": step["reason"],
                               "action": step["action"]}]}
        valid, reason, _ = repair_plan._validation_result(
            proposal, [step], {step["item_id"]: protected})
        self.assertTrue(valid, reason)

    def test_mismatch_requires_supported_actions_and_blocks_completed_claims(self):
        step = self.baseline["steps"][1]
        terms = ("사업자등록증", "사업자등록번호", "새 신청으로 다시 시작")
        proposal = {"summary": "서류 값을 확인하세요.",
                    "steps": [{"item_id": step["item_id"], "reason": step["reason"],
                               "action": step["action"]}]}
        protected = {step["item_id"]: terms}
        proposal["steps"][0]["action"] = step["action"].replace("다시 업로드하세요", "다시 올리세요")
        self.assertTrue(repair_plan._validation_result(proposal, [step], protected)[0])
        proposal["steps"][0]["action"] = step["action"].replace(
            "서류가 틀렸다면 맞는 서류를 다시 업로드하세요.", "서류가 틀렸다면 확인하세요.")
        self.assertEqual(repair_plan._validation_result(proposal, [step], protected)[1], "action")
        proposal["steps"][0]["action"] = step["action"] + " 제가 대신 처리했습니다."
        self.assertEqual(repair_plan._validation_result(proposal, [step], protected)[1], "completed_action")

    def test_sensitive_mismatch_offers_new_application_without_values(self):
        action = self.baseline["steps"][1]["action"]
        self.assertIn("신청 정보가 틀렸다면 새 신청으로 다시 시작하세요.", action)
        self.assertIn("서류가 틀렸다면 맞는 서류를 다시 업로드하세요.", action)
        self.assertNotIn("123-45-67890", action)
        self.assertNotIn("123-45-67891", action)

    def test_korean_particles_for_final_consonant_and_vowel(self):
        cases = [
            ("초본", "object", "을"), ("서류", "object", "를"),
            ("초본", "topic", "은"), ("서류", "topic", "는"),
            ("초본", "subject", "이"), ("서류", "subject", "가"),
            ("값", "and", "과"), ("서류", "and", "와"),
            ("이름", "direction", "으로"), ("초본", "direction", "으로"),
            ("서울", "direction", "로"), ("서류", "direction", "로"),
            ("A)", "direction", ""), ("", "object", ""),
        ]
        for word, kind, expected in cases:
            with self.subTest(word=word, kind=kind):
                self.assertEqual(repair_plan._particle(word, kind), expected)

    def test_date_display_and_rule_action(self):
        self.assertEqual(repair_plan._display_date("2026-09"), "2026-09")
        self.assertEqual(repair_plan._display_date("2026-09-15"), "2026-09-15")
        self.assertEqual(repair_plan._display_date("2026-09-15", month_only=True), "2026-09")
        self.assertIn("2026-09", self.baseline["steps"][2]["action"])
        self.assertIn("2026-08-31", self.baseline["steps"][2]["action"])
        self.assertIn("주민등록초본으로 교체하세요", self.baseline["steps"][2]["action"])

    def test_exam_date_action_uses_only_compared_values(self):
        rules, check = _data()
        rules["rules"] = [{"rule_id": "exam-date", "kind": "date_on_or_after",
                           "document_type": "exam_proof", "field": "exam_date"}]
        check["items"] = [{"rule_id": "exam-date", "status": "mismatch",
                           "compared_values": {"cutoff": "2026-01-01", "actual": "2025-12-31"},
                           "notice_evidence": {"quote": "응시일 기준", "page": 1}}]
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
            result = repair_plan.build_plan(check, rules)
        self.assertIn("서류의 응시일은 2025-12-31이에요. 공고 기준은 2026-01-01 이후예요.", result["steps"][0]["action"])
        self.assertNotIn("2026-09월", self.baseline["steps"][2]["action"])

    def test_sensitive_registration_number_is_absent_from_every_response_string(self):
        for field, expected, actual in [
            ("registration_number", "123-45-67890", "999-88-77777"),
            ("account_no", "12345678", "87654321"),
            ("phone_number", "010-" + "1234-5678", "010-" + "5555-9999"),
            ("resident_registration_number", "900101-" + "1234567", "900101-" + "7654321"),
        ]:
            with self.subTest(field=field):
                rules, check = _data()
                rules["rules"] = [rules["rules"][1]]
                rules["rules"][0]["field"] = field
                check["items"] = [check["items"][1]]
                check["items"][0]["compared_values"] = {"expected": expected, "actual": actual}
                with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
                    result = repair_plan.build_plan(check, rules)
                rendered = json.dumps(result, ensure_ascii=False)
                self.assertNotIn(expected, rendered)
                self.assertNotIn(actual, rendered)
                self.assertIn("값이 서로 다릅니다", rendered)

    def test_sensitive_format_without_field_name_is_hidden(self):
        self.assertTrue(repair_plan._sensitive_comparison("other", {"actual": "010-" + "1234-5678"}))
        self.assertFalse(repair_plan._sensitive_comparison("opened_on", {"actual": "2026-09-15"}))

    def test_completed_action_claims_are_rejected_in_every_ai_field(self):
        claims = (
            "필요한 경우 업로드 및 수정을 수행했습니다.", "서류 처리를 완료했습니다.",
            "서류를 제출했습니다.", "서류를 업로드했습니다.", "값을 수정했습니다.",
            "서류를 교체했습니다.", "증명서를 발급했습니다.", "보완을 진행했습니다.",
            "문제를 해결했습니다.", "대신 처리했습니다.", "작업이 되었습니다.",
            "서류를 확인하셨습니다.", "발급받았습니다.", "신청을 대행합니다.",
        )
        for claim in claims:
            for target in ("summary", "reason", "action"):
                with self.subTest(claim=claim, target=target):
                    proposal = _proposal(self.baseline)
                    if target == "summary":
                        proposal["summary"] = claim
                    else:
                        proposal["steps"][0][target] = claim
                    valid, reason, _ = repair_plan._validation_result(
                        proposal, self.baseline["steps"],
                        {step["item_id"]: (step["title"].split()[0],)
                         for step in self.baseline["steps"]})
                    self.assertFalse(valid)
                    self.assertEqual(reason, "completed_action")
        self._invalid(lambda p: p.update(summary="필요한 경우 업로드 및 수정을 수행했습니다."))

    def test_current_state_and_previous_accepted_text_are_not_false_positives(self):
        normal = (
            "서류가 없습니다.", "신청 정보와 서류 값이 다릅니다.",
            "서류 날짜가 공고 기준에 맞지 않습니다.", "필수 서류가 아직 연결되지 않았습니다.",
            "주민등록초본을 발급받아 업로드하세요.",
            "공고 기준은 2026년 9월입니다. 기준에 맞는 새 주민등록초본으로 교체하세요.",
            "서류 날짜가 공고 기준에 맞지 않아 주민등록초본을 교체해야 함",
            "응시확인서의 성명 값이 가상신청자와 다른이름으로 다릅니다.",
        )
        for sentence in normal:
            with self.subTest(sentence=sentence):
                self.assertFalse(repair_plan._claims_completed_action(sentence))
        proposal = _proposal(self.baseline)
        proposal["summary"] = "서류 날짜가 공고 기준에 맞지 않아 주민등록초본을 교체해야 함"
        result, _ = self._run_mock(proposal)
        self.assertEqual(result["source"], "ai")

    def test_summary_length_sentence_and_list_constraints(self):
        for summary in ("가" * 81, "첫째 항목입니다. 둘째 항목입니다.",
                        "- 누락\n- 불일치", "1. 누락 2. 불일치", "누락; 불일치"):
            with self.subTest(summary=summary):
                self._invalid(lambda p: p.update(summary=summary))

    def test_valid_polished_action_keeps_fixed_evidence(self):
        proposal = _proposal(self.baseline)
        proposal["summary"] = "먼저 누락 서류를 준비하고 확인할 조건을 살펴보세요."
        proposal["steps"][0]["action"] = "응시확인서를 발급받은 뒤 업로드해 주세요."
        result, calls = self._run_mock(proposal)
        self.assertEqual(calls, 1)
        self.assertEqual(result["source"], "ai")
        self.assertEqual(result["steps"][0]["evidence"], self.baseline["steps"][0]["evidence"])

    def test_prompt_requests_steps_key_without_combined_key(self):
        with (patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1"}),
              patch.object(repair_plan.ai_runtime, "phase", return_value="ready"),
              patch.object(repair_plan.retrieval, "_model_location_is_allowed", return_value=True),
              patch.object(repair_plan, "_available_model", return_value="qwen3:1.7b"),
              patch.object(repair_plan.local_ai, "_request", return_value=_reply(_proposal(self.baseline))) as request):
            repair_plan.build_plan(self.check, self.rule_set)
        prompt = request.call_args.args[1]["messages"][1]["content"]
        system = request.call_args.args[1]["messages"][0]["content"]
        self.assertIn("최상위 키는 정확히 summary와 steps", prompt)
        self.assertIn('"steps":[', prompt)
        self.assertIn("summary와 reason은 각각 짧은 한 문장", prompt)
        self.assertIn("좋은 예:", prompt)
        self.assertIn("나쁜 예:", prompt)
        self.assertIn("이미 한 일을 쓰지 말고", system)
        self.assertEqual(request.call_args.args[1]["options"]["num_predict"], 500)

    def test_combined_key_still_falls_back(self):
        proposal = _proposal(self.baseline)
        proposal["item_id/reason/action"] = proposal.pop("steps")
        self._invalid(lambda p: (p.clear(), p.update(proposal)))

    def test_forbidden_conclusion_falls_back(self):
        for text in ("이 신청은 선정 가능합니다.", "승인 후 지원 가능합니다.", "자격 미달로 탈락입니다."):
            with self.subTest(text=text):
                self._invalid(lambda p: p.update(summary=text))

    def test_unknown_item_id_falls_back(self):
        self._invalid(lambda p: p["steps"][0].update(item_id="invented"))

    def test_missing_item_falls_back(self):
        self._invalid(lambda p: p["steps"].pop())

    def test_category_order_violation_falls_back(self):
        self._invalid(lambda p: p["steps"].reverse())

    def test_invented_number_falls_back(self):
        for text in ("7일 뒤 다시 제출하세요.", "약7일 뒤 다시 제출하세요."):
            with self.subTest(text=text):
                self._invalid(lambda p: p.update(summary=text))

    def test_model_cannot_write_citation_or_page(self):
        self._invalid(lambda p: p.update(summary="공고문 「없는 문장」(1쪽)을 확인하세요."))

    def test_document_name_removed_from_action_falls_back(self):
        self._invalid(lambda p: p["steps"][0].update(action="서류를 발급받아 업로드하세요."))

    def test_timeout_and_exception_fall_back(self):
        for error, reason in ((TimeoutError(), "timeout"), (OSError("offline"), "unavailable")):
            with self.subTest(error=type(error).__name__):
                result, calls = self._run_mock(error=error)
                self.assertEqual(calls, 1)
                self.assertEqual(result["source"], "rule")
                self.assertEqual(result["fallback_reason"], reason)
                self.assertEqual(result["steps"], self.baseline["steps"])

    def test_ai_off_uses_rules(self):
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}), patch.object(
                repair_plan.local_ai, "_request") as request:
            result = repair_plan.build_plan(self.check, self.rule_set)
        request.assert_not_called()
        self.assertEqual(result["source"], "rule")
        self.assertEqual(result["fallback_reason"], "disabled")
        self.assertEqual(self.check, self.original)

    def test_optional_endpoint_uses_latest_check_without_writing_it(self):
        from backend.app import main
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {
                "G_CHECK_REPAIR_PLAN": "1", "G_CHECK_LOCAL_AI": "0", "G_CHECK_ENABLE_LOCAL_APPROVAL": "0"}):
            importlib.reload(main)
            try:
                with patch.object(main, "DB_PATH", Path(temporary) / "isolated.sqlite3"):
                    with main._db() as db:
                        rows = (
                            ("notices", "id", {"notice_id": "synthetic-notice", "approval_status": "approved",
                                               "check_supported": True, "rules_version": "synthetic-v1"}),
                            ("rule_sets", "notice_id", self.rule_set),
                            ("applications", "id", {"application_id": "synthetic-application",
                                                    "notice_id": "synthetic-notice",
                                                    "latest_check_id": "synthetic-check"}),
                        )
                        for table, key, record in rows:
                            db.execute(f"INSERT INTO {table} ({key}, payload, updated_at) VALUES (?, ?, ?)",
                                       ("synthetic-notice" if table != "applications" else "synthetic-application",
                                        json.dumps(record, ensure_ascii=False), "synthetic"))
                        db.execute("INSERT INTO checks (id, application_id, payload, created_at) VALUES (?, ?, ?, ?)",
                                   ("synthetic-check", "synthetic-application",
                                    json.dumps(self.check, ensure_ascii=False), "synthetic"))
                    with TestClient(main.app) as client:
                        url = "/api/applications/synthetic-application/repair-plan"
                        before = client.get("/api/checks/synthetic-check").json()
                        response = client.post(url)
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(response.json(), self.baseline)
                        self.assertEqual(client.get("/api/checks/synthetic-check").json(), before)
                        self.assertEqual(client.post("/api/applications/absent/repair-plan").status_code, 404)
            finally:
                with patch.dict(os.environ, {"G_CHECK_REPAIR_PLAN": "0"}):
                    importlib.reload(main)
        with TestClient(main.app) as client:
            self.assertEqual(client.post("/api/applications/absent/repair-plan").status_code, 404)


if __name__ == "__main__":
    unittest.main()
