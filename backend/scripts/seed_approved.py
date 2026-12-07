"""Build a fresh release DB from human review records through the approval API.

This script is intentionally separate from normal startup. Never use the example
record as evidence of a completed human review.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


REQUIRED_FIELDS = {
    "notice_id", "reviewers", "reviewed_on", "review_note", "candidate_sha256", "source_sha256",
}


def run(records_path: Path, database_path: Path) -> None:
    records = json.loads(records_path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not records:
        raise ValueError("검토 기록은 하나 이상의 객체를 담은 JSON 배열이어야 합니다.")
    ids = []
    for record in records:
        if not isinstance(record, dict) or set(record) != REQUIRED_FIELDS or not isinstance(record["notice_id"], str):
            raise ValueError("검토 기록의 필드 이름과 notice_id를 확인해주세요.")
        ids.append(record["notice_id"])
    if len(ids) != len(set(ids)):
        raise ValueError("한 공고의 검토 기록이 중복됐습니다.")

    destination = database_path.resolve()
    if destination.exists():
        raise FileExistsError(f"기존 DB를 덮어쓰지 않습니다: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    from backend.app import main

    with tempfile.TemporaryDirectory(prefix="g-check-approved-", dir=destination.parent) as temporary:
        working = Path(temporary) / "working.sqlite3"
        snapshot = Path(temporary) / "approved.sqlite3"
        with patch.object(main, "DB_PATH", working), \
                patch.dict(os.environ, {"G_CHECK_ENABLE_LOCAL_APPROVAL": "1"}), \
                TestClient(main.app) as client:
            for record in records:
                notice_id = record["notice_id"]
                response = client.post(f"/api/admin/notices/{notice_id}/approve", json={
                    key: value for key, value in record.items() if key != "notice_id"
                })
                if response.status_code != 200:
                    raise ValueError(f"{notice_id}: 승인 검증 실패 HTTP {response.status_code}: {response.text}")

        # SQLite backup includes committed data without depending on WAL sidecars.
        with sqlite3.connect(working) as source, sqlite3.connect(snapshot) as target:
            source.backup(target)
        if destination.exists():
            raise FileExistsError(f"검증 중 DB가 생성되어 덮어쓰지 않습니다: {destination}")
        os.replace(snapshot, destination)
    print(f"검토 기록 {len(records)}건을 검증해 새 DB를 만들었습니다: {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="사람 검토 기록으로 새 승인 DB 만들기")
    parser.add_argument("--records", type=Path, required=True, help="검토 기록 JSON 경로")
    parser.add_argument("--database", type=Path, required=True, help="아직 존재하지 않는 출력 SQLite 경로")
    args = parser.parse_args()
    run(args.records, args.database)
