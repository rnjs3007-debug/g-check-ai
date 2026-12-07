"""Run both fictional demo paths against the actual bundled PDFs and API."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
UPLOADS = ROOT / "data/synthetic/uploads"


def _request(client: TestClient, method: str, url: str, **kwargs) -> dict:
    response = client.request(method, url, **kwargs)
    if response.status_code >= 400:
        raise RuntimeError(f"{method} {url}: HTTP {response.status_code}: {response.text}")
    return response.json()


def _upload(client: TestClient, file_name: str, document_type: str, application_id: str) -> dict:
    path = UPLOADS / file_name
    result = _request(
        client, "POST", "/api/documents",
        data={"purpose": "application", "document_type": document_type},
        files={"file": (file_name, path.read_bytes(), "application/pdf")},
    )
    job = _request(client, "GET", f"/api/jobs/{result['job_id']}")
    if job["state"] != "succeeded":
        raise RuntimeError(f"{file_name}: extraction failed: {job.get('error')}")
    document_id = job["document_id"]
    if document_type == "business_registration":
        _request(client, "PATCH", f"/api/documents/{document_id}/fields",
                 json={"fields": job["fields"], "confirmed": True})
    else:
        _request(client, "PATCH", f"/api/documents/{document_id}/review",
                 json={"document_type": document_type, "confirmed": True})
        _request(client, "PATCH", f"/api/documents/{document_id}/content",
                 json={"fields": job["fields"], "confirmed": True})
    _request(client, "PATCH", f"/api/applications/{application_id}/documents",
             json={"document_id": document_id})
    return job


def _check(client: TestClient, application_id: str, expected: str) -> dict:
    result = _request(client, "POST", f"/api/applications/{application_id}/checks")
    if result["overall_status"] != expected:
        raise AssertionError(f"{application_id}: expected {expected}, got {result['overall_status']}")
    if not all(item.get("notice_evidence") for item in result["items"]):
        raise AssertionError("A check item lacks notice evidence")
    if expected != "missing" and not all(item.get("document_evidence") for item in result["items"]):
        raise AssertionError("A submitted document lacks comparison evidence")
    return result


def run() -> dict:
    # The verifier never touches the normal runtime DB or normal upload folder.
    with tempfile.TemporaryDirectory(prefix="g-check-demo-") as temporary:
        os.environ["G_CHECK_DATABASE_PATH"] = str(Path(temporary) / "demo.sqlite3")
        os.environ["G_CHECK_UPLOAD_DIR"] = str(Path(temporary) / "uploads")
        os.environ["G_CHECK_LOCAL_AI"] = "0"
        os.environ["G_CHECK_ENABLE_LOCAL_APPROVAL"] = "0"
        from backend.app.main import app
        from backend.scripts.seed_demo import run as seed_demo

        seed_demo()
        with TestClient(app) as client:
            if _request(client, "GET", "/api/notices")["items"]:
                raise AssertionError("Closed demo notices appeared in current notices")
            real_notices = [item for item in _request(client, "GET", "/api/admin/notices")["items"]
                            if item["notice_id"] in {"jinju-2026-youth-exam-fee",
                                                     "changwon-2026-environment"}]
            if len(real_notices) != 2 or any(
                item["application_status"] != "closed" or not item["demo_only"]
                for item in real_notices
            ):
                raise AssertionError("Real closed notices appeared as current")
            h2_notices = [item for item in _request(client, "GET", "/api/admin/notices")["items"]
                          if item["notice_id"] == "changwon-2026h2-environment"]
            if len(h2_notices) != 1 or any(
                item["application_status"] != "open" or item["demo_only"]
                or item["approval_status"] != "draft" or item["check_supported"]
                for item in h2_notices
            ):
                raise AssertionError("H2 Changwon must remain an open, non-demo draft")

            personal = _request(client, "POST", "/api/profiles", json={
                "applicant_type": "individual", "region": {"province": "경상남도", "city": "진주시"},
                "current_status": "job_seeker", "interests": ["취업"], "confirmed": True,
            })
            personal_candidates = _request(client, "POST", "/api/recommendations", json={
                "profile_id": personal["profile_id"], "mode": "demo",
            })["items"]
            if [item["notice_id"] for item in personal_candidates] != ["synthetic-demo-personal"]:
                raise AssertionError("Personal demo recommendation differs from the fixture")
            personal_app = _request(client, "POST", "/api/applications", json={
                "profile_id": personal["profile_id"], "notice_id": "synthetic-demo-personal",
            })["application_id"]
            personal_missing = _check(client, personal_app, "missing")
            _request(client, "PATCH", f"/api/applications/{personal_app}/facts", json={
                "applicant_name": "가상신청자", "application_date": "2026-09-30", "confirmed": True,
            })
            _upload(client, "personal_exam_bad.pdf", "exam_proof", personal_app)
            _upload(client, "residence_previous_month.pdf", "residence_record", personal_app)
            personal_mismatch = _check(client, personal_app, "mismatch")
            personal_notifications = f"/api/notifications?profile_id={personal['profile_id']}"
            if not _request(client, "GET", personal_notifications)["items"]:
                raise AssertionError("Personal mismatch did not create a follow-up")
            _upload(client, "personal_exam_good.pdf", "exam_proof", personal_app)
            _upload(client, "residence_good.pdf", "residence_record", personal_app)
            personal_fixed = _check(client, personal_app, "ok")
            if not personal_fixed["can_mark_ready"] or not personal_fixed["previous_check_id"]:
                raise AssertionError("Personal recheck did not retain its previous result")
            if _request(client, "GET", personal_notifications)["items"]:
                raise AssertionError("Resolved personal follow-ups remained active")

            business = _request(client, "POST", "/api/profiles", json={
                "applicant_type": "business", "region": {"province": "경상남도", "city": "창원시"},
                "interests": ["시설개선"], "business": {"name": "가상상점",
                    "registration_number": "123-45-67890"}, "confirmed": True,
            })
            business_candidates = _request(client, "POST", "/api/recommendations", json={
                "profile_id": business["profile_id"], "mode": "demo",
            })["items"]
            if [item["notice_id"] for item in business_candidates] != ["synthetic-demo-business"]:
                raise AssertionError("Business demo recommendation differs from the fixture")
            business_app = _request(client, "POST", "/api/applications", json={
                "profile_id": business["profile_id"], "notice_id": "synthetic-demo-business",
            })["application_id"]
            business_missing = _check(client, business_app, "missing")
            _upload(client, "business_mismatch.pdf", "business_registration", business_app)
            business_mismatch = _check(client, business_app, "mismatch")
            business_notifications = f"/api/notifications?profile_id={business['profile_id']}"
            if not _request(client, "GET", business_notifications)["items"]:
                raise AssertionError("Business mismatch did not create a follow-up")
            _upload(client, "business_good.pdf", "business_registration", business_app)
            business_fixed = _check(client, business_app, "ok")
            if not business_fixed["can_mark_ready"] or not business_fixed["previous_check_id"]:
                raise AssertionError("Business recheck did not retain its previous result")
            if _request(client, "GET", business_notifications)["items"]:
                raise AssertionError("Resolved business follow-ups remained active")

            return {
                "fixture_type": "synthetic_only", "current_notice_count": 0,
                "real_draft_count": sum(item["approval_status"] == "draft"
                                        for item in real_notices + h2_notices),
                "personal": [item["overall_status"] for item in
                             (personal_missing, personal_mismatch, personal_fixed)],
                "business": [item["overall_status"] for item in
                             (business_missing, business_mismatch, business_fixed)],
                "personal_rules": len(personal_fixed["items"]),
                "business_rules": len(business_fixed["items"]),
                "follow_ups_resolved": True,
                "frontend_verified": False,
            }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
