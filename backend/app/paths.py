"""Shared project paths and public candidate names, without application imports."""

from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def project_path(env_name: str, default: str) -> Path:
    path = Path(os.getenv(env_name, default))
    return path if path.is_absolute() else PROJECT_ROOT / path


DB_PATH = project_path("G_CHECK_DATABASE_PATH", "runtime/g-check.sqlite3")
UPLOAD_DIR = project_path("G_CHECK_UPLOAD_DIR", "uploads")
RULE_CANDIDATES = {
    "jinju-2026-youth-exam-fee": "jinju_2026_rule_candidate.json",
    "changwon-2026-environment": "changwon_2026_rule_candidate.json",
    "changwon-2026h2-environment": "changwon_2026h2_rule_candidate.json",
}
