"""Approved-rule search tests use a disposable DB and no approval API calls."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from backend.app import local_ai, main, paths, retrieval


class RetrievalTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db_path = Path(temporary.name) / "source.sqlite3"
        self.index_path = Path(temporary.name) / "index.sqlite3"
        for target, name, value in ((main, "DB_PATH", self.db_path),
                                    (paths, "DB_PATH", self.db_path),
                                    (retrieval, "INDEX_DB_PATH", self.index_path)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        with closing(sqlite3.connect(self.db_path)) as db:
            with db:
                db.execute("CREATE TABLE notices (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
                db.execute("CREATE TABLE rule_sets (notice_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    def store(self, notice_id="synthetic-approved", version="v1", approved=True, rules=None):
        rules = rules or [
            {"rule_id": "tax", "kind": "manual_review", "review_message": "국세 완납증명서 확인",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 3, "quote": "국세 완납증명서 제출"}},
            {"rule_id": "quote", "kind": "manual_review", "review_message": "견적서 확인",
             "notice_evidence": {"file_name": "synthetic.pdf", "page": 4, "quote": "견적서 제출"}},
        ]
        notice = {"notice_id": notice_id, "approval_status": "approved" if approved else "draft",
                  "check_supported": approved, "rules_version": version}
        rule_set = {"approval_status": "approved" if approved else "draft", "version": version, "rules": rules}
        with closing(sqlite3.connect(self.db_path)) as db:
            with db:
                db.execute("INSERT OR REPLACE INTO notices (id, payload) VALUES (?, ?)",
                           (notice_id, json.dumps(notice, ensure_ascii=False)))
                db.execute("INSERT OR REPLACE INTO rule_sets (notice_id, payload) VALUES (?, ?)",
                           (notice_id, json.dumps(rule_set, ensure_ascii=False)))

    def test_only_approved_rules_are_indexed_and_quotes_are_unchanged(self):
        self.store("draft", approved=False)
        with patch.object(retrieval, "_embed") as embed:
            self.assertEqual(retrieval.index_approved_rules("draft")["reason"], "not_approved")
            self.assertEqual(retrieval.search_rules("draft", "국세")["items"], [])
            embed.assert_not_called()
        self.store()
        with patch.object(retrieval, "_embed", side_effect=[[[1.0, 0.0], [0.0, 1.0]], [[1.0, 0.0]]]) as embed:
            self.assertTrue(retrieval.index_approved_rules("synthetic-approved")["indexed"])
            found = retrieval.search_rules("synthetic-approved", "국세", top_k=1)
            self.assertEqual(found, {"items": [{"rule_id": "tax", "quote": "국세 완납증명서 제출",
                                               "page": 3, "score": 1.0}], "reason": None})
            self.assertEqual(embed.call_count, 2)

    def test_same_version_skips_reindex_and_changed_version_reindexes(self):
        self.store()
        with patch.object(retrieval, "_embed", return_value=[[1.0, 0.0], [0.0, 1.0]]) as embed:
            self.assertTrue(retrieval.index_approved_rules("synthetic-approved")["indexed"])
            self.assertFalse(retrieval.index_approved_rules("synthetic-approved")["indexed"])
            self.assertEqual(embed.call_count, 1)
            self.store(version="v2")
            changed = retrieval.index_approved_rules("synthetic-approved")
            self.assertTrue(changed["indexed"])
            self.assertEqual(changed["rule_version"], "v2")
            self.assertEqual(embed.call_count, 2)

    def test_embedding_failure_returns_empty_result_and_reason(self):
        self.store()
        with patch.object(retrieval, "_embed", side_effect=retrieval.EmbeddingUnavailable):
            self.assertEqual(retrieval.index_approved_rules("synthetic-approved")["reason"],
                             "embedding_unavailable")
            self.assertEqual(retrieval.search_rules("synthetic-approved", "국세"),
                             {"items": [], "reason": "embedding_unavailable"})
        with patch.object(retrieval, "_embed", side_effect=[[[1.0, 0.0], [0.0, 1.0]],
                                                         retrieval.EmbeddingUnavailable]):
            self.assertTrue(retrieval.index_approved_rules("synthetic-approved")["indexed"])
            self.assertEqual(retrieval.search_rules("synthetic-approved", "국세"),
                             {"items": [], "reason": "embedding_unavailable"})

    def test_real_bge_m3_five_questions_top_three(self):
        """Live model check; skip when project-local Ollama is not running."""
        model_dir = main.PROJECT_ROOT / "models/ollama"
        with patch.dict(os.environ, {"OLLAMA_MODELS": str(model_dir)}):
            try:
                tags = local_ai._request("/api/tags", timeout=2)
            except (OSError, ValueError, RuntimeError):
                self.skipTest("127.0.0.1:11434의 프로젝트 전용 Ollama 서버가 실행 중이지 않음")
            if not any(item.get("name") in {"bge-m3", "bge-m3:latest"} and not item.get("remote_model")
                       for item in tags.get("models", [])):
                self.skipTest("프로젝트 전용 Ollama 서버에 로컬 bge-m3가 없음")
            candidate = json.loads((main.PROJECT_ROOT / "data/public/changwon_2026h2_rule_candidate.json")
                                   .read_text(encoding="utf-8"))
            rules = [{"rule_id": rule["rule_id"], "kind": rule["kind"],
                      "review_message": rule.get("review_message"),
                      "notice_evidence": {"file_name": rule.get("source_file") or candidate["source_file"],
                                          "page": rule["page"], "quote": rule["quote"]}}
                     for rule in candidate["rules"] if rule.get("phase", "application") == "application"]
            self.store(rules=rules)
            questions = [
                ("국세 완납증명서는 왜 필요한가요?", "changwon-national-tax"),
                ("사업자등록증을 제출해야 하나요?", "changwon-business-registration"),
                ("시설개선비 지원금은 얼마까지 받을 수 있나요?", "changwon-budget"),
                ("옥외간판 신고 허가를 받지 않으면 지원받을 수 있나요?", "changwon-sign-permit-required"),
                ("필수 서류를 빠뜨리면 심사에서 제외되나요?", "changwon-missing-excluded"),
            ]
            for question, expected in questions:
                with self.subTest(question=question):
                    result = retrieval.search_rules("synthetic-approved", question)
                    self.assertIsNone(result["reason"])
                    self.assertIn(expected, [item["rule_id"] for item in result["items"]])


if __name__ == "__main__":
    unittest.main()
