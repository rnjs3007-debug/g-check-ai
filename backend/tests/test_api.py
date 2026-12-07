"""Meaningful API checks using generated, fictional documents."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from PIL import Image, ImageDraw, ImageFont


def _synthetic_registration(registration_number: str = "123-45-67890") -> bytes:
    pdfmetrics.registerFont(TTFont("TestKorean", "C:/Windows/Fonts/malgun.ttf"))
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.setFont("TestKorean", 12)
    for index, line in enumerate(
        ["상호: 가상상점", f"사업자등록번호: {registration_number}", "사업장 주소: 경상남도 진주시 가상로 1", "개업일자: 2024-03-01"]
    ):
        page.drawString(50, 750 - 24 * index, line)
    page.save()
    return buffer.getvalue()


def _synthetic_registration_image() -> bytes:
    image = Image.new("RGB", (1400, 420), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 52)
    draw.text((40, 25), "상호: 가상상점", font=font, fill="black")
    draw.text((40, 135), "사업자등록번호: 123-45-67890", font=font, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _synthetic_scanned_registration() -> bytes:
    image = Image.open(io.BytesIO(_synthetic_registration_image()))
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.drawImage(ImageReader(image), 30, 520, width=540, height=162)
    page.save()
    return buffer.getvalue()


def _synthetic_personal_proof() -> bytes:
    pdfmetrics.registerFont(TTFont("TestKorean", "C:/Windows/Fonts/malgun.ttf"))
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.setFont("TestKorean", 12)
    page.drawString(50, 750, "가상 응시확인서: 합성 시험 자료")
    page.save()
    return buffer.getvalue()


class ApiTest(unittest.TestCase):
    def setUp(self):
        from backend.app import main
        ai_setting = patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"})
        ai_setting.start()
        self.addCleanup(ai_setting.stop)
        temporary = tempfile.TemporaryDirectory()
        self.temp = temporary
        self.addCleanup(temporary.cleanup)
        for name, value in (("DB_PATH", Path(temporary.name) / "test.sqlite3"),
                            ("UPLOAD_DIR", Path(temporary.name) / "uploads")):
            patcher = patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def test_health_and_both_profile_types(self):
        self.assertEqual(self.client.get("/api/health").json()["status"], "ok")
        individual = {
            "applicant_type": "individual", "region": {"province": "경상남도", "city": "진주시"},
            "current_status": "job_seeker", "interests": ["취업"], "business": None, "confirmed": True,
        }
        created = self.client.post("/api/profiles", json=individual)
        self.assertEqual(created.status_code, 201)
        profile_id = created.json()["profile_id"]
        self.assertEqual(self.client.get(f"/api/profiles/{profile_id}").json()["business"], None)
        business = {
            **individual, "applicant_type": "business", "business": {"name": "가상상점"},
        }
        self.assertEqual(self.client.post("/api/profiles", json=business).status_code, 201)
        self.assertEqual(self.client.patch(f"/api/profiles/{profile_id}", json=individual).status_code, 200)
        self.assertEqual(self.client.post("/api/profiles", json={**individual, "business": {"name": "오류"}}).status_code, 422)

    def test_notice_drafts_never_appear_in_current_recommendations(self):
        drafts = self.client.get("/api/admin/notices")
        self.assertEqual(drafts.status_code, 200)
        self.assertEqual({item["notice_id"] for item in drafts.json()["items"]}, {
            "jinju-2026-youth-exam-fee", "changwon-2026-environment", "changwon-2026h2-environment",
        })
        for item in drafts.json()["items"]:
            self.assertEqual(item["approval_status"], "draft")
            self.assertFalse(item["check_supported"])
            if item["notice_id"] == "changwon-2026h2-environment":
                self.assertEqual(item["application_status"], "open")
                self.assertFalse(item["demo_only"])
            else:
                self.assertEqual(item["application_status"], "closed")
                self.assertTrue(item["demo_only"])
        self.assertEqual(self.client.get("/api/notices").json(), {"items": []})

        from backend.app import main
        sample = next(item for item in drafts.json()["items"]
                      if item["notice_id"] == "changwon-2026-environment")
        for overrides, expected_count in (
            ({"approval_status": "approved"}, 0),
            ({"application_status": "open"}, 0),
            ({"approval_status": "approved", "application_status": "open"}, 0),
            ({"approval_status": "approved", "application_status": "open", "demo_only": False}, 0),
            ({"approval_status": "approved", "application_status": "open", "demo_only": False,
              "opens_on": None, "closes_on": "9999-12-31"}, 1),
        ):
            changed = {**sample, **overrides}
            with main._db() as connection:
                connection.execute("UPDATE notices SET payload = ? WHERE id = ?", (
                    json.dumps(changed, ensure_ascii=False), sample["notice_id"],
                ))
            self.assertEqual(len(self.client.get("/api/notices").json()["items"]), expected_count)

    def test_pdf_upload_with_page_evidence(self):
        response = self.client.post(
            "/api/documents",
            data={"purpose": "profile", "document_type": "business_registration"},
            files={"file": ("가상_사업자등록증.pdf", _synthetic_registration(), "application/pdf")},
        )
        self.assertEqual(response.status_code, 202)
        job = self.client.get(f"/api/jobs/{response.json()['job_id']}").json()
        self.assertEqual(job["state"], "succeeded")
        self.assertEqual(job["fields"]["name"], "가상상점")
        self.assertEqual(job["fields"]["registration_number"], "123-45-67890")
        self.assertEqual(job["evidence"]["name"]["page"], 1)
        self.assertEqual(job["evidence"]["name"]["file_name"], "가상_사업자등록증.pdf")
        self.assertTrue(job["requires_confirmation"])

        corrected_fields = {**job["fields"], "name": "확인한 가상상점"}
        self.assertEqual(
            self.client.patch(f"/api/documents/{response.json()['document_id']}/fields",
                json={"fields": {"name": "일부만 입력"}, "confirmed": True}).status_code,
            422,
        )
        confirmed = self.client.patch(
            f"/api/documents/{response.json()['document_id']}/fields",
            json={"fields": corrected_fields, "confirmed": True},
        )
        self.assertEqual(confirmed.status_code, 200)
        self.assertFalse(confirmed.json()["requires_confirmation"])
        self.assertEqual(confirmed.json()["extracted_fields"]["name"], "가상상점")
        self.assertEqual(confirmed.json()["fields"]["name"], "확인한 가상상점")
        self.assertEqual(confirmed.json()["field_sources"]["name"], "user_corrected")
        self.assertNotIn("name", confirmed.json()["evidence"])
        self.assertEqual(
            self.client.patch("/api/documents/not-found/fields",
                json={"fields": corrected_fields, "confirmed": True}).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(f"/api/documents/{response.json()['document_id']}/fields",
                json={"fields": corrected_fields, "confirmed": True}).status_code,
            409,
        )

    def test_local_korean_ocr_image(self):
        model_dir = Path(__file__).resolve().parents[2] / "models" / "rapidocr"
        if not (model_dir / "korean_PP-OCRv4_rec_mobile.onnx").exists():
            self.skipTest("로컬 OCR 모델 준비 전")
        response = self.client.post(
            "/api/documents", data={"purpose": "profile", "document_type": "business_registration"},
            files={"file": ("가상_등록증.png", _synthetic_registration_image(), "image/png")},
        )
        self.assertEqual(response.status_code, 202)
        job = self.client.get(f"/api/jobs/{response.json()['job_id']}").json()
        self.assertEqual(job["state"], "succeeded")
        self.assertEqual(job["fields"]["name"], "가상상점")
        self.assertEqual(job["evidence"]["name"]["page"], 1)
        self.assertEqual(job["extraction_method"], "rapidocr_korean_local")

    def test_scanned_pdf_uses_local_ocr_and_keeps_page_evidence(self):
        model_dir = Path(__file__).resolve().parents[2] / "models" / "rapidocr"
        if not (model_dir / "korean_PP-OCRv4_rec_mobile.onnx").exists():
            self.skipTest("로컬 OCR 모델 준비 전")
        scanned = _synthetic_scanned_registration()
        from backend.app.extract import _pdf_pages
        self.assertEqual(_pdf_pages(scanned), [""])
        response = self.client.post(
            "/api/documents", data={"purpose": "profile", "document_type": "business_registration"},
            files={"file": ("가상_스캔등록증.pdf", scanned, "application/pdf")},
        )
        job = self.client.get(f"/api/jobs/{response.json()['job_id']}").json()
        self.assertEqual(job["state"], "succeeded")
        self.assertEqual(job["fields"]["name"], "가상상점")
        self.assertEqual(job["fields"]["registration_number"], "123-45-67890")
        self.assertEqual(job["evidence"]["name"]["page"], 1)
        self.assertEqual(job["extraction_method"], "scanned_pdf_rapidocr_korean_local")
        with patch.dict(os.environ, {"G_CHECK_OCR_MODEL_DIR": str(Path(self.temp.name) / "missing_models")}):
            failed = self.client.post(
                "/api/documents", data={"purpose": "profile", "document_type": "business_registration"},
                files={"file": ("가상_스캔등록증.pdf", scanned, "application/pdf")},
            )
            failed_job = self.client.get(f"/api/jobs/{failed.json()['job_id']}").json()
            self.assertEqual(failed_job["state"], "failed")
            self.assertEqual(failed_job["error"]["code"], "OCR_UNAVAILABLE")

    def test_scanned_pdf_page_limits_fail_before_rendering(self):
        def upload(pdf: bytes) -> dict:
            response = self.client.post(
                "/api/documents", data={"purpose": "profile", "document_type": "business_registration"},
                files={"file": ("가상_스캔.pdf", pdf, "application/pdf")},
            )
            self.assertEqual(response.status_code, 202)
            return self.client.get(f"/api/jobs/{response.json()['job_id']}").json()

        long_buffer = io.BytesIO()
        long_pdf = canvas.Canvas(long_buffer)
        for _ in range(11):
            long_pdf.showPage()
        long_pdf.save()
        long_job = upload(long_buffer.getvalue())
        self.assertEqual(long_job["state"], "failed")
        self.assertEqual(long_job["error"]["code"], "SCAN_PDF_TOO_LONG")

        large_buffer = io.BytesIO()
        large_pdf = canvas.Canvas(large_buffer, pagesize=(3000, 3000))
        large_pdf.showPage()
        large_pdf.save()
        with patch("backend.app.extract._ready_ocr_engine") as engine:
            large_job = upload(large_buffer.getvalue())
        engine.assert_called_once()
        self.assertEqual(large_job["state"], "failed")
        self.assertEqual(large_job["error"]["code"], "SCAN_PDF_TOO_LARGE")

    def test_text_and_image_pages_keep_pdf_success_but_missing_field_needs_review(self):
        from backend.app.extract import _pdf_pages
        from backend.app.rules import evaluate_rules

        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer)
        pdfmetrics.registerFont(TTFont("MixedKorean", "C:/Windows/Fonts/malgun.ttf"))
        pdf.setFont("MixedKorean", 12)
        pdf.drawString(50, 750, "상호: 합성혼합문서")
        pdf.showPage()
        pdf.drawImage(ImageReader(io.BytesIO(_synthetic_registration_image())), 50, 500, 500, 150)
        pdf.showPage()
        pdf.save()
        self.assertEqual(len(_pdf_pages(buffer.getvalue())), 2)
        self.assertFalse(_pdf_pages(buffer.getvalue())[1].strip())
        with patch("backend.app.extract._ready_ocr_engine") as engine:
            response = self.client.post("/api/documents", data={
                "purpose": "application", "document_type": "business_registration",
            }, files={"file": ("synthetic-mixed.pdf", buffer.getvalue(), "application/pdf")})
        engine.assert_not_called()
        self.assertEqual(response.status_code, 202)
        job = self.client.get(f"/api/jobs/{response.json()['job_id']}").json()
        self.assertEqual(job["state"], "succeeded")
        self.assertEqual(job["extraction_method"], "pdf_text")
        self.assertEqual(job["pages_read"], 2)
        self.assertEqual(job["fields"]["name"], "합성혼합문서")
        self.assertIsNone(job["fields"]["registration_number"])
        self.assertEqual(job["evidence"]["name"]["page"], 1)
        self.assertTrue(job["requires_confirmation"])
        self.assertNotIn("PARTIAL_READABLE_TEXT", job.get("error", {}).get("code", ""))

        checked = evaluate_rules({"approval_status": "approved", "version": "synthetic-v1", "rules": [{
            "rule_id": "synthetic-number", "kind": "field_match", "document_type": "business_registration",
            "field": "registration_number", "expected_key": "registration_number",
            "notice_evidence": {"file_name": "synthetic-notice.pdf", "page": 1, "quote": "합성 번호 비교"},
        }]}, {"business_registration": {
            "readable": True, "requires_confirmation": False, "fields_confirmed": True,
            "fields": job["fields"], "evidence": job["evidence"], "file_name": job["file_name"],
        }}, {"registration_number": "123-45-67890"})
        self.assertEqual(checked["overall_status"], "needs_review")
        self.assertFalse(checked["can_mark_ready"])

    def test_all_textless_pdf_ocr_error_contract(self):
        scanned = _synthetic_scanned_registration()

        def upload():
            response = self.client.post("/api/documents", data={
                "purpose": "profile", "document_type": "business_registration",
            }, files={"file": ("synthetic-scanned.pdf", scanned, "application/pdf")})
            self.assertEqual(response.status_code, 202)
            return self.client.get(f"/api/jobs/{response.json()['job_id']}").json()

        with patch.dict(os.environ, {"G_CHECK_OCR_MODEL_DIR": str(Path(self.temp.name) / "no-models")}):
            unavailable = upload()
        self.assertEqual(unavailable["state"], "failed")
        self.assertEqual(unavailable["error"]["code"], "OCR_UNAVAILABLE")

        with patch("backend.app.extract._ready_ocr_engine", return_value=lambda _image: SimpleNamespace(txts=[])):
            unreadable = upload()
        self.assertEqual(unreadable["state"], "failed")
        self.assertEqual(unreadable["error"]["code"], "NO_READABLE_TEXT")

        def broken_ocr(_image):
            raise RuntimeError("synthetic OCR failure")

        with patch("backend.app.extract._ready_ocr_engine", return_value=broken_ocr):
            broken = upload()
        self.assertEqual(broken["state"], "failed")
        self.assertEqual(broken["error"]["code"], "SCAN_PDF_OCR_FAILED")

    def test_unreadable_and_invalid_inputs_are_not_success(self):
        bad_pdf = self.client.post(
            "/api/documents", data={"purpose": "application"},
            files={"file": ("깨진.pdf", b"%PDF-broken", "application/pdf")},
        )
        job = self.client.get(f"/api/jobs/{bad_pdf.json()['job_id']}").json()
        self.assertEqual(job["state"], "failed")
        self.assertIn(job["error"]["code"], {"UNREADABLE_PDF", "NO_READABLE_TEXT"})
        self.assertEqual(
            self.client.post("/api/documents", data={"purpose": "profile"},
                files={"file": ("거짓.pdf", b"not a pdf", "application/pdf")}).status_code,
            415,
        )
        self.assertEqual(self.client.get("/api/jobs/does-not-exist").status_code, 404)

    def test_unapproved_real_notice_cannot_run_a_check(self):
        profile = self.client.post("/api/profiles", json={
            "applicant_type": "individual", "region": {"province": "경상남도", "city": "진주시"},
            "current_status": "job_seeker", "confirmed": True,
        }).json()
        app = self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": "jinju-2026-youth-exam-fee",
        })
        self.assertEqual(app.status_code, 201)
        self.assertTrue(app.json()["demo_only"])
        self.assertEqual(self.client.post(f"/api/applications/{app.json()['application_id']}/checks").status_code, 409)
        self.assertEqual(self.client.get(f"/api/notifications?profile_id={profile['profile_id']}").json(), {"items": []})
        self.assertEqual(self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": "changwon-2026-environment",
        }).status_code, 409)

    def test_h2_changwon_notice_is_open_draft_and_check_is_blocked(self):
        notice_id = "changwon-2026h2-environment"
        notice = next(item for item in self.client.get("/api/admin/notices").json()["items"]
                      if item["notice_id"] == notice_id)
        self.assertEqual((notice["application_status"], notice["demo_only"], notice["approval_status"]),
                         ("open", False, "draft"))
        self.assertNotIn(notice_id, {item["notice_id"] for item in self.client.get("/api/notices").json()["items"]})
        candidate = self.client.get(f"/api/admin/notices/{notice_id}/rules")
        self.assertEqual(candidate.status_code, 200)
        self.assertEqual(candidate.json()["candidate_rule_count"], 47)
        self.assertEqual(candidate.json()["blockers"], [
            "changwon-region: 공고문에 창원시 소재를 직접 요건으로 명시한 문구 없음. 사람 확인 필요"
        ])
        profile = self.client.post("/api/profiles", json={
            "applicant_type": "business", "region": {"province": "경상남도", "city": "창원시"},
            "business": {"name": "가상상점"}, "confirmed": True,
        }).json()
        application = self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": notice_id,
        })
        self.assertEqual(application.status_code, 201)
        self.assertFalse(application.json()["demo_only"])
        self.assertEqual(self.client.post(
            f"/api/applications/{application.json()['application_id']}/checks").status_code, 409)

    def test_synthetic_business_application_rechecks_after_replacement(self):
        from backend.app import main
        notice_id = "synthetic-approved-business-test"
        notice = {
            "notice_id": notice_id, "applicant_type": "business", "approval_status": "approved",
            "application_status": "closed", "demo_only": True, "check_supported": True,
            "rules_version": "test-v1",
        }
        rule_set = {"approval_status": "approved", "version": "test-v1", "rules": [{
            "rule_id": "business-number", "kind": "field_match",
            "document_type": "business_registration", "field": "registration_number",
            "expected_key": "registration_number",
            "notice_evidence": {"file_name": "합성_공고.pdf", "page": 2, "quote": "합성 시험용 일치 조건"},
        }]}
        with main._db() as connection:
            connection.execute("INSERT INTO notices VALUES (?, ?, ?)",
                               (notice_id, json.dumps(notice, ensure_ascii=False), "test"))
            connection.execute("INSERT INTO rule_sets VALUES (?, ?, ?)",
                               (notice_id, json.dumps(rule_set, ensure_ascii=False), "test"))
        profile = self.client.post("/api/profiles", json={
            "applicant_type": "business", "region": {"province": "경상남도", "city": "진주시"},
            "business": {"registration_number": "123-45-67890"}, "confirmed": True,
        }).json()
        application = self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": notice_id,
        }).json()
        app_id = application["application_id"]
        first = self.client.post(f"/api/applications/{app_id}/checks")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.json()["overall_status"], "missing")
        self.assertFalse(first.json()["can_mark_ready"])
        notification_url = f"/api/notifications?profile_id={profile['profile_id']}"
        first_notifications = self.client.get(notification_url).json()["items"]
        self.assertEqual(len(first_notifications), 1)
        self.assertEqual(first_notifications[0]["kind"], "missing_document")
        notification_id = first_notifications[0]["notification_id"]
        repeated = self.client.post(f"/api/applications/{app_id}/checks")
        self.assertEqual(repeated.status_code, 201)
        self.assertEqual(self.client.get(notification_url).json()["items"][0]["notification_id"], notification_id)
        self.assertEqual(self.client.patch(f"/api/notifications/{notification_id}", json={
            "profile_id": "another-profile", "read": True,
        }).status_code, 404)
        marked = self.client.patch(f"/api/notifications/{notification_id}", json={
            "profile_id": profile["profile_id"], "read": True,
        })
        self.assertEqual(marked.status_code, 200)
        self.assertIsNotNone(marked.json()["read_at"])

        for number, expected_status in (("999-88-77777", "mismatch"), ("123-45-67890", "ok")):
            uploaded = self.client.post("/api/documents", data={
                "purpose": "application", "document_type": "business_registration",
            }, files={"file": ("합성_등록증.pdf", _synthetic_registration(number), "application/pdf")})
            self.assertEqual(uploaded.status_code, 202)
            job = self.client.get(f"/api/jobs/{uploaded.json()['job_id']}").json()
            self.assertEqual(job["purpose"], "application")
            self.assertEqual(self.client.patch(f"/api/documents/{uploaded.json()['document_id']}/fields", json={
                "fields": job["fields"], "confirmed": True,
            }).status_code, 200)
            attached = self.client.patch(f"/api/applications/{app_id}/documents", json={
                "document_id": uploaded.json()["document_id"],
            })
            self.assertEqual(attached.status_code, 200)
            checked = self.client.post(f"/api/applications/{app_id}/checks")
            self.assertEqual(checked.status_code, 201)
            self.assertEqual(checked.json()["overall_status"], expected_status)
            active_kinds = {item["kind"] for item in self.client.get(notification_url).json()["items"]}
            self.assertEqual(active_kinds, {"recheck_needed"} if expected_status == "mismatch" else set())

        latest = checked.json()
        self.assertTrue(latest["can_mark_ready"])
        self.assertEqual(latest["items"][0]["previous_status"], "mismatch")
        self.assertTrue(latest["items"][0]["resolved"])
        self.assertEqual(len(self.client.get(f"/api/applications/{app_id}").json()["documents"]), 2)
        self.assertEqual([item["active"] for item in attached.json()["documents"]], [False, True])
        self.assertEqual(self.client.get(f"/api/checks/{latest['check_id']}").json(), latest)
        history = self.client.get(notification_url + "&include_resolved=true").json()["items"]
        self.assertEqual({item["kind"] for item in history}, {"missing_document", "recheck_needed"})
        self.assertTrue(all(item["resolved_at"] for item in history))
        with main._db() as connection:
            revised_notice = {**notice, "rules_version": "test-v2"}
            revised_rules = {**rule_set, "version": "test-v2"}
            connection.execute("UPDATE notices SET payload = ? WHERE id = ?",
                               (json.dumps(revised_notice, ensure_ascii=False), notice_id))
            connection.execute("UPDATE rule_sets SET payload = ? WHERE notice_id = ?",
                               (json.dumps(revised_rules, ensure_ascii=False), notice_id))
        new_basis = self.client.post(f"/api/applications/{app_id}/checks")
        self.assertEqual(new_basis.status_code, 201)
        self.assertTrue(new_basis.json()["comparison_basis_changed"])
        self.assertEqual(new_basis.json()["previous_check_id"], latest["check_id"])
        self.assertIsNone(new_basis.json()["items"][0]["previous_status"])
        self.assertFalse(new_basis.json()["items"][0]["resolved"])

    def test_synthetic_personal_document_requires_explicit_type_review(self):
        from backend.app import main
        notice_id = "synthetic-approved-personal-test"
        notice = {
            "notice_id": notice_id, "applicant_type": "individual", "approval_status": "approved",
            "application_status": "closed", "demo_only": True, "check_supported": True,
            "rules_version": "test-v1",
        }
        rule_set = {"approval_status": "approved", "version": "test-v1", "rules": [{
            "rule_id": "exam-proof", "kind": "required_document", "document_type": "exam_proof",
            "notice_evidence": {"file_name": "합성_개인공고.pdf", "page": 2, "quote": "합성 시험용 응시확인서 제출 조건"},
        }]}
        with main._db() as connection:
            connection.execute("INSERT INTO notices VALUES (?, ?, ?)",
                               (notice_id, json.dumps(notice, ensure_ascii=False), "test"))
            connection.execute("INSERT INTO rule_sets VALUES (?, ?, ?)",
                               (notice_id, json.dumps(rule_set, ensure_ascii=False), "test"))
        profile = self.client.post("/api/profiles", json={
            "applicant_type": "individual", "region": {"province": "경상남도", "city": "진주시"},
            "current_status": "job_seeker", "confirmed": True,
        }).json()
        application = self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": notice_id,
        }).json()
        app_id = application["application_id"]
        missing = self.client.post(f"/api/applications/{app_id}/checks").json()
        self.assertEqual(missing["overall_status"], "missing")
        uploaded = self.client.post("/api/documents", data={
            "purpose": "application", "document_type": "exam_proof",
        }, files={"file": ("합성_응시확인서.pdf", _synthetic_personal_proof(), "application/pdf")})
        self.assertEqual(uploaded.status_code, 202)
        doc_id = uploaded.json()["document_id"]
        self.assertEqual(self.client.patch(f"/api/applications/{app_id}/documents", json={
            "document_id": doc_id,
        }).status_code, 200)
        unreviewed = self.client.post(f"/api/applications/{app_id}/checks").json()
        self.assertEqual(unreviewed["overall_status"], "needs_review")
        self.assertFalse(unreviewed["can_mark_ready"])
        notification_url = f"/api/notifications?profile_id={profile['profile_id']}"
        self.assertEqual({item["kind"] for item in self.client.get(notification_url).json()["items"]},
                         {"recheck_needed"})
        self.assertEqual(self.client.patch(f"/api/documents/{doc_id}/review", json={
            "confirmed": True, "document_type": "other_type",
        }).status_code, 409)
        reviewed = self.client.patch(f"/api/documents/{doc_id}/review", json={
            "confirmed": True, "document_type": "exam_proof",
        })
        self.assertEqual(reviewed.status_code, 200)
        self.assertEqual(reviewed.json()["confirmation_source"], "user_document_type_review")
        self.assertEqual(self.client.patch(f"/api/documents/{doc_id}/review", json={
            "confirmed": True, "document_type": "exam_proof",
        }).status_code, 409)
        checked = self.client.post(f"/api/applications/{app_id}/checks").json()
        self.assertEqual(checked["overall_status"], "ok")
        self.assertEqual(self.client.get(notification_url).json(), {"items": []})
        self.assertTrue(checked["items"][0]["resolved"])
        self.assertEqual(checked["items"][0]["document_evidence"][0]["file_name"], "합성_응시확인서.pdf")
        self.assertIsNone(checked["items"][0]["document_evidence"][0]["page"])

    def test_real_candidate_evidence_without_approval(self):
        notice_id = "jinju-2026-youth-exam-fee"
        candidate = self.client.get(f"/api/admin/notices/{notice_id}/rules")
        self.assertEqual(candidate.status_code, 200)
        self.assertEqual(candidate.json()["approval_status"], "draft")
        self.assertEqual(candidate.json()["blockers"], [])
        self.assertEqual(len(candidate.json()["rules"]), 23)
        for rule_id in ("jinju-system-application", "jinju-system-consent"):
            system_input = next(item for item in candidate.json()["rules"] if item["rule_id"] == rule_id)
            self.assertEqual(system_input["notice_evidence"]["page"], 2)
        from backend.app.rules import evaluate_rules
        approved_draft = {"approval_status": "approved", "version": "synthetic-test",
                          "rules": candidate.json()["rules"]}
        exam_document = {"exam_proof": {"file_name": "합성_응시확인서.pdf", "readable": True,
                                        "requires_confirmation": False, "fields_confirmed": True,
                                        "fields": {"exam_date": "2025-12-31"}}}
        before = evaluate_rules(approved_draft, exam_document)
        self.assertEqual(next(item for item in before["items"] if item["rule_id"] == "jinju-exam-date")["status"], "mismatch")
        exam_document["exam_proof"]["fields"]["exam_date"] = "2026-01-01"
        after = evaluate_rules(approved_draft, exam_document)
        self.assertEqual(next(item for item in after["items"] if item["rule_id"] == "jinju-exam-date")["status"], "ok")
        self.assertFalse(after["can_mark_ready"])
        changwon = self.client.get("/api/admin/notices/changwon-2026-environment/rules").json()
        self.assertEqual(changwon["candidate_rule_count"], 44)
        self.assertEqual(changwon["application_rule_count"], 35)
        self.assertEqual(len(changwon["deferred_rule_ids"]), 9)
        self.assertEqual(len(changwon["blockers"]), 7)
        self.assertTrue(any("changwon-region" in reason for reason in changwon["blockers"]))
        self.assertTrue(any("changwon-app-form" in reason for reason in changwon["blockers"]))

    def _synthetic_approval_fixture(self):
        from backend.app import main
        notice_id = "synthetic-open-approval-test"
        notice = {
            "notice_id": notice_id, "title": "합성 접수 공고", "applicant_type": "business",
            "region": {"province": "경상남도", "city": "창원시"},
            "application_status": "open", "opens_on": "2026-01-01", "closes_on": "2026-12-31",
            "demo_only": False, "approval_status": "draft", "check_supported": False,
        }
        with main._db() as connection:
            connection.execute("INSERT INTO notices VALUES (?, ?, ?)",
                               (notice_id, json.dumps(notice, ensure_ascii=False), main._now()))
        reviewed = {"rules": [{"rule_id": "synthetic-review", "kind": "manual_review",
                              "document_type": None, "review_message": "사람 확인", "next_action": "사람 확인",
                              "notice_evidence": {"file_name": "synthetic.pdf", "page": 1,
                                                  "quote": "합성 공고"}}],
                    "blockers": [], "warnings": [], "candidate_sha256": "a" * 64,
                    "source_sha256": "b" * 64}
        body = {"reviewers": ["아름", "지현"], "reviewed_on": "2026-10-01",
                "review_note": "합성 자료를 사용한 두 사람의 검토 기록",
                "candidate_sha256": reviewed["candidate_sha256"],
                "source_sha256": reviewed["source_sha256"]}
        return notice_id, reviewed, body

    def test_synthetic_open_approval_enters_current_recommendations(self):
        from backend.app import main
        notice_id, reviewed, body = self._synthetic_approval_fixture()
        url = f"/api/admin/notices/{notice_id}/approve"
        with patch.dict(os.environ, {"G_CHECK_ENABLE_LOCAL_APPROVAL": "1"}), \
                patch.object(main, "_candidate_review", return_value=reviewed):
            approved = self.client.post(url, json=body)
        self.assertEqual(approved.status_code, 200)
        self.assertEqual((approved.json()["application_status"], approved.json()["demo_only"]),
                         ("open", False))
        self.assertIn(notice_id, {item["notice_id"] for item in self.client.get("/api/notices").json()["items"]})
        profile = self.client.post("/api/profiles", json={
            "applicant_type": "business", "region": {"province": "경상남도", "city": "창원시"},
            "business": {"name": "가상상점"}, "confirmed": True,
        }).json()
        recommended = self.client.post("/api/recommendations", json={
            "profile_id": profile["profile_id"], "mode": "current",
        }).json()
        self.assertIn(notice_id, {item["notice_id"] for item in recommended["items"]})
        with main._db() as connection:
            stored = main._get_record(connection, "rule_sets", notice_id)
        self.assertEqual(stored["review_note"], body["review_note"])

    def test_synthetic_approval_rejects_invalid_review_records(self):
        from backend.app import main
        notice_id, reviewed, body = self._synthetic_approval_fixture()
        url = f"/api/admin/notices/{notice_id}/approve"
        self.assertEqual(self.client.post(url, json=body).status_code, 403)
        cases = (
            ({"reviewers": ["아름"]}, 422),
            ({"reviewers": ["아름", "다른 사람"]}, 409),
            ({"candidate_sha256": "0" * 64}, 409),
            ({"source_sha256": "0" * 64}, 409),
            ({"reviewed_on": "9999-12-31"}, 422),
            ({"review_note": "123456789"}, 422),
        )
        with patch.dict(os.environ, {"G_CHECK_ENABLE_LOCAL_APPROVAL": "1"}), \
                patch.object(main, "_candidate_review", return_value=reviewed):
            for changes, status in cases:
                with self.subTest(changes=changes):
                    self.assertEqual(self.client.post(url, json={**body, **changes}).status_code, status)
            self.assertEqual(self.client.post(url, json=body).status_code, 200)
            self.assertEqual(self.client.post(url, json=body).status_code, 409)

    def test_h2_region_exception_requires_note_and_other_unknowns_block(self):
        from backend.app import main
        notice_id = "changwon-2026h2-environment"
        without_note = main._candidate_review(notice_id)
        self.assertTrue(any("changwon-region" in item for item in without_note["blockers"]))
        self.assertEqual(without_note["warnings"], [])
        with_note = main._candidate_review(notice_id, main.REGION_REVIEW_ACK)
        self.assertEqual(with_note["blockers"], [])
        self.assertTrue(any("changwon-region" in item for item in with_note["warnings"]))
        self.assertFalse(main._region_warning_acknowledged(notice_id, {
            "rule_id": "changwon-operating-period", "kind": "manual_review", "document_type": None,
            "unresolved_source": "다른 미확인 조건",
        }, main.REGION_REVIEW_ACK))
        self.assertFalse(main._region_warning_acknowledged(notice_id, {
            "rule_id": "changwon-region", "kind": "manual_review", "document_type": "other",
        }, main.REGION_REVIEW_ACK))
        candidate_path = main.PROJECT_ROOT / "data/public/changwon_2026h2_rule_candidate.json"
        altered = json.loads(candidate_path.read_text(encoding="utf-8"))
        next(rule for rule in altered["rules"]
             if rule["rule_id"] == "changwon-operating-period")["unresolved_source"] = "다른 조건의 근거 미확인"
        original_read_bytes = Path.read_bytes

        def read_with_other_unknown(path):
            if path == candidate_path:
                return json.dumps(altered, ensure_ascii=False).encode("utf-8")
            return original_read_bytes(path)

        with patch.object(Path, "read_bytes", read_with_other_unknown):
            other_unknown = main._candidate_review(notice_id, main.REGION_REVIEW_ACK)
        self.assertTrue(any("changwon-operating-period" in item for item in other_unknown["blockers"]))

    def test_synthetic_approval_preserves_review_warning_and_blocks_others(self):
        from backend.app import main
        notice_id, reviewed, body = self._synthetic_approval_fixture()
        url = f"/api/admin/notices/{notice_id}/approve"
        warning = "changwon-region: 공고에 직접 지역 요건 없음"
        other = "other-rule: 근거 미확인"

        def review(_notice_id, note=None):
            if main.REGION_REVIEW_ACK not in (note or ""):
                return {**reviewed, "blockers": [warning], "warnings": []}
            if "다른 조건 확인 완료" not in note:
                return {**reviewed, "blockers": [other], "warnings": [warning]}
            return {**reviewed, "blockers": [], "warnings": [warning]}

        with patch.dict(os.environ, {"G_CHECK_ENABLE_LOCAL_APPROVAL": "1"}), \
                patch.object(main, "_candidate_review", side_effect=review):
            self.assertEqual(self.client.post(url, json=body).status_code, 409)
            acknowledged = {**body, "review_note": main.REGION_REVIEW_ACK}
            self.assertEqual(self.client.post(url, json=acknowledged).status_code, 409)
            acknowledged["review_note"] += ". 다른 조건 확인 완료"
            approved = self.client.post(url, json=acknowledged)
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["review_warnings"], [warning])
        with main._db() as connection:
            stored = main._get_record(connection, "rule_sets", notice_id)
        self.assertEqual(stored["review_warnings"], [warning])
        profile = self.client.post("/api/profiles", json={
            "applicant_type": "business", "region": {"province": "경상남도", "city": "창원시"},
            "business": {"name": "가상상점"}, "confirmed": True,
        }).json()
        application = self.client.post("/api/applications", json={
            "profile_id": profile["profile_id"], "notice_id": notice_id,
        }).json()
        with patch.object(main, "_candidate_review", side_effect=review):
            check = self.client.post(f"/api/applications/{application['application_id']}/checks")
        self.assertEqual(check.status_code, 201)


if __name__ == "__main__":
    unittest.main()
