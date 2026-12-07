"""Isolated API scenarios using generated fictional documents and notices."""

import io
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from backend.app import main
from backend.app.extract import _extract_fields


def synthetic_pdf(*pages):
    pdfmetrics.registerFont(TTFont("MvpKorean", "C:/Windows/Fonts/malgun.ttf"))
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer)
    for lines in pages:
        document.setFont("MvpKorean", 12)
        for index, line in enumerate(["합성 시험 자료 — 실제 증빙 아님", *lines]):
            document.drawString(40, 760 - index * 24, line)
        document.showPage()
    document.save()
    return buffer.getvalue()


class MvpTest(unittest.TestCase):
    def setUp(self):
        ai_setting = patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "0"})
        ai_setting.start()
        self.addCleanup(ai_setting.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for name, value in (("DB_PATH", Path(self.temp.name) / "test.sqlite3"),
                            ("UPLOAD_DIR", Path(self.temp.name) / "uploads")):
            patcher = patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        clock = patch.object(main, "today_korea", return_value=date(2026, 9, 30))
        clock.start()
        self.addCleanup(clock.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def profile(self, **overrides):
        payload = {"applicant_type": "individual", "region": {"province": "경상남도", "city": "진주시"},
                   "interests": ["취업"], "confirmed": True, **overrides}
        response = self.client.post("/api/profiles", json=payload)
        self.assertEqual(response.status_code, 201)
        return response.json()

    def notice(self, notice_id, rules=None, **overrides):
        notice = {"notice_id": notice_id, "title": "합성 공고 " + notice_id,
                  "applicant_type": "individual", "region": {"province": "경상남도", "city": "진주시"},
                  "interests": ["취업"], "approval_status": "approved", "application_status": "open",
                  "opens_on": "2026-09-01", "closes_on": "2026-10-02", "demo_only": False,
                  "check_supported": bool(rules), "rules_version": "synthetic-v1", **overrides}
        with main._db() as connection:
            connection.execute("INSERT OR REPLACE INTO notices VALUES (?, ?, ?)",
                               (notice_id, json.dumps(notice, ensure_ascii=False), "test"))
            if rules:
                connection.execute("INSERT OR REPLACE INTO rule_sets VALUES (?, ?, ?)", (
                    notice_id, json.dumps({"approval_status": "approved", "version": "synthetic-v1", "rules": rules}, ensure_ascii=False), "test"))
        return notice

    def upload(self, document_type, *pages):
        response = self.client.post("/api/documents", data={"purpose": "application", "document_type": document_type},
                                    files={"file": ("합성_증빙.pdf", synthetic_pdf(*pages), "application/pdf")})
        self.assertEqual(response.status_code, 202)
        result = self.client.get(f"/api/jobs/{response.json()['job_id']}").json()
        self.assertEqual(result["state"], "succeeded")
        return result

    def test_extraction_keeps_only_explicit_unambiguous_values(self):
        job = self.upload("exam_proof", ["발급일: 2026-09-30", "성명: 가상신청자"],
                          ["시험일: 2026년 1월 1일", "시험명: 합성시험"])
        self.assertEqual(job["fields"]["exam_date"], "2026-01-01")
        self.assertEqual(job["evidence"]["exam_date"]["page"], 2)
        self.assertTrue(job["requires_confirmation"])
        for lines, reason in ((["응시일: 2026-02-30"], "invalid_format"),
                              (["응시일: 2026-01-01", "응시일: 2026-02-01"], "conflicting_values"),
                              (["시험일: 2026년 1월"], "invalid_format")):
            fields, evidence, issues = _extract_fields(["\n".join(lines)], "exam_proof", "합성.pdf")
            self.assertIsNone(fields["exam_date"])
            self.assertNotIn("exam_date", evidence)
            self.assertEqual(issues["exam_date"], reason)
        fields, _, _ = _extract_fields(["발급일: 2026-01-01\n생년월일: 2000-01-01"], "exam_proof", "합성.pdf")
        self.assertIsNone(fields["exam_date"])
        receipt = self.upload("exam_receipt", ["성명: 가상신청자", "시험과목: 합성시험", "결제금액: 25,000원"])
        self.assertEqual(receipt["fields"]["paid_amount"], "25000")

    def test_content_confirmation_preserves_correction_source_and_rejects_invalid_dates(self):
        job = self.upload("exam_proof", ["성명: 가상신청자", "응시일: 2026-01-01", "시험명: 합성시험"])
        url = f"/api/documents/{job['document_id']}/content"
        for fields in ({"exam_date": "2026-01-01"}, {**job["fields"], "exam_date": "2026-02-30"},
                       {**job["fields"], "exam_date": "2026년 1월 1일"}):
            self.assertEqual(self.client.patch(url, json={"fields": fields, "confirmed": True}).status_code, 422)
        corrected = self.client.patch(url, json={"fields": {**job["fields"], "exam_date": "2026-01-02"}, "confirmed": True})
        self.assertEqual(corrected.status_code, 200)
        self.assertTrue(corrected.json()["fields_confirmed"])
        self.assertNotIn("exam_date", corrected.json()["evidence"])
        self.assertEqual(corrected.json()["extracted_fields"]["exam_date"], "2026-01-01")
        self.assertEqual(corrected.json()["field_sources"]["exam_date"], "user_corrected")
        self.assertEqual(self.client.patch(url, json={"fields": job["fields"], "confirmed": True}).status_code, 409)

    def test_personal_real_file_dates_name_missing_and_recheck(self):
        source = {"file_name": "합성_공고.pdf", "page": 1, "quote": "합성 조건: 2026년 응시, 신청월 발급, 신청자 성명 일치"}
        rules = [
            {"rule_id": "exam-date", "kind": "date_on_or_after", "document_type": "exam_proof", "field": "exam_date", "cutoff": "2026-01-01", "notice_evidence": source},
            {"rule_id": "name", "kind": "field_match", "document_type": "exam_proof", "field": "applicant_name", "expected_key": "applicant_name", "notice_evidence": source},
            {"rule_id": "issued-month", "kind": "date_same_month", "document_type": "residence_record", "field": "issued_on", "expected_key": "application_date", "notice_evidence": source},
        ]
        self.notice("synthetic-personal", rules, application_status="closed", demo_only=True)
        profile = self.profile()
        app = self.client.post("/api/applications", json={"profile_id": profile["profile_id"], "notice_id": "synthetic-personal"}).json()
        base = f"/api/applications/{app['application_id']}"
        self.assertEqual(self.client.post(base + "/checks").json()["overall_status"], "missing")
        self.assertEqual(self.client.patch(base + "/facts", json={"applicant_name": "가상신청자", "application_date": "2026-09-30", "confirmed": True}).status_code, 200)
        for bad in (True, False):
            proof = self.upload("exam_proof", [f"성명: {'다른이름' if bad else '가상신청자'}", f"응시일: {'2025-12-31' if bad else '2026-01-01'}", "시험명: 합성시험"])
            record = self.upload("residence_record", [f"발급일: {'2026-08-31' if bad else '2026-09-01'}"])
            for job in (proof, record):
                doc = f"/api/documents/{job['document_id']}"
                self.assertEqual(self.client.patch(base + "/documents", json={"document_id": job["document_id"]}).status_code, 200)
                self.assertEqual(self.client.patch(doc + "/review", json={"document_type": job["document_type"], "confirmed": True}).status_code, 200)
                unconfirmed = self.client.post(base + "/checks").json()
                self.assertFalse(unconfirmed["can_mark_ready"])
                self.assertEqual(self.client.patch(doc + "/content", json={"fields": job["fields"], "confirmed": True}).status_code, 200)
            check = self.client.post(base + "/checks").json()
            self.assertEqual(check["overall_status"], "mismatch" if bad else "ok")
            self.assertEqual(len(check["items"]), 3)
            self.assertTrue(all(item["document_evidence"] for item in check["items"]))
        self.assertTrue(check["can_mark_ready"])
        self.assertIsNotNone(check["previous_check_id"])
        self.assertEqual(self.client.get(f"/api/notifications?profile_id={profile['profile_id']}").json(), {"items": []})

    def test_business_certificate_is_a_separate_type_with_issued_date(self):
        doc = self.upload("business_certificate", ["상호: 가상상점", "사업자등록번호: 123-45-67890", "발급일: 2026. 9. 30."])
        self.assertEqual(doc["document_type"], "business_certificate")
        self.assertEqual(doc["fields"]["issued_on"], "2026-09-30")
        self.assertEqual(self.client.patch(f"/api/documents/{doc['document_id']}/fields", json={"fields": {key: None for key in main.DOCUMENT_PATTERNS['business_registration']}, "confirmed": True}).status_code, 409)
        self.assertEqual(self.client.patch(f"/api/documents/{doc['document_id']}/content", json={"fields": doc["fields"], "confirmed": True}).status_code, 200)

    def test_unconfirmed_profile_cannot_run_application_check(self):
        source = {"file_name": "synthetic-notice.pdf", "page": 1, "quote": "합성 필수 응시확인서"}
        self.notice("synthetic-confirmation-gate", [{"rule_id": "exam-proof", "kind": "required_document",
                                                   "document_type": "exam_proof", "notice_evidence": source}])
        pending = self.profile(confirmed=False)
        application = self.client.post("/api/applications", json={
            "profile_id": pending["profile_id"], "notice_id": "synthetic-confirmation-gate",
        })
        self.assertEqual(application.status_code, 201)
        check_url = f"/api/applications/{application.json()['application_id']}/checks"
        blocked = self.client.post(check_url)
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("프로필", blocked.json()["detail"])
        self.assertIsNone(self.client.get(f"/api/applications/{application.json()['application_id']}").json()["latest_check_id"])
        self.assertEqual(self.client.get(f"/api/notifications?profile_id={pending['profile_id']}").json(), {"items": []})
        confirmed = self.client.patch(f"/api/profiles/{pending['profile_id']}", json={
            **{key: pending[key] for key in ("applicant_type", "region", "current_status", "interests", "business")},
            "confirmed": True,
        })
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(self.client.post(check_url).json()["overall_status"], "missing")

    def test_recommendations_filter_dates_regions_types_and_keep_demo_separate(self):
        for notice_id, overrides in {
            "open": {}, "expired": {"closes_on": "2026-09-29"}, "early-closed": {"application_status": "closed"},
            "future": {"opens_on": "2026-10-01"}, "invalid": {"closes_on": "bad-date"},
            "wrong-city": {"region": {"province": "경상남도", "city": "창원시"}},
            "business": {"applicant_type": "business"}, "draft": {"approval_status": "draft"},
            "demo": {"demo_only": True, "application_status": "closed"},
        }.items():
            self.notice("synthetic-" + notice_id, **overrides)
        profile = self.profile()
        request = {"profile_id": profile["profile_id"]}
        response = self.client.post("/api/recommendations", json=request).json()
        self.assertEqual([item["notice_id"] for item in response["items"]], ["synthetic-open"])
        self.assertFalse(response["items"][0]["eligibility_confirmed"])
        self.assertTrue(response["items"][0]["unconfirmed_conditions"])
        self.assertEqual({item["notice_id"] for item in self.client.get("/api/notices").json()["items"]},
                         {"synthetic-open", "synthetic-wrong-city", "synthetic-business"})
        demos = self.client.post("/api/recommendations", json={**request, "mode": "demo"}).json()["items"]
        self.assertEqual([item["notice_id"] for item in demos], ["synthetic-demo"])
        pending = self.profile(confirmed=False)
        result = self.client.post("/api/recommendations", json={"profile_id": pending["profile_id"]}).json()
        self.assertEqual(result["items"], [])
        self.assertTrue(result["requires_profile_confirmation"])
        self.assertEqual(self.client.post("/api/recommendations", json={"profile_id": "missing"}).status_code, 404)

    def test_recommendation_exposes_approved_rule_document_types_and_existing_notice_fields(self):
        self.notice("synthetic-doc-types", rules=[
            {"document_type": "residence_record"},
            {"document_type": "exam_proof"},
            {"document_type": "residence_record"},
            {"document_type": None},
        ])
        self.notice("synthetic-no-rules")
        profile = self.profile()
        items = self.client.post("/api/recommendations", json={
            "profile_id": profile["profile_id"]}).json()["items"]
        by_id = {item["notice_id"]: item for item in items}
        candidate = by_id["synthetic-doc-types"]
        self.assertEqual(candidate["rule_document_types"], ["exam_proof", "residence_record"])
        self.assertEqual(candidate["applicant_type"], "individual")
        self.assertEqual(candidate["region"], {"province": "경상남도", "city": "진주시"})
        self.assertEqual((candidate["opens_on"], candidate["closes_on"]),
                         ("2026-09-01", "2026-10-02"))
        self.assertEqual(by_id["synthetic-no-rules"]["rule_document_types"], [])
        with main._db() as connection:
            connection.execute("UPDATE rule_sets SET payload = ? WHERE notice_id = ?", (
                json.dumps({"approval_status": "draft", "rules": [{"document_type": "exam_receipt"}]}),
                "synthetic-doc-types"))
        hidden = self.client.post("/api/recommendations", json={
            "profile_id": profile["profile_id"]}).json()["items"]
        self.assertEqual(next(item for item in hidden if item["notice_id"] == "synthetic-doc-types")
                         ["rule_document_types"], [])
        with main._db() as connection:
            connection.execute("UPDATE rule_sets SET payload = ? WHERE notice_id = ?", (
                json.dumps({"approval_status": "approved", "version": "stale-v1",
                            "rules": [{"document_type": "exam_receipt"}]}),
                "synthetic-doc-types"))
        stale = self.client.post("/api/recommendations", json={
            "profile_id": profile["profile_id"]}).json()["items"]
        self.assertEqual(next(item for item in stale if item["notice_id"] == "synthetic-doc-types")
                         ["rule_document_types"], [])

    def test_saved_deadline_new_candidate_deduplication_and_resolution(self):
        self.notice("synthetic-open")
        profile = self.profile()
        profile_id = profile["profile_id"]
        refresh = lambda: self.client.post("/api/notifications/refresh", json={"profile_id": profile_id}).json()["items"]
        self.assertEqual({item["kind"] for item in refresh()}, {"new_candidate"})
        save = f"/api/profiles/{profile_id}/saved-notices/synthetic-open"
        self.assertEqual(self.client.patch(save, json={"saved": True}).status_code, 200)
        self.assertEqual(len(self.client.get(f"/api/profiles/{profile_id}/saved-notices").json()["items"]), 1)
        initial = refresh()
        self.assertEqual({item["kind"] for item in initial}, {"new_candidate", "deadline"})
        ids = {item["notification_id"] for item in initial}
        deadline = next(item for item in initial if item["kind"] == "deadline")
        self.client.patch(f"/api/notifications/{deadline['notification_id']}", json={"profile_id": profile_id, "read": True})
        self.assertEqual({item["notification_id"] for item in refresh()}, ids)
        self.assertIsNotNone(next(item for item in refresh() if item["kind"] == "deadline")["read_at"])
        self.client.patch(save, json={"saved": False})
        self.assertEqual({item["kind"] for item in refresh()}, {"new_candidate"})
        self.client.patch(save, json={"saved": True})
        self.assertIsNone(next(item for item in refresh() if item["kind"] == "deadline")["read_at"])
        self.notice("synthetic-open", application_status="closed")
        self.assertEqual(refresh(), [])
        self.assertEqual(len(self.client.get(f"/api/notifications?profile_id={profile_id}&include_resolved=true").json()["items"]), 2)
        self.assertEqual(self.client.patch(f"/api/profiles/{profile_id}/saved-notices/jinju-2026-youth-exam-fee", json={"saved": True}).status_code, 409)

    def test_deadline_notification_starts_on_d_minus_three_when_refreshed(self):
        self.notice("synthetic-deadline-boundary", closes_on="2026-10-04")
        profile_id = self.profile()["profile_id"]
        save = f"/api/profiles/{profile_id}/saved-notices/synthetic-deadline-boundary"
        self.assertEqual(self.client.patch(save, json={"saved": True}).status_code, 200)

        def deadlines_on(day):
            with patch.object(main, "today_korea", return_value=day):
                response = self.client.post("/api/notifications/refresh", json={"profile_id": profile_id})
            self.assertEqual(response.status_code, 200)
            return [item for item in response.json()["items"] if item["kind"] == "deadline"]

        self.assertEqual(deadlines_on(date(2026, 9, 30)), [])  # D-4
        first = deadlines_on(date(2026, 10, 1))  # D-3
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["deadline"], "2026-10-04")
        self.assertIn("3일 남았습니다", first[0]["message"])
        due = deadlines_on(date(2026, 10, 4))  # D-day
        self.assertEqual(due[0]["notification_id"], first[0]["notification_id"])
        self.assertIn("0일 남았습니다", due[0]["message"])
        self.assertEqual(deadlines_on(date(2026, 10, 5)), [])  # Expired
        history = self.client.get(f"/api/notifications?profile_id={profile_id}&include_resolved=true").json()["items"]
        deadline = next(item for item in history if item["kind"] == "deadline")
        self.assertIsNotNone(deadline["resolved_at"])

    def test_saved_deadline_retains_identity_across_change_and_reactivation(self):
        notice = self.notice("synthetic-deadline-policy", closes_on="2026-10-04")
        profile = self.profile()
        profile_id = profile["profile_id"]
        application = self.client.post("/api/applications", json={
            "profile_id": profile_id, "notice_id": notice["notice_id"],
        })
        self.assertEqual(application.status_code, 201)

        def refresh(day, timestamp):
            with patch.object(main, "today_korea", return_value=day), patch.object(main, "_now", return_value=timestamp):
                response = self.client.post("/api/notifications/refresh", json={"profile_id": profile_id})
            self.assertEqual(response.status_code, 200)
            return response.json()["items"]

        first_time = "2026-10-01T01:00:00+00:00"
        self.assertEqual({item["kind"] for item in refresh(date(2026, 10, 1), first_time)}, {"new_candidate"})
        save = f"/api/profiles/{profile_id}/saved-notices/{notice['notice_id']}"
        self.assertEqual(self.client.patch(save, json={"saved": True}).status_code, 200)
        first = next(item for item in refresh(date(2026, 10, 1), first_time) if item["kind"] == "deadline")
        self.assertIsNone(first["application_id"])
        self.assertIsNone(first["check_id"])
        self.assertEqual(first["created_at"], first_time)

        def mark_read(notification):
            response = self.client.patch(f"/api/notifications/{notification['notification_id']}", json={
                "profile_id": profile_id, "read": True,
            })
            self.assertEqual(response.status_code, 200)
            self.assertIsNotNone(response.json()["read_at"])

        mark_read(first)
        unchanged = next(item for item in refresh(date(2026, 10, 2), "2026-10-02T01:00:00+00:00")
                         if item["kind"] == "deadline")
        self.assertEqual(unchanged["notification_id"], first["notification_id"])
        self.assertEqual(unchanged["created_at"], first_time)
        self.assertIsNotNone(unchanged["read_at"])
        self.notice(notice["notice_id"], closes_on="2026-10-05")
        changed = next(item for item in refresh(date(2026, 10, 2), "2026-10-02T02:00:00+00:00")
                       if item["kind"] == "deadline")
        self.assertEqual(changed["notification_id"], first["notification_id"])
        self.assertEqual(changed["created_at"], first_time)
        self.assertEqual(changed["deadline"], "2026-10-05")
        self.assertIsNone(changed["read_at"])
        mark_read(changed)
        self.assertFalse(any(item["kind"] == "deadline" for item in
                             refresh(date(2026, 10, 6), "2026-10-06T01:00:00+00:00")))
        history = self.client.get(f"/api/notifications?profile_id={profile_id}&include_resolved=true").json()["items"]
        self.assertIsNotNone(next(item for item in history if item["kind"] == "deadline")["resolved_at"])
        self.notice(notice["notice_id"], closes_on="2026-10-07")
        revived = next(item for item in refresh(date(2026, 10, 6), "2026-10-06T02:00:00+00:00")
                       if item["kind"] == "deadline")
        self.assertEqual(revived["notification_id"], first["notification_id"])
        self.assertEqual(revived["created_at"], first_time)
        self.assertEqual(revived["deadline"], "2026-10-07")
        self.assertIsNone(revived["read_at"])
        self.assertIsNone(revived["resolved_at"])

    def test_unconfirmed_saved_notice_has_no_deadline_or_new_candidate(self):
        notice = self.notice("synthetic-unconfirmed-deadline", closes_on="2026-10-04")
        profile_id = self.profile(confirmed=False)["profile_id"]
        saved = self.client.patch(f"/api/profiles/{profile_id}/saved-notices/{notice['notice_id']}",
                                  json={"saved": True})
        self.assertEqual(saved.status_code, 200)
        with patch.object(main, "today_korea", return_value=date(2026, 10, 1)):
            refreshed = self.client.post("/api/notifications/refresh", json={"profile_id": profile_id})
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(refreshed.json(), {"items": []})

    def test_opt_in_fictional_notices_enable_both_demo_paths_without_current_recommendation(self):
        from backend.scripts.seed_demo import run as seed_demo
        with patch.dict(os.environ, {"G_CHECK_DATABASE_PATH": ""}):
            with self.assertRaises(RuntimeError):
                seed_demo()
        with patch.dict(os.environ, {"G_CHECK_DATABASE_PATH": str(main.DB_PATH)}):
            seed_demo()
            seed_demo()
        self.assertEqual(self.client.get("/api/notices").json()["items"], [])
        personal = self.profile()
        personal_candidates = self.client.post("/api/recommendations", json={
            "profile_id": personal["profile_id"], "mode": "demo",
        }).json()["items"]
        self.assertEqual([item["notice_id"] for item in personal_candidates], ["synthetic-demo-personal"])
        self.assertTrue(personal_candidates[0]["demo_only"])
        application = self.client.post("/api/applications", json={
            "profile_id": personal["profile_id"], "notice_id": "synthetic-demo-personal",
        }).json()
        missing = self.client.post(f"/api/applications/{application['application_id']}/checks").json()
        self.assertEqual(missing["overall_status"], "missing")
        self.assertEqual(missing["items"][0]["notice_evidence"]["file_name"], "synthetic_personal_notice.pdf")

        business = self.client.post("/api/profiles", json={
            "applicant_type": "business", "region": {"province": "경상남도", "city": "창원시"},
            "interests": ["시설개선"], "confirmed": True,
            "business": {"name": "가상상점", "registration_number": "123-45-67890"},
        }).json()
        business_candidates = self.client.post("/api/recommendations", json={
            "profile_id": business["profile_id"], "mode": "demo",
        }).json()["items"]
        self.assertEqual([item["notice_id"] for item in business_candidates], ["synthetic-demo-business"])
        business_application = self.client.post("/api/applications", json={
            "profile_id": business["profile_id"], "notice_id": "synthetic-demo-business",
        }).json()
        document = self.upload("business_registration", ["상호: 가상상점", "사업자등록번호: 999-88-77777", "개업일: 2024-03-01"])
        self.assertEqual(self.client.patch(f"/api/documents/{document['document_id']}/fields", json={
            "fields": document["fields"], "confirmed": True,
        }).status_code, 200)
        self.assertEqual(self.client.patch(f"/api/applications/{business_application['application_id']}/documents", json={
            "document_id": document["document_id"],
        }).status_code, 200)
        checked = self.client.post(f"/api/applications/{business_application['application_id']}/checks").json()
        self.assertEqual(next(item for item in checked["items"] if item["rule_id"] == "registration-number")["status"], "mismatch")


if __name__ == "__main__":
    unittest.main()
