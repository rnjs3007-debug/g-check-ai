"""Bulk-delete local user data from an explicitly selected G-Check database.

The default is a read-only count. Public notices, approved rule sets, review
records, and the separate embedding index are outside this script's scope.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = (PROJECT_ROOT / "runtime/g-check.sqlite3").resolve()
USER_TABLES = ("checks", "notifications", "saved_notices", "applications", "jobs", "profiles")
UPLOAD_SUFFIXES = {".pdf", ".jpg", ".jpeg", ".png"}
DOCUMENT_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def purge(database: Path, uploads: Path, *, yes: bool = False,
          allow_default_db: bool = False) -> dict:
    """Return table/file counts; only --yes deletes, and only from explicit paths."""
    database = database.resolve()
    uploads = uploads.resolve()
    if os.path.normcase(str(database)) == os.path.normcase(str(DEFAULT_DB)) and not allow_default_db:
        raise ValueError("기본 DB는 --allow-default-db 없이는 처리하지 않습니다.")
    if not database.is_file():
        raise FileNotFoundError("지정한 SQLite DB가 없습니다.")
    if uploads.exists() and not uploads.is_dir():
        raise ValueError("업로드 경로는 폴더여야 합니다.")

    # URI mode prevents a typo from silently creating a new DB. Dry-run is read-only.
    connection = sqlite3.connect(database.as_uri() + ("?mode=rw" if yes else "?mode=ro"), uri=True)
    with closing(connection):
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        counts = {name: connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                  for name in USER_TABLES if name in tables}
        document_ids = set()
        if "jobs" in tables:
            for (payload_text,) in connection.execute("SELECT payload FROM jobs"):
                payload = json.loads(payload_text)
                if not isinstance(payload, dict):
                    raise ValueError("작업 기록 형식을 읽을 수 없어 삭제를 중단했습니다.")
                document_id = payload.get("document_id")
                if isinstance(document_id, str) and DOCUMENT_ID.fullmatch(document_id):
                    document_ids.add(document_id.lower())
        files = sorted((item for item in uploads.iterdir()
                        if item.is_file() and not item.is_symlink()
                        and item.suffix.lower() in UPLOAD_SUFFIXES
                        and item.stem.lower() in document_ids), key=lambda item: item.name) if uploads.is_dir() else []
        result = {"mode": "delete" if yes else "dry-run", "rows": counts, "upload_files": len(files)}
        if yes:
            with connection:
                for name in USER_TABLES:
                    if name in tables:
                        connection.execute(f"DELETE FROM {name}")
            for item in files:
                item.unlink()
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description="로컬 사용자 데이터 일괄 삭제 (기본: 건수만 확인)")
    parser.add_argument("--database", type=Path, required=True, help="대상 SQLite DB 파일")
    parser.add_argument("--uploads", type=Path, required=True, help="대상 업로드 폴더")
    parser.add_argument("--yes", action="store_true", help="사용자 행과 연결된 업로드 원본을 실제 삭제")
    parser.add_argument("--allow-default-db", action="store_true", help="기본 DB 경로 보호 해제")
    args = parser.parse_args()
    try:
        result = purge(args.database, args.uploads, yes=args.yes,
                       allow_default_db=args.allow_default_db)
    except (OSError, sqlite3.Error, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"오류: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
