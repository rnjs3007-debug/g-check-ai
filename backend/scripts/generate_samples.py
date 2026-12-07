"""Rebuild fictional upload files for frontend integration. No real personal data."""

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[2]
SAMPLES = {
    "personal_exam_good": ("exam_proof", ["성명: 가상신청자", "시험명: 합성시험", "응시일: 2026-01-01"]),
    "personal_exam_bad": ("exam_proof", ["성명: 다른이름", "시험명: 합성시험", "응시일: 2025-12-31"]),
    "personal_exam_ambiguous": ("exam_proof", ["성명: 가상신청자", "응시일: 2026년 1월"]),
    "personal_exam_prose": ("exam_proof", ["성명은 가상신청자입니다.", "가상신청자는 합성시험에 2026년 1월 1일 응시했습니다."]),
    "residence_good": ("residence_record", ["발급일: 2026-09-01"]),
    "residence_previous_month": ("residence_record", ["발급일: 2026-08-31"]),
    "receipt": ("exam_receipt", ["성명: 가상신청자", "시험과목: 합성시험", "결제금액: 25,000원"]),
    "business_good": ("business_registration", ["상호: 가상상점", "사업자등록번호: 123-45-67890", "개업일: 2024-03-01", "주소: 경상남도 창원시 가상로 1"]),
    "business_mismatch": ("business_registration", ["상호: 가상상점", "사업자등록번호: 999-88-77777", "개업일: 2024-03-01"]),
    "business_certificate": ("business_certificate", ["상호: 가상상점", "사업자등록번호: 123-45-67890", "발급일: 2026-09-01"]),
}
NOTICE_SAMPLES = {
    "personal": [
        "합성 시연 공고: 개인은 응시확인서를 제출한다.",
        "응시일은 2026-01-01 이후여야 한다.",
        "응시확인서 성명은 신청자 성명과 일치해야 한다.",
        "주민등록초본 발급일은 신청월이어야 한다.",
    ],
    "business": [
        "합성 시연 공고: 사업자등록증을 제출한다.",
        "사업자등록번호는 신청 정보와 일치해야 한다.",
        "개업일은 2024-01-01 이후여야 한다.",
    ],
}


def run():
    target = ROOT / "data/synthetic/uploads"
    target.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(TTFont("SyntheticKorean", "C:/Windows/Fonts/malgun.ttf"))
    manifest = []
    for name, (document_type, lines) in SAMPLES.items():
        filename = name + ".pdf"
        document = canvas.Canvas(str(target / filename))
        document.setFont("SyntheticKorean", 13)
        for index, line in enumerate(["G-Check 합성 시험 자료 — 실제 증빙이 아닙니다.", *lines]):
            document.drawString(40, 760 - index * 28, line)
        document.save()
        manifest.append({"file_name": filename, "purpose": "application", "document_type": document_type, "synthetic": True})
    image = Image.new("RGB", (1400, 420), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 52)
    draw.text((40, 25), "상호: 가상상점", font=font, fill="black")
    draw.text((40, 135), "사업자등록번호: 123-45-67890", font=font, fill="black")
    scanned = canvas.Canvas(str(target / "business_scanned.pdf"))
    scanned.drawImage(ImageReader(image), 30, 520, width=540, height=162)
    scanned.save()
    manifest.append({"file_name": "business_scanned.pdf", "purpose": "application",
                     "document_type": "business_registration", "synthetic": True})
    (target / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    notice_target = ROOT / "data/synthetic/notices"
    notice_target.mkdir(parents=True, exist_ok=True)
    for name, lines in NOTICE_SAMPLES.items():
        document = canvas.Canvas(str(notice_target / f"synthetic_{name}_notice.pdf"))
        document.setFont("SyntheticKorean", 13)
        for index, line in enumerate(["G-Check 합성 시연 공고 — 실제 지원사업이 아닙니다.", *lines]):
            document.drawString(40, 760 - index * 28, line)
        document.save()
    print(f"Generated {len(manifest)} fictional uploads and {len(NOTICE_SAMPLES)} fictional notices")


if __name__ == "__main__":
    run()
