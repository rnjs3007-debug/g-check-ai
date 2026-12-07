"""Startup warmup and fallback diagnostics use mocked Ollama only."""

from __future__ import annotations

import os
import time
import unittest
from unittest.mock import patch

from backend.app import ai_runtime, explanation, local_ai, main


CONTEXT = explanation.build_context(
    {"status": "missing", "item_name": "응시확인서", "next_action": "자료를 올려주세요."},
    [{"quote": "① 응시확인서를 제출한다.", "page": 1}],
)
RULE = {"quote": "① 응시확인서를 제출한다.", "page": 1,
        "next_action": "응시확인서를 확인하세요."}


class AiRuntimeTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("_state", None), ("_failure_reason", None)):
            setting = patch.object(ai_runtime, name, value)
            setting.start()
            self.addCleanup(setting.stop)
        environment = patch.dict(os.environ, {
            "G_CHECK_LOCAL_AI": "1", "OLLAMA_MODELS": str(main.PROJECT_ROOT / "models/ollama"),
            "G_CHECK_EXPLANATION_MODEL": "qwen3:1.7b",
        })
        environment.start()
        self.addCleanup(environment.stop)

    def test_background_warmup_loads_both_models_and_reports_ready(self):
        calls = []

        def request(path, payload=None, timeout=3):
            calls.append((path, payload))
            if path == "/api/tags":
                return {"models": [{"name": "qwen3:1.7b"}, {"name": "bge-m3:latest"}]}
            if path == "/api/chat":
                return {"message": {"content": "안녕하세요."}}
            if path == "/api/embed":
                return {"embeddings": [[0.1, 0.2]]}
            if path == "/api/ps":
                return {"models": [{"name": "qwen3:1.7b"}, {"name": "bge-m3:latest"}]}
            raise AssertionError(path)

        with patch.object(ai_runtime.retrieval, "_model_location_is_allowed", return_value=True), \
                patch.object(local_ai, "_request", side_effect=request):
            worker = ai_runtime.start_warmup()
            self.assertIsNotNone(worker)
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive())
            self.assertEqual(ai_runtime.phase(), "ready")
            current = main.ai_status()
        self.assertEqual((current["state"], current["model"], current["loaded"]),
                         ("ready", "qwen3:1.7b", True))
        self.assertEqual([path for path, _ in calls[:3]], ["/api/tags", "/api/chat", "/api/embed"])
        self.assertTrue(all(payload["keep_alive"] == "30m" for path, payload in calls
                            if path in {"/api/chat", "/api/embed"}))

    def test_warmup_failure_and_missing_model_do_not_crash_server(self):
        with patch.object(ai_runtime.retrieval, "_model_location_is_allowed", return_value=True), \
                patch.object(local_ai, "_request", return_value={"models": []}):
            worker = ai_runtime.start_warmup()
            worker.join(timeout=2)
        self.assertEqual((ai_runtime.phase(), ai_runtime.failure_reason()),
                         ("unavailable", "model_missing"))
        with patch.object(ai_runtime.retrieval, "_model_location_is_allowed", return_value=True), \
                patch.object(local_ai, "_request", side_effect=[
                    {"models": [{"name": "qwen3:1.7b"}, {"name": "bge-m3"}]},
                    TimeoutError("slow model load")]):
            worker = ai_runtime.start_warmup()
            worker.join(timeout=2)
        self.assertEqual((ai_runtime.phase(), ai_runtime.failure_reason()),
                         ("unavailable", "timeout"))

    def test_warming_uses_immediate_explanation_and_guidance_fallback(self):
        with patch.object(ai_runtime, "phase", return_value="warming"), \
                patch.object(local_ai, "_request") as request:
            started = time.perf_counter()
            described = explanation.generate_explanation(CONTEXT)
            guided = explanation.generate_guidance(RULE)
            elapsed = time.perf_counter() - started
        request.assert_not_called()
        self.assertLess(elapsed, 0.2)
        self.assertEqual((described["source"], described["fallback_reason"]),
                         ("fallback", "warming"))
        self.assertEqual((guided["source"], guided["fallback_reason"]),
                         ("fallback", "warming"))

    def test_unavailable_reason_is_exposed_without_network(self):
        with patch.object(ai_runtime, "phase", return_value="unavailable"), \
                patch.object(ai_runtime, "failure_reason", return_value="model_missing"), \
                patch.object(local_ai, "_request") as request:
            result = explanation.generate_explanation(CONTEXT)
        request.assert_not_called()
        self.assertEqual(result["fallback_reason"], "model_missing")

    def test_embedding_request_keeps_model_loaded(self):
        with patch.object(local_ai, "_request", return_value={"embeddings": [[1.0, 0.0]]}) as request:
            self.assertEqual(ai_runtime.retrieval._embed(["합성 공고"]), [[1.0, 0.0]])
        self.assertEqual(request.call_args.args[1]["keep_alive"], "30m")

    def test_timeout_environment_and_legacy_alias(self):
        with patch.dict(os.environ, {"G_CHECK_EXPLAIN_TIMEOUT_SECONDS": "7"}):
            self.assertEqual(explanation._timeout_seconds(), 7)
        with patch.dict(os.environ, {"G_CHECK_EXPLAIN_TIMEOUT_SECONDS": "bad"}):
            self.assertEqual(explanation._timeout_seconds(), 20)
        with patch.dict(os.environ, {"G_CHECK_EXPLAIN_TIMEOUT_SECONDS": "",
                                     "G_CHECK_EXPLANATION_TIMEOUT_SECONDS": "12"}):
            self.assertEqual(explanation._timeout_seconds(), 20)
        with patch.dict(os.environ, {"G_CHECK_EXPLANATION_TIMEOUT_SECONDS": "12"}):
            os.environ.pop("G_CHECK_EXPLAIN_TIMEOUT_SECONDS", None)
            self.assertEqual(explanation._timeout_seconds(), 12)

    def test_disabled_startup_preserves_rule_fallback_and_skips_network(self):
        with patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"}), \
                patch.object(local_ai, "_request") as request:
            self.assertIsNone(ai_runtime.start_warmup())
            self.assertEqual(main.ai_status()["state"], "disabled")
            result = explanation.generate_explanation(CONTEXT)
        request.assert_not_called()
        self.assertEqual(result["fallback_reason"], "disabled")
        self.assertEqual(result["text"], explanation.fallback_explanation(CONTEXT, CONTEXT["rules"]))


if __name__ == "__main__":
    unittest.main()
