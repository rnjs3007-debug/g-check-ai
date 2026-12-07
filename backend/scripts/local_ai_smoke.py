"""Run one actual loopback model inference against a fictional PDF, in a temp DB."""

import io
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from backend.app import main


def run():
    pdfmetrics.registerFont(TTFont("SmokeKorean", "C:/Windows/Fonts/malgun.ttf"))
    buffer = io.BytesIO()
    document = canvas.Canvas(buffer)
    document.setFont("SmokeKorean", 12)
    for index, line in enumerate(["합성 자료 — 실제 응시확인서가 아닙니다.", "성명은 가상신청자입니다.",
                                  "가상신청자는 합성시험에 2026년 1월 1일 응시했습니다."]):
        document.drawString(50, 750 - index * 25, line)
    document.save()
    with tempfile.TemporaryDirectory() as folder, patch.object(main, "DB_PATH", Path(folder) / "smoke.sqlite3"), \
            patch.object(main, "UPLOAD_DIR", Path(folder) / "uploads"), patch.dict(os.environ, {"G_CHECK_LOCAL_AI": "1"}), TestClient(main.app) as client:
        uploaded = client.post("/api/documents", data={"purpose": "application", "document_type": "exam_proof"},
                               files={"file": ("합성_문장형_응시확인서.pdf", buffer.getvalue(), "application/pdf")})
        uploaded.raise_for_status()
        result = client.get(f"/api/jobs/{uploaded.json()['job_id']}").json()
        expected = {"applicant_name": "가상신청자", "exam_name": "합성시험", "exam_date": "2026-01-01"}
        fields = result.get("fields") or {}
        accepted = {key: fields.get(key) == value for key, value in expected.items()}
        passed = (result.get("state") == "succeeded" and result.get("requires_confirmation") is True
                  and accepted["applicant_name"] and accepted["exam_date"]
                  and (fields.get("exam_name") in {None, expected["exam_name"]}))
        report = {"passed": passed, "source": "actual_local_model_inference", "expected": expected,
                  "field_matches": accepted, "matched_fields": sum(accepted.values()), "total_fields": len(expected),
                  "result": result}
        output = main.PROJECT_ROOT / "runtime/local_ai_smoke.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"passed": passed, "matched_fields": sum(accepted.values()), "total_fields": len(expected),
                          "ai": result.get("ai"), "fields": result.get("fields"), "report": str(output)}, ensure_ascii=False))
        if not passed:
            raise SystemExit(1)


if __name__ == "__main__":
    run()
