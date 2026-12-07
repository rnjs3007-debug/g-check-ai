"""Local semantic search over approved rules; never makes eligibility decisions."""

from __future__ import annotations

import json
import hashlib
import math
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from . import local_ai, paths


MODEL = "bge-m3"
INDEX_DB_PATH = paths.PROJECT_ROOT / "runtime/rule-search.sqlite3"
MODEL_DIR = paths.PROJECT_ROOT / "models/ollama"


class EmbeddingUnavailable(Exception):
    pass


def _model_location_is_allowed() -> bool:
    configured = os.getenv("OLLAMA_MODELS")
    if not configured:
        return False
    path = Path(configured)
    if not path.is_absolute():
        path = paths.PROJECT_ROOT / path
    return path.resolve() == MODEL_DIR.resolve()


def _embed(texts: list[str]) -> list[list[float]]:
    if not _model_location_is_allowed():
        raise EmbeddingUnavailable("OLLAMA_MODELS must point to project models/ollama")
    try:
        response = local_ai._request("/api/embed", {"model": MODEL, "input": texts,
                                                   "keep_alive": local_ai.KEEP_ALIVE}, timeout=90)
        vectors = response["embeddings"]
        if (not isinstance(vectors, list) or len(vectors) != len(texts)
                or not vectors or not all(isinstance(vector, list) and vector for vector in vectors)):
            raise ValueError("Invalid embeddings")
        width = len(vectors[0])
        result = [[float(value) for value in vector] for vector in vectors]
        if any(len(vector) != width or not all(math.isfinite(value) for value in vector)
               or math.sqrt(sum(value * value for value in vector)) == 0 for vector in result):
            raise ValueError("Invalid embedding values")
        return result
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError) as exc:
        raise EmbeddingUnavailable("bge-m3 embedding unavailable") from exc


def _approved_rules(notice_id: str) -> tuple[str, list[dict]] | None:
    if not paths.DB_PATH.is_file():
        return None
    with closing(sqlite3.connect(f"file:{paths.DB_PATH.resolve().as_posix()}?mode=ro", uri=True)) as connection:
        notice_row = connection.execute("SELECT payload FROM notices WHERE id = ?", (notice_id,)).fetchone()
        rules_row = connection.execute("SELECT payload FROM rule_sets WHERE notice_id = ?", (notice_id,)).fetchone()
    if not notice_row or not rules_row:
        return None
    notice, rule_set = json.loads(notice_row[0]), json.loads(rules_row[0])
    version = rule_set.get("version")
    if (notice.get("approval_status") != "approved" or not notice.get("check_supported")
            or rule_set.get("approval_status") != "approved" or not version
            or notice.get("rules_version") != version):
        return None
    candidate_name = paths.RULE_CANDIDATES.get(notice_id)
    candidate_hash = rule_set.get("candidate_sha256")
    if candidate_hash:
        candidate_path = paths.PROJECT_ROOT / "data/public" / candidate_name if candidate_name else None
        if (candidate_path is None or not candidate_path.is_file()
                or hashlib.sha256(candidate_path.read_bytes()).hexdigest() != candidate_hash):
            return None
    rules = rule_set.get("rules") or []
    if not rules or any(not rule.get("rule_id") or not isinstance(rule.get("notice_evidence"), dict)
                        or not isinstance(rule["notice_evidence"].get("quote"), str)
                        or not rule["notice_evidence"]["quote"]
                        or type(rule["notice_evidence"].get("page")) is not int
                        or rule["notice_evidence"]["page"] < 1 for rule in rules):
        return None
    return version, rules


def _index_connection() -> sqlite3.Connection:
    INDEX_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(INDEX_DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("CREATE TABLE IF NOT EXISTS rule_index_state ("
                       "notice_id TEXT PRIMARY KEY, rule_version TEXT NOT NULL, model TEXT NOT NULL)")
    connection.execute("CREATE TABLE IF NOT EXISTS rule_embeddings ("
                       "notice_id TEXT NOT NULL, rule_version TEXT NOT NULL, rule_id TEXT NOT NULL, "
                       "quote TEXT NOT NULL, page INTEGER NOT NULL, review_message TEXT, "
                       "embedding TEXT NOT NULL, PRIMARY KEY (notice_id, rule_id))")
    return connection


def index_approved_rules(notice_id: str) -> dict:
    approved = _approved_rules(notice_id)
    if approved is None:
        return {"indexed": False, "count": 0, "reason": "not_approved"}
    version, rules = approved
    with closing(_index_connection()) as connection:
        state = connection.execute("SELECT rule_version, model FROM rule_index_state WHERE notice_id = ?",
                                   (notice_id,)).fetchone()
        if state and state["rule_version"] == version and state["model"] == MODEL:
            count = connection.execute("SELECT COUNT(*) FROM rule_embeddings WHERE notice_id = ?", (notice_id,)).fetchone()[0]
            if count == len(rules):
                return {"indexed": False, "count": count, "rule_version": version, "reason": None}
        inputs = ["\n".join((rule["rule_id"], rule.get("review_message") or "",
                              rule["notice_evidence"]["quote"])) for rule in rules]
        try:
            vectors = _embed(inputs)
        except EmbeddingUnavailable:
            return {"indexed": False, "count": 0, "reason": "embedding_unavailable"}
        with connection:
            connection.execute("DELETE FROM rule_embeddings WHERE notice_id = ?", (notice_id,))
            connection.executemany(
                "INSERT INTO rule_embeddings (notice_id, rule_version, rule_id, quote, page, review_message, embedding) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(notice_id, version, rule["rule_id"], rule["notice_evidence"]["quote"],
                  rule["notice_evidence"]["page"], rule.get("review_message"), json.dumps(vector))
                 for rule, vector in zip(rules, vectors)],
            )
            connection.execute("INSERT INTO rule_index_state (notice_id, rule_version, model) VALUES (?, ?, ?) "
                               "ON CONFLICT(notice_id) DO UPDATE SET rule_version=excluded.rule_version, model=excluded.model",
                               (notice_id, version, MODEL))
    return {"indexed": True, "count": len(rules), "rule_version": version, "reason": None}


def search_rules(notice_id: str, query: str, top_k: int = 3) -> dict:
    if not isinstance(query, str) or not query.strip() or type(top_k) is not int or top_k < 1:
        return {"items": [], "reason": "invalid_query"}
    indexed = index_approved_rules(notice_id)
    if indexed["reason"]:
        return {"items": [], "reason": indexed["reason"]}
    try:
        query_vector = _embed([query.strip()])[0]
    except EmbeddingUnavailable:
        return {"items": [], "reason": "embedding_unavailable"}
    with closing(_index_connection()) as connection:
        rows = connection.execute("SELECT rule_id, quote, page, embedding FROM rule_embeddings "
                                  "WHERE notice_id = ? AND rule_version = ?",
                                  (notice_id, indexed["rule_version"])).fetchall()

    def score(row: sqlite3.Row) -> float:
        vector = json.loads(row["embedding"])
        if len(vector) != len(query_vector):
            return float("-inf")
        dot = sum(a * b for a, b in zip(vector, query_vector))
        norm = math.sqrt(sum(a * a for a in vector)) * math.sqrt(sum(b * b for b in query_vector))
        return dot / norm if norm else float("-inf")

    ranked = sorted(((score(row), row) for row in rows), key=lambda pair: (-pair[0], pair[1]["rule_id"]))
    return {"items": [{"rule_id": row["rule_id"], "quote": row["quote"], "page": row["page"],
                       "score": round(similarity, 6)} for similarity, row in ranked[:top_k]
                      if math.isfinite(similarity)], "reason": None}
