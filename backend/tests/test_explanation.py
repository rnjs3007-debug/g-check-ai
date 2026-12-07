"""Explanation tests never call approval APIs or change check decisions."""

from __future__ import annotations

import copy
import json
import os
import unittest
from unittest.mock import patch

from backend.app import explanation, local_ai, main


RULES = [{"rule_id": "tax", "quote": "⑦ 국세 완납증명서를 제출한다.", "page": 3, "score": 0.9}]
CHECK = {"rule_id": "changwon-national-tax", "item_name": "국세 완납증명서", "status": "missing",
         "next_action": "해당 자료를 올려주세요.",
         "message": "필수 자료가 없습니다.", "compared_values": {"private": "not for model"}}


def answer(text: str) -> dict:
    return {"message": {"content": json.dumps({"text": text}, ensure_ascii=False)}}


class ExplanationTest(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1",
                                        "OLLAMA_MODELS": str(main.PROJECT_ROOT / "models/ollama")})
        settings.start()
        self.addCleanup(settings.stop)
        self.context = explanation.build_context(CHECK, RULES)

    def test_normal_generation_and_literal_citation(self):
        self.assertEqual(set(self.context), {"status", "item_name", "next_action", "rules"})
        self.assertEqual(self.context["rules"], [{"quote": RULES[0]["quote"], "page": 3}])
        text = "국세 완납증명서가 누락입니다. 공고 근거는 「⑦ 국세 완납증명서를 제출한다.」(3쪽)입니다. 해당 자료를 올려주세요."
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:4b"}]}, answer(text)]) as request:
            result = explanation.generate_explanation(self.context)
        self.assertEqual((result["source"], result["model"], result["citation_verified"]),
                         ("llm", "qwen3:4b", True))
        self.assertEqual(result["text"], text)
        self.assertIsNone(result["fallback_reason"])
        self.assertGreaterEqual(result["elapsed_ms"], 0)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args.args[1]["keep_alive"], "30m")

    def test_default_and_environment_override(self):
        self.assertEqual(explanation.DEFAULT_MODEL, "qwen3:1.7b")
        with patch.object(local_ai, "_request", return_value={"models": [
                {"name": "qwen3:1.7b"}, {"name": "qwen3:4b"}]}):
            self.assertEqual(explanation._available_model(2), "qwen3:1.7b")
            with patch.dict(os.environ, {"G_CHECK_EXPLANATION_MODEL": "qwen3:4b"}):
                self.assertEqual(explanation._available_model(2), "qwen3:4b")

    def test_invalid_citation_retries_once_then_falls_back(self):
        wrong = "국세 완납증명서가 누락됐습니다. 「없는 제출 조건」(3쪽)을 확인해 주세요."
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:4b"}]}, answer(wrong), answer(wrong)]) as request:
            result = explanation.generate_explanation(self.context)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(result["source"], "fallback")
        self.assertEqual(result["fallback_reason"], "validation_failed")
        self.assertFalse(result["citation_verified"])
        self.assertEqual(result["text"],
                         "국세 완납증명서가 누락입니다. 공고 근거는 「⑦ 국세 완납증명서를 제출한다.」(3쪽)입니다. 해당 자료를 올려주세요.")
        self.assertFalse(explanation.validate_citations(wrong, RULES))
        self.assertFalse(explanation.validate_citations("「국세 완납증명서」(2쪽)", RULES))

    def test_disabled_llm_uses_fallback_without_network(self):
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}), patch.object(local_ai, "_request") as request:
            result = explanation.generate_explanation(self.context)
        request.assert_not_called()
        self.assertEqual((result["source"], result["model"], result["citation_verified"]),
                         ("fallback", None, False))
        self.assertEqual(result["fallback_reason"], "disabled")

    def test_timeout_uses_fallback(self):
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:4b"}]}, TimeoutError("local timeout")]):
            result = explanation.generate_explanation(self.context)
        self.assertEqual(result["source"], "fallback")
        self.assertEqual(result["model"], "qwen3:4b")
        self.assertFalse(result["citation_verified"])
        self.assertEqual(result["fallback_reason"], "timeout")

    def test_missing_primary_uses_local_backup_and_missing_both_falls_back(self):
        text = "국세 완납증명서가 누락입니다. 공고 근거는 「⑦ 국세 완납증명서를 제출한다.」(3쪽)입니다. 해당 자료를 올려주세요."
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:1.7b"}]}, answer(text)]) as request:
            result = explanation.generate_explanation(self.context)
        self.assertEqual((result["source"], result["model"]), ("llm", "qwen3:1.7b"))
        self.assertEqual(request.call_args.args[1]["model"], "qwen3:1.7b")
        with patch.object(local_ai, "_request", return_value={"models": []}) as request:
            missing = explanation.generate_explanation(self.context)
        self.assertEqual(missing["source"], "fallback")
        self.assertEqual(missing["fallback_reason"], "model_missing")
        self.assertEqual(request.call_count, 1)

    def test_check_status_is_unchanged(self):
        original = copy.deepcopy(CHECK)
        context = explanation.build_context(CHECK, RULES)
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}):
            explanation.generate_explanation(context)
        self.assertEqual(CHECK, original)
        self.assertEqual(context["status"], "missing")

    def test_templates_use_one_literal_quote_and_no_action_for_ok(self):
        quote = "응시확인서 성명은 신청자 성명과 일치해야 한다."
        rules = [{"quote": quote, "page": 1}]
        for status, label in (("missing", "누락"), ("mismatch", "불일치"),
                              ("needs_review", "확인 필요"), ("ok", None)):
            with self.subTest(status=status):
                context = explanation.build_context({"status": status, "item_name": quote,
                    "next_action": "두 값을 대조해 주세요."}, rules)
                self.assertEqual(context["item_name"], "응시확인서 성명")
                text = explanation.fallback_explanation(context, rules)
                lead = ("응시확인서 성명이 확인되었습니다." if status == "ok" else
                        f"응시확인서 성명이 {label}입니다.")
                self.assertEqual(text, lead + f" 공고 근거는 「{quote}」(1쪽)입니다." +
                                 ("" if status == "ok" else " 두 값을 대조해 주세요."))
                self.assertEqual(text.count(quote), 1)
                self.assertTrue(explanation.validate_citations(text, rules))

    def test_repeated_quote_from_model_falls_back_to_clean_template(self):
        quote = "응시확인서 성명은 신청자 성명과 일치해야 한다."
        context = explanation.build_context({"status": "mismatch", "item_name": quote,
            "next_action": "두 값을 대조해 주세요."}, [{"quote": quote, "page": 1}])
        broken = f"{quote}가 불일치하여 「{quote}」(1쪽)를 확인해 주세요."
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:1.7b"}]}, answer(broken), answer(broken)]) as request:
            result = explanation.generate_explanation(context)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(result["source"], "fallback")
        self.assertEqual(result["text"].count(quote), 1)
        self.assertNotIn("한다.가", result["text"])

    def test_ok_model_response_has_no_follow_up_instruction(self):
        quote = "응시일은 2026-01-01 이후여야 한다."
        context = explanation.build_context({"status": "ok", "item_name": quote,
            "next_action": "추가 조치가 없습니다."}, [{"quote": quote, "page": 1}])
        text = f"응시일이 확인되었습니다. 공고 근거는 「{quote}」(1쪽)입니다."
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:1.7b"}]}, answer(text)]):
            result = explanation.generate_explanation(context)
        self.assertEqual(result["source"], "llm")
        self.assertTrue(result["citation_verified"])
        self.assertEqual(result["text"], text)
        self.assertNotIn("확인해 주세요", result["text"])

    def test_numeric_change_outside_citation_is_rejected(self):
        check = {"status": "mismatch", "item_name": "지원금 한도 200만원"}
        rules = [{"quote": "지원금 최대 200만원", "page": 2}]
        context = explanation.build_context(check, rules)
        bad = answer("지원금 한도 2: 200만원: 불일치. 「지원금 최대 200만원」(2쪽)를 확인하세요.")
        with patch.object(local_ai, "_request", side_effect=[
            {"models": [{"name": "qwen3:4b"}]}, bad, bad]):
            result = explanation.generate_explanation(context)
        self.assertEqual(result["source"], "fallback")
        self.assertFalse(result["citation_verified"])

    def test_live_model_availability_or_skip_with_reason(self):
        try:
            tags = local_ai._request("/api/tags", timeout=2)
        except (OSError, ValueError, RuntimeError):
            self.skipTest("127.0.0.1:11434의 로컬 Ollama 서버가 실행 중이지 않음")
        names = {item.get("name") for item in tags.get("models", []) if not item.get("remote_model")}
        if not names.intersection({"qwen3:4b", "qwen3:1.7b"}):
            self.skipTest("프로젝트 로컬 Ollama 서버에 qwen3:4b와 qwen3:1.7b가 없음")
        self.assertIn(explanation._available_model(2), names)


if __name__ == "__main__":
    unittest.main()
