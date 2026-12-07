"""Purge tests use only disposable SQLite files and fictional uploads."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend.scripts.purge_user_data import DEFAULT_DB, USER_TABLES, purge


class PurgeUserDataTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / "synthetic.sqlite3"
        self.uploads = self.root / "uploads"
        self.uploads.mkdir()
        self.document_id = "11111111-1111-4111-8111-111111111111"
        self.upload = self.uploads / f"{self.document_id}.pdf"
        self.upload.write_bytes(b"synthetic pdf")
        self.unrelated = self.uploads / "unrelated.pdf"
        self.unrelated.write_bytes(b"unrelated")
        with closing(sqlite3.connect(self.database)) as db:
            with db:
                for name in USER_TABLES:
                    db.execute(f"CREATE TABLE {name} (payload TEXT)")
                    db.execute(f"INSERT INTO {name} VALUES (?)", (json.dumps({"document_id": self.document_id}),))
                for name in ("notices", "rule_sets", "rule_index_state", "rule_embeddings"):
                    db.execute(f"CREATE TABLE {name} (payload TEXT)")
                    db.execute(f"INSERT INTO {name} VALUES (?)", (json.dumps({"approval_status": "approved"}),))

    def test_dry_run_preserves_user_data_and_approved_records(self):
        result = purge(self.database, self.uploads)
        self.assertEqual(result["mode"], "dry-run")
        self.assertEqual(result["rows"], {name: 1 for name in USER_TABLES})
        self.assertEqual(result["upload_files"], 1)
        self.assertTrue(self.upload.exists())
        with closing(sqlite3.connect(self.database)) as db:
            self.assertTrue(all(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == 1
                                for name in (*USER_TABLES, "notices", "rule_sets", "rule_index_state", "rule_embeddings")))

    def test_yes_deletes_only_user_data_and_referenced_upload(self):
        result = purge(self.database, self.uploads, yes=True)
        self.assertEqual(result["mode"], "delete")
        self.assertEqual(result["upload_files"], 1)
        self.assertFalse(self.upload.exists())
        self.assertTrue(self.unrelated.exists())
        with closing(sqlite3.connect(self.database)) as db:
            self.assertTrue(all(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == 0
                                for name in USER_TABLES))
            self.assertTrue(all(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == 1
                                for name in ("notices", "rule_sets", "rule_index_state", "rule_embeddings")))

    def test_default_database_is_rejected_before_open(self):
        with self.assertRaisesRegex(ValueError, "기본 DB"):
            purge(DEFAULT_DB, self.uploads, yes=True)


if __name__ == "__main__":
    unittest.main()
