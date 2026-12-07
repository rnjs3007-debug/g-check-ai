"""Small local API for profile entry and asynchronous document extraction."""

from __future__ import annotations

import json
import hashlib
import os
import re
import sqlite3
import uuid
from contextlib import asynccontextmanager, closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from pypdf import PdfReader

from .extract import DATE_FIELDS, DOCUMENT_PATTERNS, ExtractionError, extract_document, normalize_date
from .rules import RuleSetNotReady, evaluate_rules
from .recommendations import is_current_notice, recommend, today_korea
from . import ai_runtime
from .explanation import build_context, generate_explanation, generate_guidance
from .paths import PROJECT_ROOT, DB_PATH, UPLOAD_DIR, RULE_CANDIDATES


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
REGION_REVIEW_ACK = "직접 지역 요건은 확인되지 않았으므로 자동 적격 판정에 사용하지 않는다"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, state TEXT NOT NULL, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS notices (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS rule_sets (notice_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS applications (id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS checks (id TEXT PRIMARY KEY, application_id TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS notifications (id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, "
        "application_id TEXT NOT NULL, dedupe_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS saved_notices (profile_id TEXT NOT NULL, notice_id TEXT NOT NULL, "
        "created_at TEXT NOT NULL, PRIMARY KEY (profile_id, notice_id))"
    )
    for notice in json.loads((PROJECT_ROOT / "data/public/notice_candidates.json").read_text(encoding="utf-8")):
        connection.execute(
            "INSERT OR IGNORE INTO notices (id, payload, updated_at) VALUES (?, ?, ?)",
            (notice["notice_id"], json.dumps(notice, ensure_ascii=False), _now()),
        )
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _put_job(job_id: str, state: str, payload: dict) -> None:
    with _db() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO jobs (id, state, payload, updated_at) VALUES (?, ?, ?, ?)",
            (job_id, state, json.dumps(payload, ensure_ascii=False), _now()),
        )


class Region(BaseModel):
    province: str = Field(min_length=1, max_length=80)
    city: str = Field(min_length=1, max_length=80)


class Business(BaseModel):
    name: str | None = None
    registration_number: str | None = None
    address: str | None = None
    opened_on: str | None = None
    business_type: str | None = None
    business_item: str | None = None


class ConfirmedBusiness(BaseModel):
    name: str | None
    registration_number: str | None
    address: str | None
    opened_on: str | None
    business_type: str | None
    business_item: str | None


class ProfileInput(BaseModel):
    applicant_type: Literal["individual", "business"]
    region: Region
    current_status: str | None = None
    interests: list[str] = Field(default_factory=list)
    business: Business | None = None
    confirmed: bool = False

    @model_validator(mode="after")
    def check_applicant(self):
        if self.applicant_type == "individual" and self.business is not None:
            raise ValueError("개인 신청에는 사업자 필드를 포함하지 않습니다.")
        return self


class ConfirmDocumentInput(BaseModel):
    fields: ConfirmedBusiness
    confirmed: Literal[True]


class ReviewDocumentInput(BaseModel):
    confirmed: Literal[True]
    document_type: str = Field(min_length=1, max_length=80)


class ConfirmContentInput(BaseModel):
    fields: dict[str, str | None]
    confirmed: Literal[True]


class ApplicationFactsInput(BaseModel):
    applicant_name: str | None = Field(max_length=100)
    application_date: date | None
    confirmed: Literal[True]


class ApplicationInput(BaseModel):
    profile_id: str
    notice_id: str


class AttachDocumentInput(BaseModel):
    document_id: str


class ReadNotificationInput(BaseModel):
    profile_id: str
    read: Literal[True]


class RecommendationInput(BaseModel):
    profile_id: str
    mode: Literal["current", "demo"] = "current"


class RefreshNotificationsInput(BaseModel):
    profile_id: str


class SavedNoticeInput(BaseModel):
    saved: bool


class ApproveNoticeInput(BaseModel):
    reviewers: list[str] = Field(min_length=2)
    reviewed_on: date
    candidate_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    review_note: str = Field(min_length=10, max_length=1000)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    ai_runtime.start_warmup()
    yield


app = FastAPI(title="G-Check local API", version="0.1.0", lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def validation_error_response(_request: Request, _error: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": "입력값을 확인해주세요."})


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "g-check-backend", "version": "0.1.0"}


@app.get("/api/ai/status")
def ai_status() -> dict:
    return ai_runtime.status()


@app.get("/api/notices")
def list_current_notices() -> dict:
    """Only currently open and approved notices may enter the public candidate list."""
    with _db() as connection:
        rows = connection.execute("SELECT payload FROM notices").fetchall()
    notices = [json.loads(row["payload"]) for row in rows]
    return {"items": [notice for notice in notices if is_current_notice(notice, today_korea())]}


@app.post("/api/recommendations")
def get_recommendations(request: RecommendationInput) -> dict:
    with _db() as connection:
        profile = _get_record(connection, "profiles", request.profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="프로필을 찾지 못했습니다.")
        notices = [json.loads(row["payload"]) for row in connection.execute("SELECT payload FROM notices")]
        rule_sets = {
            row["notice_id"]: json.loads(row["payload"])
            for row in connection.execute("SELECT notice_id, payload FROM rule_sets")
        }
    today = today_korea()
    items = recommend(profile, notices, today, request.mode)
    notices_by_id = {notice["notice_id"]: notice for notice in notices}
    for item in items:
        rule_set = rule_sets.get(item["notice_id"]) or {}
        notice = notices_by_id[item["notice_id"]]
        rules = (rule_set.get("rules") or []) if (
            rule_set.get("approval_status") == "approved"
            and rule_set.get("version") == notice.get("rules_version")) else []
        item["rule_document_types"] = sorted({
            rule["document_type"] for rule in rules
            if isinstance(rule, dict) and isinstance(rule.get("document_type"), str)
            and rule["document_type"]
        })
    return {"items": items, "mode": request.mode,
            "as_of": today.isoformat(), "requires_profile_confirmation": not profile.get("confirmed", False)}


@app.get("/api/admin/notices")
def list_notice_candidates() -> dict:
    """Local development review list; authentication is not implemented."""
    with _db() as connection:
        rows = connection.execute("SELECT payload FROM notices ORDER BY id").fetchall()
    return {"items": [json.loads(row["payload"]) for row in rows]}


def _region_warning_acknowledged(notice_id: str, rule: dict, review_note: str | None) -> bool:
    return (notice_id == "changwon-2026h2-environment" and rule.get("rule_id") == "changwon-region"
            and rule.get("kind") == "manual_review" and rule.get("document_type") is None
            and bool(review_note) and REGION_REVIEW_ACK in review_note)


def _candidate_review(notice_id: str, review_note: str | None = None) -> dict:
    candidate_name = RULE_CANDIDATES.get(notice_id)
    if candidate_name is None:
        return {"rules": [], "blockers": ["쪽·문장 근거를 갖춘 전체 규칙 후보가 아직 없습니다."],
                "candidate_sha256": None, "source_sha256": None}
    candidate_path = PROJECT_ROOT / "data/public" / candidate_name
    candidate_bytes = candidate_path.read_bytes()
    candidate = json.loads(candidate_bytes)
    source_name = candidate.get("source_file")
    table_name = candidate.get("source_table")
    public_dir = PROJECT_ROOT / "data/public"
    blockers = []
    warnings = []
    expected_sources = {
        "jinju-2026-youth-exam-fee": ("jinju_2026_youth_exam_fee_notice.pdf", "jinju_2026_youth_exam_fee.md"),
        "changwon-2026-environment": ("changwon_2026_environment_notice_converted.pdf", "changwon_2026_environment.md"),
        "changwon-2026h2-environment": ("changwon_2026h2_environment_notice.pdf", "changwon_2026h2_environment.md"),
    }
    if candidate.get("notice_id") != notice_id or (source_name, table_name) != expected_sources[notice_id]:
        blockers.append("규칙 후보와 공고 원문·기준표의 연결이 다릅니다.")
        return {"rules": [], "blockers": blockers, "candidate_sha256": hashlib.sha256(candidate_bytes).hexdigest(),
                "source_sha256": None}
    table_path = public_dir / table_name
    table_ids = set(re.findall(rf"\| `({notice_id.split('-')[0]}-[^`]+)` \|", table_path.read_text(encoding="utf-8")))
    rules = candidate.get("rules") or []
    candidate_ids = [rule.get("rule_id") for rule in rules]
    if not table_ids or len(candidate_ids) != len(set(candidate_ids)) or set(candidate_ids) != table_ids:
        blockers.append("기준표의 전체 항목과 규칙 후보 ID가 일치하지 않습니다.")
    source_files = {source_name, *(rule.get("source_file") or source_name for rule in rules)}
    if any(not isinstance(name, str) or Path(name).name != name or not (public_dir / name).is_file()
           for name in source_files):
        blockers.append("규칙 후보의 원문 파일이 없거나 경로가 잘못됐습니다.")
        return {"rules": [], "blockers": blockers, "candidate_sha256": hashlib.sha256(candidate_bytes).hexdigest(),
                "source_sha256": None}
    source_hash = hashlib.sha256()
    for name in sorted(source_files):
        if len(source_files) > 1:
            source_hash.update(name.encode("utf-8") + b"\0")
        source_hash.update((public_dir / name).read_bytes())
    page_cache = {}
    def normalized(value: str) -> str:
        return re.sub(r"[^0-9A-Za-z가-힣]", "", value)
    approved_rules = []
    for rule in rules:
        rule_source = rule.get("source_file") or source_name
        page = rule.get("page")
        quote = rule.get("quote")
        if rule_source.lower().endswith(".pdf"):
            if rule_source not in page_cache:
                try:
                    page_cache[rule_source] = [page.extract_text() or "" for page in PdfReader(public_dir / rule_source).pages]
                except Exception:
                    page_cache[rule_source] = []
            pages = page_cache[rule_source]
            if (not isinstance(page, int) or page < 1 or page > len(pages) or not isinstance(quote, str)
                    or not normalized(quote) or normalized(quote) not in normalized(pages[page - 1])):
                blockers.append(f"{rule.get('rule_id', '알 수 없는 규칙')}: PDF 쪽·인용 문장이 일치하지 않습니다.")
        else:
            blockers.append(f"{rule.get('rule_id', '알 수 없는 규칙')}: {rule.get('unresolved_source') or 'HWP 서식의 인쇄 쪽·원문 대조가 필요합니다.'}")
        if rule_source.lower().endswith(".pdf") and rule.get("unresolved_source"):
            message = f"{rule.get('rule_id', '알 수 없는 규칙')}: {rule['unresolved_source']}"
            if _region_warning_acknowledged(notice_id, rule, review_note):
                warnings.append(message)
            else:
                blockers.append(message)
        kind = rule.get("kind")
        if kind == "manual_review":
            if not rule.get("review_message") or not rule.get("next_action"):
                blockers.append(f"{rule.get('rule_id', '알 수 없는 규칙')}: 확인 방법과 다음 행동이 필요합니다.")
        elif kind == "date_on_or_after":
            try:
                cutoff = date.fromisoformat(rule["cutoff"])
            except (KeyError, TypeError, ValueError):
                cutoff = None
            if (notice_id != "jinju-2026-youth-exam-fee" or rule.get("document_type") != "exam_proof"
                    or rule.get("field") != "exam_date" or cutoff != date(2026, 1, 1)):
                blockers.append(f"{rule.get('rule_id', '알 수 없는 규칙')}: 응시일 비교 기준이 공고와 다릅니다.")
        elif kind == "date_same_month":
            issued_month_documents = {
                "jinju-residence-record-issue-month": "residence_record",
                "jinju-insurance-issue-month": "health_insurance_record",
            }
            if (notice_id != "jinju-2026-youth-exam-fee"
                    or rule.get("rule_id") not in issued_month_documents
                    or rule.get("document_type") != issued_month_documents.get(rule.get("rule_id"))
                    or rule.get("field") != "issued_on"
                    or rule.get("expected_key") != "application_date"):
                blockers.append(f"{rule.get('rule_id', '알 수 없는 규칙')}: 신청월 발급일 비교 기준이 공고와 다릅니다.")
        else:
            blockers.append(f"{rule.get('rule_id', '알 수 없는 규칙')}: 지원하지 않는 검사 종류입니다.")
        if rule.get("phase", "application") != "application":
            continue
        approved_rules.append({
            "rule_id": rule.get("rule_id"), "kind": kind,
            "document_type": rule.get("document_type"), "field": rule.get("field"),
            "cutoff": rule.get("cutoff"), "expected_key": rule.get("expected_key"),
            "review_message": rule.get("review_message"),
            "next_action": rule.get("next_action"),
            "notice_evidence": {"file_name": rule_source, "page": page, "quote": quote},
        })
    skipped_ids = [rule.get("rule_id") for rule in rules if rule.get("phase", "application") != "application"]
    return {"rules": approved_rules, "blockers": blockers, "warnings": warnings,
            "candidate_rule_count": len(rules), "application_rule_count": len(approved_rules),
            "deferred_rule_ids": skipped_ids,
            "candidate_sha256": hashlib.sha256(candidate_bytes).hexdigest(),
            "source_sha256": source_hash.hexdigest()}


@app.get("/api/admin/notices/{notice_id}/rules")
def get_notice_rule_candidate(notice_id: str) -> dict:
    with _db() as connection:
        notice = _get_record(connection, "notices", notice_id)
    if notice is None:
        raise HTTPException(status_code=404, detail="공고를 찾지 못했습니다.")
    return {"notice_id": notice_id, "approval_status": notice["approval_status"],
            "rules_version": notice.get("rules_version"), **_candidate_review(notice_id)}


@app.post("/api/admin/notices/{notice_id}/approve")
def approve_notice_rules(notice_id: str, request: ApproveNoticeInput) -> dict:
    if os.getenv("G_CHECK_ENABLE_LOCAL_APPROVAL") != "1":
        raise HTTPException(status_code=403, detail="로컬 승인 기능이 비활성화돼 있습니다.")
    with _db() as connection:
        if _get_record(connection, "notices", notice_id) is None:
            raise HTTPException(status_code=404, detail="공고를 찾지 못했습니다.")
    if set(request.reviewers) != {"아름", "지현"} or len(request.reviewers) != 2:
        raise HTTPException(status_code=409, detail="아름과 지현의 규칙표 대조 확인이 모두 필요합니다.")
    if request.reviewed_on > datetime.now().date():
        raise HTTPException(status_code=422, detail="미래 날짜로 검토를 기록할 수 없습니다.")
    reviewed = _candidate_review(notice_id, request.review_note)
    if reviewed["blockers"]:
        raise HTTPException(status_code=409, detail={"review_blockers": reviewed["blockers"]})
    if (request.candidate_sha256 != reviewed["candidate_sha256"]
            or request.source_sha256 != reviewed["source_sha256"]):
        raise HTTPException(status_code=409, detail="검토한 규칙 후보나 공고 PDF가 변경됐습니다. 다시 대조해주세요.")
    version = f"{request.reviewed_on.isoformat()}-v1"
    with _db() as connection:
        notice = _get_record(connection, "notices", notice_id)
        if notice is None:
            raise HTTPException(status_code=404, detail="공고를 찾지 못했습니다.")
        if notice.get("approval_status") == "approved":
            raise HTTPException(status_code=409, detail="이미 승인된 공고입니다. 변경 시 새 버전 검토가 필요합니다.")
        rule_set = {"approval_status": "approved", "version": version, "rules": reviewed["rules"],
                    "reviewed_by": request.reviewers, "reviewed_on": request.reviewed_on.isoformat(),
                    "review_note": request.review_note,
                    "candidate_sha256": reviewed["candidate_sha256"],
                    "source_sha256": reviewed["source_sha256"],
                    "review_warnings": reviewed["warnings"]}
        notice.update({"approval_status": "approved", "check_supported": True,
                       "rules_version": version, "reviewed_by": request.reviewers,
                       "reviewed_on": request.reviewed_on.isoformat()})
        connection.execute("INSERT INTO rule_sets (notice_id, payload, updated_at) VALUES (?, ?, ?)",
                           (notice_id, json.dumps(rule_set, ensure_ascii=False), _now()))
        connection.execute("UPDATE notices SET payload = ?, updated_at = ? WHERE id = ?",
                           (json.dumps(notice, ensure_ascii=False), _now(), notice_id))
    return {"notice_id": notice_id, "approval_status": "approved", "rules_version": version,
            "demo_only": notice["demo_only"], "application_status": notice["application_status"],
            "reviewed_by": request.reviewers, "review_warnings": reviewed["warnings"]}


@app.post("/api/profiles", status_code=201)
def create_profile(profile: ProfileInput) -> dict:
    profile_id = str(uuid.uuid4())
    result = {"profile_id": profile_id, **profile.model_dump()}
    with _db() as connection:
        connection.execute(
            "INSERT INTO profiles (id, payload, updated_at) VALUES (?, ?, ?)",
            (profile_id, json.dumps(result, ensure_ascii=False), _now()),
        )
        _refresh_notice_notifications(connection, result)
    return result


@app.get("/api/profiles/{profile_id}")
def get_profile(profile_id: str) -> dict:
    with _db() as connection:
        row = connection.execute("SELECT payload FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="프로필을 찾지 못했습니다.")
    return json.loads(row["payload"])


@app.patch("/api/profiles/{profile_id}")
def update_profile(profile_id: str, profile: ProfileInput) -> dict:
    result = {"profile_id": profile_id, **profile.model_dump()}
    with _db() as connection:
        cursor = connection.execute(
            "UPDATE profiles SET payload = ?, updated_at = ? WHERE id = ?",
            (json.dumps(result, ensure_ascii=False), _now(), profile_id),
        )
        if cursor.rowcount:
            _refresh_notice_notifications(connection, result)
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="프로필을 찾지 못했습니다.")
    return result


def _process_document(
    job_id: str, document_id: str, path: Path, kind: str,
    document_type: str, original_name: str, purpose: str,
) -> None:
    _put_job(job_id, "running", {"document_id": document_id})
    try:
        result = extract_document(path.read_bytes(), path, kind, document_type, original_name)
        _put_job(job_id, "succeeded", {"document_id": document_id, "purpose": purpose, **result})
    except ExtractionError as exc:
        _put_job(job_id, "failed", {
            "document_id": document_id,
            "error": {"code": exc.code, "message": exc.message, "next_action": exc.next_action},
        })
    except Exception:
        _put_job(job_id, "failed", {
            "document_id": document_id,
            "error": {
                "code": "EXTRACTION_FAILED", "message": "문서 처리에 실패했습니다.",
                "next_action": "파일을 확인하고 다시 올려주세요.",
            },
        })


@app.post("/api/documents", status_code=202)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: Annotated[UploadFile, File()],
    purpose: Annotated[Literal["profile", "application"], Form()],
    document_type: Annotated[str, Form(max_length=80)] = "unclassified",
) -> dict:
    original_name = Path(file.filename or "").name
    suffix = Path(original_name).suffix.lower()
    if suffix not in {".pdf", ".jpg", ".jpeg", ".png"}:
        raise HTTPException(status_code=415, detail="PDF, JPG, PNG만 올릴 수 있습니다.")
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="파일은 10MB 이하로 올려주세요.")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="빈 파일입니다.")
    signature_ok = (
        suffix == ".pdf" and data.startswith(b"%PDF-")
        or suffix in {".jpg", ".jpeg"} and data.startswith(b"\xff\xd8\xff")
        or suffix == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n")
    )
    if not signature_ok:
        raise HTTPException(status_code=415, detail="확장자와 파일 형식이 맞지 않습니다.")
    document_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_path = UPLOAD_DIR / f"{document_id}{suffix}"
    stored_path.write_bytes(data)
    _put_job(job_id, "queued", {"document_id": document_id, "purpose": purpose})
    kind = "pdf" if suffix == ".pdf" else "image"
    background_tasks.add_task(
        _process_document, job_id, document_id, stored_path, kind, document_type, original_name, purpose
    )
    return {"document_id": document_id, "job_id": job_id, "state": "queued"}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    with _db() as connection:
        row = connection.execute("SELECT state, payload, updated_at FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="작업을 찾지 못했습니다.")
    return {"job_id": job_id, "state": row["state"], "updated_at": row["updated_at"], **json.loads(row["payload"])}


@app.patch("/api/documents/{document_id}/fields")
def confirm_document_fields(document_id: str, confirmation: ConfirmDocumentInput) -> dict:
    with _db() as connection:
        rows = connection.execute("SELECT id, state, payload FROM jobs WHERE state = 'succeeded'").fetchall()
        match = next(
            (row for row in rows if json.loads(row["payload"]).get("document_id") == document_id),
            None,
        )
        if match is None:
            raise HTTPException(status_code=404, detail="완료된 문서 추출 결과를 찾지 못했습니다.")
        payload = json.loads(match["payload"])
        if payload.get("document_type") != "business_registration":
            raise HTTPException(status_code=409, detail="사업자등록증 추출 결과만 확인할 수 있습니다.")
        if payload.get("confirmed_at"):
            raise HTTPException(status_code=409, detail="이미 확인한 문서입니다.")

        extracted = payload["fields"]
        corrected = confirmation.fields.model_dump()
        payload["extracted_fields"] = extracted.copy()
        payload["fields"] = corrected
        payload["field_sources"] = {
            name: "extracted" if value == extracted.get(name) else "user_corrected"
            for name, value in corrected.items()
        }
        payload["evidence"] = {
            name: evidence for name, evidence in payload.get("evidence", {}).items()
            if payload["field_sources"].get(name) == "extracted"
        }
        payload["requires_confirmation"] = False
        payload["fields_confirmed"] = True
        payload["confirmed_at"] = _now()
        payload["confirmation_source"] = "user_field_review"
        connection.execute(
            "UPDATE jobs SET payload = ?, updated_at = ? WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False), _now(), match["id"]),
        )
    return {"job_id": match["id"], "state": "succeeded", **payload}


@app.patch("/api/documents/{document_id}/content")
def confirm_application_content(document_id: str, confirmation: ConfirmContentInput) -> dict:
    """Confirm visible field values independently of the document-type review."""
    with _db() as connection:
        rows = connection.execute("SELECT id, payload FROM jobs WHERE state = 'succeeded'").fetchall()
        match = next((row for row in rows if json.loads(row["payload"]).get("document_id") == document_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail="완료된 문서를 찾지 못했습니다.")
        payload = json.loads(match["payload"])
        document_type = payload.get("document_type")
        allowed = DOCUMENT_PATTERNS.get(document_type)
        if payload.get("purpose") != "application" or not allowed or document_type == "business_registration":
            raise HTTPException(status_code=409, detail="지원하는 신청 증빙만 확인할 수 있습니다. 사업자등록증은 /fields를 사용하세요.")
        if payload.get("fields_confirmed"):
            raise HTTPException(status_code=409, detail="이미 내용을 확인했습니다. 변경할 자료를 다시 올려주세요.")
        if set(confirmation.fields) != set(allowed):
            raise HTTPException(status_code=422, detail="문서의 확인 필드를 모두 입력해주세요.")
        corrected = {}
        for field, value in confirmation.fields.items():
            value = value.strip() if value is not None else None
            value = value or None
            if value is not None:
                if len(value) > 500:
                    raise HTTPException(status_code=422, detail="필드 값은 500자 이하여야 합니다.")
                if field in DATE_FIELDS and (normalize_date(value) != value):
                    raise HTTPException(status_code=422, detail=f"{field}: 실제 날짜를 YYYY-MM-DD로 입력하세요.")
                if field == "paid_amount" and not re.fullmatch(r"[0-9]{1,12}", value):
                    raise HTTPException(status_code=422, detail="결제금액은 쉼표와 원 표시 없이 숫자로 입력하세요.")
            corrected[field] = value
        extracted = payload.get("fields", {})
        payload["extracted_fields"] = extracted.copy()
        payload["fields"] = corrected
        payload["field_sources"] = {
            key: "extracted" if value == extracted.get(key) else "user_corrected"
            for key, value in corrected.items()
        }
        payload["evidence"] = {key: item for key, item in payload.get("evidence", {}).items()
                               if payload["field_sources"].get(key) == "extracted"}
        payload.update({"requires_confirmation": False, "fields_confirmed": True,
                        "confirmation_source": "user_field_review", "confirmed_at": _now()})
        connection.execute("UPDATE jobs SET payload = ?, updated_at = ? WHERE id = ?",
                           (json.dumps(payload, ensure_ascii=False), _now(), match["id"]))
    return {"job_id": match["id"], "state": "succeeded", **payload}


@app.patch("/api/documents/{document_id}/review")
def review_application_document(document_id: str, review: ReviewDocumentInput) -> dict:
    """Record the user's document-type check, not an eligibility or content verification."""
    with _db() as connection:
        rows = connection.execute("SELECT id, payload FROM jobs WHERE state = 'succeeded'").fetchall()
        match = next((row for row in rows if json.loads(row["payload"]).get("document_id") == document_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail="완료된 문서 추출 결과를 찾지 못했습니다.")
        payload = json.loads(match["payload"])
        if (payload.get("purpose") != "application" or payload.get("document_type") in {
            "unclassified", "business_registration",
        } or review.document_type != payload["document_type"]):
            raise HTTPException(status_code=409, detail="신청용 문서 유형을 확인해주세요. 사업자등록증은 필드 확인 경로를 사용합니다.")
        if payload.get("confirmed_at"):
            raise HTTPException(status_code=409, detail="이미 확인한 문서입니다.")
        payload["requires_confirmation"] = False
        payload["fields_confirmed"] = False
        payload["confirmed_at"] = _now()
        payload["confirmation_source"] = "user_document_type_review"
        connection.execute(
            "UPDATE jobs SET payload = ?, updated_at = ? WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False), _now(), match["id"]),
        )
    return {"job_id": match["id"], "state": "succeeded", **payload}


def _get_record(connection: sqlite3.Connection, table: str, record_id: str) -> dict | None:
    if table not in {"profiles", "notices", "applications", "rule_sets", "checks"}:
        raise ValueError("허용되지 않은 테이블입니다.")
    key = "notice_id" if table == "rule_sets" else "id"
    row = connection.execute(f"SELECT payload FROM {table} WHERE {key} = ?", (record_id,)).fetchone()
    return json.loads(row["payload"]) if row else None


def _find_document_job(connection: sqlite3.Connection, document_id: str) -> dict | None:
    for row in connection.execute("SELECT payload FROM jobs WHERE state = 'succeeded'"):
        payload = json.loads(row["payload"])
        if payload.get("document_id") == document_id:
            return payload
    return None


def _sync_check_notifications(connection: sqlite3.Connection, application: dict, check: dict) -> None:
    """Keep one active task per application/kind, closing it after a clean recheck."""
    counts = {
        "missing_document": sum(item["status"] == "missing" for item in check["items"]),
        "recheck_needed": sum(item["status"] in {"mismatch", "needs_review"} for item in check["items"]),
    }
    for kind, count in counts.items():
        dedupe_key = f"{application['application_id']}:{kind}"
        row = connection.execute(
            "SELECT id, payload FROM notifications WHERE dedupe_key = ?", (dedupe_key,)
        ).fetchone()
        prior = json.loads(row["payload"]) if row else None
        if count == 0:
            if prior and prior["resolved_at"] is None:
                prior["resolved_at"] = check["checked_at"]
                connection.execute(
                    "UPDATE notifications SET payload = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(prior, ensure_ascii=False), check["checked_at"], row["id"]),
                )
            continue
        message = (f"미제출로 확인된 검수 항목 {count}건의 자료를 올려주세요." if kind == "missing_document"
                   else f"불일치 또는 확인 필요 항목 {count}건을 검토하고 다시 검사해주세요.")
        if prior and prior["resolved_at"] is None:
            prior.update({"check_id": check["check_id"], "message": message})
            connection.execute(
                "UPDATE notifications SET payload = ?, updated_at = ? WHERE id = ?",
                (json.dumps(prior, ensure_ascii=False), check["checked_at"], row["id"]),
            )
        else:
            notification = {
                "notification_id": str(uuid.uuid4()), "profile_id": application["profile_id"],
                "application_id": application["application_id"], "check_id": check["check_id"],
                "kind": kind, "message": message, "created_at": check["checked_at"],
                "read_at": None, "resolved_at": None,
            }
            if row:
                connection.execute(
                    "UPDATE notifications SET id = ?, payload = ?, updated_at = ? WHERE dedupe_key = ?",
                    (notification["notification_id"], json.dumps(notification, ensure_ascii=False),
                     check["checked_at"], dedupe_key),
                )
            else:
                connection.execute(
                    "INSERT INTO notifications (id, profile_id, application_id, dedupe_key, payload, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (notification["notification_id"], application["profile_id"], application["application_id"],
                     dedupe_key, json.dumps(notification, ensure_ascii=False), check["checked_at"]),
                )


@app.post("/api/applications", status_code=201)
def create_application(request: ApplicationInput) -> dict:
    with _db() as connection:
        profile = _get_record(connection, "profiles", request.profile_id)
        notice = _get_record(connection, "notices", request.notice_id)
        if profile is None or notice is None:
            raise HTTPException(status_code=404, detail="프로필 또는 공고를 찾지 못했습니다.")
        if profile["applicant_type"] != notice["applicant_type"]:
            raise HTTPException(status_code=409, detail="신청 주체와 공고 대상이 다릅니다.")
        application = {
            "application_id": str(uuid.uuid4()), "profile_id": request.profile_id,
            "notice_id": request.notice_id, "applicant_type": profile["applicant_type"],
            "demo_only": notice["demo_only"], "documents": [], "latest_check_id": None,
            "created_at": _now(),
        }
        connection.execute(
            "INSERT INTO applications (id, payload, updated_at) VALUES (?, ?, ?)",
            (application["application_id"], json.dumps(application, ensure_ascii=False), _now()),
        )
    return application


@app.get("/api/applications/{application_id}")
def get_application(application_id: str) -> dict:
    with _db() as connection:
        application = _get_record(connection, "applications", application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
    return application


@app.patch("/api/applications/{application_id}/facts")
def confirm_application_facts(application_id: str, facts: ApplicationFactsInput) -> dict:
    with _db() as connection:
        application = _get_record(connection, "applications", application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
        application["facts"] = {**facts.model_dump(mode="json"),
                                "applicant_name": (facts.applicant_name or "").strip() or None,
                                "confirmed_at": _now()}
        connection.execute("UPDATE applications SET payload = ?, updated_at = ? WHERE id = ?",
                           (json.dumps(application, ensure_ascii=False), _now(), application_id))
    return application


@app.patch("/api/applications/{application_id}/documents")
def attach_application_document(application_id: str, request: AttachDocumentInput) -> dict:
    with _db() as connection:
        application = _get_record(connection, "applications", application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
        document = _find_document_job(connection, request.document_id)
        if document is None:
            raise HTTPException(status_code=404, detail="완료된 업로드 문서를 찾지 못했습니다.")
        if document.get("purpose") != "application" or document.get("document_type") == "unclassified":
            raise HTTPException(status_code=409, detail="신청용 문서 유형을 지정해 다시 올려주세요.")
        slot = document["document_type"]
        prior = next((item for item in reversed(application["documents"])
                      if item["document_type"] == slot and item["active"]), None)
        if prior and prior["document_id"] == request.document_id:
            raise HTTPException(status_code=409, detail="이미 연결된 문서입니다.")
        if prior:
            prior["active"] = False
        application["documents"].append({
            "document_id": request.document_id, "document_type": slot,
            "revision": prior["revision"] + 1 if prior else 1, "active": True,
        })
        connection.execute(
            "UPDATE applications SET payload = ?, updated_at = ? WHERE id = ?",
            (json.dumps(application, ensure_ascii=False), _now(), application_id),
        )
    return application


def _check_additions(notice_id: str, rule_set: dict, result: dict, document_count: int) -> dict:
    """Add presentation data from approved rules and fixed decisions only."""
    kinds = {rule["rule_id"]: rule["kind"] for rule in rule_set["rules"]}
    evidence = []
    for item in result["items"]:
        source = item.get("notice_evidence") or {}
        if isinstance(source.get("quote"), str) and type(source.get("page")) is int:
            evidence.append({"quote": source["quote"], "page": source["page"],
                             "notice_id": notice_id, "rule_id": item["rule_id"]})

    def priority_for(item: dict) -> tuple[int, str, str] | None:
        status, kind = item["status"], kinds.get(item["rule_id"])
        if status == "ok":
            return None
        if status == "missing":
            return 0, "missing", "필수 자료 누락: 자료를 먼저 연결해 주세요."
        if kind in {"date_on_or_after", "date_same_month"}:
            return 2, "date", "날짜 조건을 확인하고 필요한 자료를 보완해 주세요."
        if status == "mismatch":
            return 1, "mismatch", "신청 정보와 자료의 값을 대조해 주세요."
        return 3, "manual_review", "자동 확인이 어려운 항목을 사람이 확인해 주세요."

    ranked = []
    for index, item in enumerate(result["items"]):
        classified = priority_for(item)
        if classified:
            rank, level, reason = classified
            ranked.append((rank, index, {"rule_id": item["rule_id"], "level": level, "reason": reason}))
    ranked.sort(key=lambda entry: (entry[0], entry[1]))
    priority = [entry[2] for entry in ranked]
    target_id = priority[0]["rule_id"] if priority else (result["items"][0]["rule_id"] if result["items"] else "")
    target = next((item for item in result["items"] if item["rule_id"] == target_id), None)
    target_evidence = [entry for entry in evidence if entry["rule_id"] == target_id]
    if target is None:
        explanation_result = {"text": "", "source": "fallback", "citation_verified": False,
                              "model": "", "fallback_reason": None}
    else:
        source = target.get("notice_evidence") or {}
        item_name = re.sub(r"^[①-⑳]\s*", "", source.get("quote") or "").strip() or target_id
        context = build_context({"status": target["status"], "item_name": item_name,
                                 "next_action": target["next_action"]}, target_evidence)
        explanation_result = generate_explanation(context)
    steps = [
        {"name": "공고 선택", "status": "done", "detail": "검토 완료된 공고의 승인 규칙을 사용했습니다."},
        {"name": "서류 추출", "status": "done" if document_count else "skipped",
         "detail": f"연결된 서류 {document_count}건을 확인했습니다." if document_count else "연결된 서류가 없습니다."},
        {"name": "규칙 판정", "status": "done", "detail": f"승인 규칙 {len(result['items'])}개를 계산했습니다."},
        {"name": "승인 규칙 근거 조회", "role": "규칙", "status": "done" if evidence else "skipped",
         "detail": f"[규칙] 승인 규칙의 원문 근거 {len(evidence)}건을 조회했습니다."
         if evidence else "[규칙] 제시할 원문 근거가 없습니다."},
        {"name": "설명 생성·검증", "status": "done" if explanation_result["source"] == "llm" else "fallback",
         "detail": "인용 검증을 통과했습니다." if explanation_result["source"] == "llm" else "규칙 기반 설명을 사용했습니다."},
        {"name": "우선순위 계산", "status": "done", "detail": f"보완 항목 {len(priority)}건을 판정 결과로 정렬했습니다."},
    ]
    return {"steps": steps, "evidence": evidence,
            "explanation": {"text": explanation_result.get("text") or "",
                            "source": explanation_result["source"],
                            "citation_verified": bool(explanation_result["citation_verified"]),
                            "model": explanation_result.get("model") or "",
                            "fallback_reason": explanation_result.get("fallback_reason")},
            "priority": priority}


@app.post("/api/applications/{application_id}/checks", status_code=201)
def run_application_check(application_id: str) -> dict:
    with _db() as connection:
        application = _get_record(connection, "applications", application_id)
        if application is None:
            raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
        notice = _get_record(connection, "notices", application["notice_id"])
        rule_set = _get_record(connection, "rule_sets", application["notice_id"])
        if (notice is None or notice.get("approval_status") != "approved"
                or not notice.get("check_supported") or rule_set is None
                or notice.get("rules_version") != rule_set.get("version")):
            raise HTTPException(status_code=409, detail="이 공고의 검수 규칙이 아직 승인되지 않았습니다.")
        if rule_set.get("candidate_sha256") and rule_set.get("source_sha256"):
            reviewed = _candidate_review(application["notice_id"], rule_set.get("review_note"))
            if (reviewed["blockers"] or reviewed["candidate_sha256"] != rule_set["candidate_sha256"]
                    or reviewed["source_sha256"] != rule_set["source_sha256"]):
                raise HTTPException(status_code=409, detail="승인 이후 규칙 후보나 공고 원문이 변경됐습니다. 다시 검토해주세요.")
        profile = _get_record(connection, "profiles", application["profile_id"])
        if profile is None:
            raise HTTPException(status_code=409, detail="신청 프로필을 찾지 못했습니다.")
        if profile["applicant_type"] != application["applicant_type"]:
            raise HTTPException(status_code=409, detail="신청 후 주체 유형이 달라졌습니다. 새 신청을 만들어주세요.")
        if not profile.get("confirmed"):
            raise HTTPException(status_code=409, detail="프로필 정보를 확인한 뒤 검수해주세요.")
        documents = {}
        active_ids = []
        for attached in application["documents"]:
            if not attached["active"]:
                continue
            document = _find_document_job(connection, attached["document_id"])
            if document is None:
                continue
            documents[attached["document_type"]] = {
                "readable": document.get("pages_read", 0) > 0,
                "requires_confirmation": document.get("requires_confirmation", True),
                "fields": document.get("fields", {}), "evidence": document.get("evidence", {}),
                "file_name": document.get("file_name"),
                "confirmation_source": document.get("confirmation_source"),
                "fields_confirmed": document.get("fields_confirmed", document.get("confirmation_source") == "user_field_review"),
                "field_sources": document.get("field_sources", {}),
            }
            active_ids.append(attached["document_id"])
        expected = dict(profile.get("business") or {}) if profile.get("confirmed") else {}
        facts = application.get("facts") or {}
        if facts.get("confirmed"):
            expected.update({key: facts.get(key) for key in ("applicant_name", "application_date")})
        try:
            result = evaluate_rules(rule_set, documents, expected)
        except RuleSetNotReady as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        previous_id = application["latest_check_id"]
        previous = _get_record(connection, "checks", previous_id) if previous_id else None
        comparable = previous is not None and previous["rule_version"] == result["rule_version"]
        previous_statuses = {item["rule_id"]: item["status"] for item in previous["items"]} if comparable else {}
        for item in result["items"]:
            old_status = previous_statuses.get(item["rule_id"])
            item["previous_status"] = old_status
            item["resolved"] = old_status in {"missing", "mismatch", "needs_review"} and item["status"] == "ok"
        check = {
            "check_id": str(uuid.uuid4()), "application_id": application_id,
            "notice_id": application["notice_id"], "state": "succeeded",
            "previous_check_id": previous_id, "comparison_basis_changed": previous is not None and not comparable,
            "document_ids": active_ids, "checked_at": _now(), **result,
        }
        if comparable:
            check["comparison_summary"] = {
                "previous_issue_count": sum(item["status"] != "ok" for item in previous["items"]),
                "current_issue_count": sum(item["status"] != "ok" for item in result["items"]),
            }
        check.update(_check_additions(application["notice_id"], rule_set, result, len(active_ids)))
        connection.execute(
            "INSERT INTO checks (id, application_id, payload, created_at) VALUES (?, ?, ?, ?)",
            (check["check_id"], application_id, json.dumps(check, ensure_ascii=False), check["checked_at"]),
        )
        application["latest_check_id"] = check["check_id"]
        connection.execute(
            "UPDATE applications SET payload = ?, updated_at = ? WHERE id = ?",
            (json.dumps(application, ensure_ascii=False), _now(), application_id),
        )
        _sync_check_notifications(connection, application, check)
    return check


@app.get("/api/checks/{check_id}")
def get_check(check_id: str) -> dict:
    with _db() as connection:
        check = _get_record(connection, "checks", check_id)
    if check is None:
        raise HTTPException(status_code=404, detail="검수 결과를 찾지 못했습니다.")
    return check


@app.post("/api/checks/{check_id}/items/{rule_id}/guidance")
def get_check_item_guidance(check_id: str, rule_id: str) -> dict:
    """Generate on-demand guidance from one approved manual rule, without saving it."""
    if not DB_PATH.is_file():
        raise HTTPException(status_code=404, detail="검수 결과를 찾지 못했습니다.")
    with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        check = _get_record(connection, "checks", check_id)
        if check is None:
            raise HTTPException(status_code=404, detail="검수 결과를 찾지 못했습니다.")
        item = next((entry for entry in check.get("items", [])
                     if entry.get("rule_id") == rule_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="검수 항목을 찾지 못했습니다.")
        notice_id = check.get("notice_id")
        notice = _get_record(connection, "notices", notice_id)
        rule_set = _get_record(connection, "rule_sets", notice_id)
    if (notice is None or rule_set is None or notice.get("approval_status") != "approved"
            or rule_set.get("approval_status") != "approved" or not notice.get("check_supported")
            or check.get("rule_version") != notice.get("rules_version")
            or check.get("rule_version") != rule_set.get("version")):
        raise HTTPException(status_code=409, detail="현재 승인 규칙과 검수 결과의 버전이 일치하지 않습니다.")
    if rule_set.get("candidate_sha256") and rule_set.get("source_sha256"):
        reviewed = _candidate_review(notice_id, rule_set.get("review_note"))
        if (reviewed["blockers"] or reviewed["candidate_sha256"] != rule_set["candidate_sha256"]
                or reviewed["source_sha256"] != rule_set["source_sha256"]):
            raise HTTPException(status_code=409, detail="승인 이후 규칙 후보나 공고 원문이 변경됐습니다. 다시 검토해주세요.")
    rule = next((entry for entry in rule_set.get("rules", [])
                 if entry.get("rule_id") == rule_id), None)
    if rule is None:
        raise HTTPException(status_code=404, detail="승인 규칙에서 해당 항목을 찾지 못했습니다.")
    if rule.get("kind") != "manual_review" or item.get("status") != "needs_review":
        raise HTTPException(status_code=409, detail="사람 확인이 필요한 검수 항목만 안내할 수 있습니다.")
    source = rule.get("notice_evidence") or {}
    if (not isinstance(source.get("quote"), str) or not source["quote"]
            or type(source.get("page")) is not int or source["page"] < 1
            or not isinstance(rule.get("next_action"), str) or not rule["next_action"].strip()):
        raise HTTPException(status_code=409, detail="승인 규칙의 공고 근거와 다음 행동을 확인할 수 없습니다.")
    guidance = generate_guidance({"quote": source["quote"], "page": source["page"],
                                  "next_action": rule["next_action"]})
    return {"rule_id": rule_id, "guidance": guidance}


@app.get("/api/notifications")
def list_notifications(profile_id: str, include_resolved: bool = False) -> dict:
    with _db() as connection:
        if _get_record(connection, "profiles", profile_id) is None:
            raise HTTPException(status_code=404, detail="프로필을 찾지 못했습니다.")
        rows = connection.execute(
            "SELECT payload FROM notifications WHERE profile_id = ? ORDER BY updated_at DESC", (profile_id,)
        ).fetchall()
    items = [json.loads(row["payload"]) for row in rows]
    return {"items": items if include_resolved else [item for item in items if item["resolved_at"] is None]}


def _refresh_notice_notifications(connection: sqlite3.Connection, profile: dict) -> None:
    """Reconcile current candidate/deadline tasks when the app requests a refresh."""
    today = today_korea()
    profile_id = profile["profile_id"]
    notices = [json.loads(row["payload"]) for row in connection.execute("SELECT payload FROM notices")]
    saved_ids = {row["notice_id"] for row in connection.execute(
        "SELECT notice_id FROM saved_notices WHERE profile_id = ?", (profile_id,))}
    wanted = {}
    for candidate in recommend(profile, notices, today):
        key = f"profile:{profile_id}:new_candidate:{candidate['notice_id']}"
        wanted[key] = {"kind": "new_candidate", "notice_id": candidate["notice_id"],
                       "message": f"확인할 지원사업 후보: {candidate['title']}", "deadline": candidate["deadline"]}
    if profile.get("confirmed"):
        for notice in notices:
            if notice["notice_id"] not in saved_ids or not is_current_notice(notice, today) or not notice.get("closes_on"):
                continue
            days = (date.fromisoformat(notice["closes_on"]) - today).days
            if 0 <= days <= 3:
                key = f"profile:{profile_id}:deadline:{notice['notice_id']}"
                wanted[key] = {"kind": "deadline", "notice_id": notice["notice_id"],
                               "message": f"{notice.get('title', notice['notice_id'])}: 예정 마감일까지 {days}일 남았습니다. 공식 접수 상태를 확인하세요.",
                               "deadline": notice["closes_on"]}
    prior_rows = connection.execute("SELECT id, dedupe_key, payload FROM notifications WHERE profile_id = ?", (profile_id,)).fetchall()
    prior = {row["dedupe_key"]: json.loads(row["payload"]) for row in prior_rows}
    now = _now()
    for key, details in wanted.items():
        notification = prior.get(key)
        if notification is None:
            notification = {"notification_id": str(uuid.uuid4()), "profile_id": profile_id,
                            "application_id": None, "check_id": None, "created_at": now,
                            "read_at": None, "resolved_at": None, **details}
            connection.execute(
                "INSERT INTO notifications (id, profile_id, application_id, dedupe_key, payload, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (notification["notification_id"], profile_id, "", key, json.dumps(notification, ensure_ascii=False), now))
        else:
            if notification.get("resolved_at") or notification.get("deadline") != details["deadline"]:
                notification["read_at"] = None
            notification.update({**details, "resolved_at": None})
            connection.execute("UPDATE notifications SET payload = ?, updated_at = ? WHERE id = ?",
                               (json.dumps(notification, ensure_ascii=False), now, notification["notification_id"]))
    for key, notification in prior.items():
        if notification["kind"] in {"new_candidate", "deadline"} and key not in wanted and not notification.get("resolved_at"):
            notification["resolved_at"] = now
            connection.execute("UPDATE notifications SET payload = ?, updated_at = ? WHERE id = ?",
                               (json.dumps(notification, ensure_ascii=False), now, notification["notification_id"]))


@app.post("/api/notifications/refresh")
def refresh_notifications(request: RefreshNotificationsInput) -> dict:
    with _db() as connection:
        profile = _get_record(connection, "profiles", request.profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="프로필을 찾지 못했습니다.")
        _refresh_notice_notifications(connection, profile)
    return list_notifications(request.profile_id)


@app.patch("/api/profiles/{profile_id}/saved-notices/{notice_id}")
def save_notice(profile_id: str, notice_id: str, request: SavedNoticeInput) -> dict:
    with _db() as connection:
        profile = _get_record(connection, "profiles", profile_id)
        notice = _get_record(connection, "notices", notice_id)
        if profile is None or notice is None:
            raise HTTPException(status_code=404, detail="프로필 또는 공고를 찾지 못했습니다.")
        if request.saved:
            if notice.get("approval_status") != "approved":
                raise HTTPException(status_code=409, detail="검토 완료된 공고만 저장할 수 있습니다.")
            connection.execute("INSERT OR IGNORE INTO saved_notices VALUES (?, ?, ?)", (profile_id, notice_id, _now()))
        else:
            connection.execute("DELETE FROM saved_notices WHERE profile_id = ? AND notice_id = ?", (profile_id, notice_id))
        _refresh_notice_notifications(connection, profile)
    return {"profile_id": profile_id, "notice_id": notice_id, "saved": request.saved}


@app.get("/api/profiles/{profile_id}/saved-notices")
def list_saved_notices(profile_id: str) -> dict:
    with _db() as connection:
        if _get_record(connection, "profiles", profile_id) is None:
            raise HTTPException(status_code=404, detail="프로필을 찾지 못했습니다.")
        rows = connection.execute(
            "SELECT n.payload FROM notices n JOIN saved_notices s ON n.id = s.notice_id WHERE s.profile_id = ? ORDER BY s.created_at DESC", (profile_id,)).fetchall()
    return {"items": [json.loads(row["payload"]) for row in rows]}


@app.patch("/api/notifications/{notification_id}")
def mark_notification_read(notification_id: str, request: ReadNotificationInput) -> dict:
    with _db() as connection:
        row = connection.execute(
            "SELECT payload FROM notifications WHERE id = ? AND profile_id = ?",
            (notification_id, request.profile_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="알림을 찾지 못했습니다.")
        notification = json.loads(row["payload"])
        if notification["read_at"] is None:
            notification["read_at"] = _now()
            connection.execute(
                "UPDATE notifications SET payload = ?, updated_at = ? WHERE id = ?",
                (json.dumps(notification, ensure_ascii=False), _now(), notification_id),
            )
    return notification


# The preview API is absent from the application when the opt-in flag is off.
# In particular, no notice_drafts table is created in the default mode.
if os.getenv("G_CHECK_NOTICE_DRAFT") == "1":
    from .notice_draft import build_router

    app.include_router(build_router(lambda: DB_PATH, _db))


if os.getenv("G_CHECK_REPAIR_PLAN") == "1":
    from .repair_plan import build_plan

    @app.post("/api/applications/{application_id}/repair-plan")
    def get_repair_plan(application_id: str) -> dict:
        """Build advice from the latest check without changing stored decisions."""
        if not DB_PATH.is_file():
            raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
        with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            application = _get_record(connection, "applications", application_id)
            if application is None:
                raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
            check_id = application.get("latest_check_id")
            check = _get_record(connection, "checks", check_id) if check_id else None
            if check is None or check.get("application_id") != application_id:
                raise HTTPException(status_code=409, detail="먼저 서류 검수를 실행해주세요.")
            notice_id = application["notice_id"]
            notice = _get_record(connection, "notices", notice_id)
            rule_set = _get_record(connection, "rule_sets", notice_id)
        if (notice is None or rule_set is None or notice.get("approval_status") != "approved"
                or rule_set.get("approval_status") != "approved" or not notice.get("check_supported")
                or check.get("rule_version") != notice.get("rules_version")
                or check.get("rule_version") != rule_set.get("version")):
            raise HTTPException(status_code=409, detail="현재 승인 규칙과 검수 결과의 버전이 일치하지 않습니다.")
        if rule_set.get("candidate_sha256") and rule_set.get("source_sha256"):
            reviewed = _candidate_review(notice_id, rule_set.get("review_note"))
            if (reviewed["blockers"] or reviewed["candidate_sha256"] != rule_set["candidate_sha256"]
                    or reviewed["source_sha256"] != rule_set["source_sha256"]):
                raise HTTPException(status_code=409, detail="승인 이후 규칙 후보나 공고 원문이 변경됐습니다. 다시 검토해주세요.")
        try:
            return build_plan(check, rule_set)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


if os.getenv("G_CHECK_ASK") == "1":
    from .ask import answer_question

    class AskInput(BaseModel):
        question: str = Field(min_length=1, max_length=200)

        @model_validator(mode="after")
        def check_question(self):
            self.question = self.question.strip()
            if not self.question:
                raise ValueError("질문을 입력해 주세요.")
            return self

    @app.post("/api/applications/{application_id}/ask")
    def ask_application(application_id: str, request: AskInput) -> dict:
        """Answer from the latest approved-rule check, without writing to the DB."""
        if not DB_PATH.is_file():
            raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
        with closing(sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            application = _get_record(connection, "applications", application_id)
            if application is None:
                raise HTTPException(status_code=404, detail="신청을 찾지 못했습니다.")
            check_id = application.get("latest_check_id")
            check = _get_record(connection, "checks", check_id) if check_id else None
            if check is None or check.get("application_id") != application_id:
                raise HTTPException(status_code=409, detail="먼저 서류 검수를 실행해주세요.")
            notice_id = application["notice_id"]
            notice = _get_record(connection, "notices", notice_id)
            rule_set = _get_record(connection, "rule_sets", notice_id)
            previous_id = check.get("previous_check_id")
            previous = _get_record(connection, "checks", previous_id) if previous_id else None
        if (notice is None or rule_set is None or notice.get("approval_status") != "approved"
                or rule_set.get("approval_status") != "approved" or not notice.get("check_supported")
                or check.get("rule_version") != notice.get("rules_version")
                or check.get("rule_version") != rule_set.get("version")):
            raise HTTPException(status_code=409, detail="현재 승인 규칙과 검수 결과의 버전이 일치하지 않습니다.")
        if previous and previous.get("application_id") != application_id:
            previous = None
        return answer_question(request.question, check, rule_set, previous)
