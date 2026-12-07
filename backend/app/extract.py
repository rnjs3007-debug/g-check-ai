"""Text extraction with traceable page evidence; no eligibility decisions here."""

from __future__ import annotations

import re
import os
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
from pypdf import PdfReader
from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
from .local_ai import extract_candidates


FIELD_PATTERNS = {
    "name": re.compile(r"^(?:상호|법인명|업체명)\s*[:：]\s*(.+)$"),
    "registration_number": re.compile(r"^(?:사업자등록번호|등록번호)\s*[:：]\s*([0-9\- ]{10,15})\s*$"),
    "address": re.compile(r"^(?:사업장(?: 소재지| 주소)?|주소|소재지)\s*[:：]\s*(.+)$"),
    "opened_on": re.compile(r"^(?:개업(?:연월일|일자|일)|개업 날짜)\s*[:：]\s*(.+)$"),
    "business_type": re.compile(r"^업태\s*[:：]\s*(.+)$"),
    "business_item": re.compile(r"^종목\s*[:：]\s*(.+)$"),
}

NAME_PATTERN = re.compile(r"^(?:성명|신청자명|응시자명)\s*[:：]\s*(.+)$")
ISSUED_PATTERN = re.compile(r"^(?:발급일|발급일자)\s*[:：]\s*(.+)$")
DOCUMENT_PATTERNS = {
    "business_registration": FIELD_PATTERNS,
    "business_certificate": {**FIELD_PATTERNS, "issued_on": ISSUED_PATTERN},
    "exam_proof": {
        "applicant_name": NAME_PATTERN,
        "exam_name": re.compile(r"^(?:시험명|시험과목|시험종목)\s*[:：]\s*(.+)$"),
        "exam_date": re.compile(r"^(?:응시일|응시일자|시험일|시험일자)\s*[:：]\s*(.+)$"),
    },
    "exam_receipt": {
        "applicant_name": NAME_PATTERN,
        "exam_name": re.compile(r"^(?:시험명|시험과목|시험종목)\s*[:：]\s*(.+)$"),
        "paid_amount": re.compile(r"^(?:결제금액|응시료)\s*[:：]\s*(.+)$"),
    },
    "residence_record": {"issued_on": ISSUED_PATTERN},
    "health_insurance_record": {"issued_on": ISSUED_PATTERN},
    "bank_account_copy": {"account_holder": re.compile(r"^(?:예금주|계좌명의)\s*[:：]\s*(.+)$")},
}
DATE_FIELDS = {"opened_on", "issued_on", "exam_date"}
MAX_SCANNED_PAGES = 10


def normalize_date(value: str) -> str | None:
    """Accept only complete calendar dates; never fill in a missing day."""
    match = re.fullmatch(r"(\d{4})([-./])\s*(\d{1,2})\2\s*(\d{1,2})\.?", value.strip())
    if match:
        parts = (match[1], match[3], match[4])
    else:
        match = re.fullmatch(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", value.strip())
        if not match:
            return None
        parts = match.groups()
    try:
        return date(*map(int, parts)).isoformat()
    except ValueError:
        return None


def _extract_fields(pages: list[str], document_type: str, original_name: str) -> tuple[dict, dict, dict]:
    patterns = DOCUMENT_PATTERNS.get(document_type, {})
    fields = {key: None for key in patterns}
    evidence = {}
    issues = {}
    candidates = {key: [] for key in patterns}
    for page_number, page_text in enumerate(pages, start=1):
        for raw_line in page_text.splitlines():
            line = raw_line.strip()
            for field, pattern in patterns.items():
                match = pattern.fullmatch(line)
                if match:
                    value = match[1].strip()
                    if field in DATE_FIELDS:
                        value = normalize_date(value)
                    elif field == "paid_amount":
                        amount = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)(?:\s*원)?", value)
                        value = amount[1].replace(",", "") if amount else None
                    candidates[field].append((value, {
                        "file_name": original_name, "page": page_number, "quote": line,
                    }))
    for field, matches in candidates.items():
        values = {value for value, _ in matches}
        if len(values) == 1 and None not in values:
            fields[field], evidence[field] = matches[0]
        elif matches:
            issues[field] = "invalid_format" if values == {None} else "conflicting_values"
    return fields, evidence, issues


class ExtractionError(Exception):
    def __init__(self, code: str, message: str, next_action: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next_action = next_action


def _pdf_pages(data: bytes) -> list[str]:
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise ExtractionError(
                "ENCRYPTED_PDF", "암호화된 PDF는 읽을 수 없습니다.", "암호를 해제한 PDF를 다시 올려주세요."
            )
        return [page.extract_text() or "" for page in reader.pages]
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(
            "UNREADABLE_PDF", "PDF의 내용을 읽지 못했습니다.", "열리는 PDF인지 확인한 뒤 다시 올려주세요."
        ) from exc


@lru_cache(maxsize=1)
def _ocr_engine(model_dir: str) -> RapidOCR:
    return RapidOCR(params={
        "Global.model_root_dir": model_dir,
        "Rec.lang_type": LangRec.KOREAN,
        "Rec.model_type": ModelType.MOBILE,
        "Rec.ocr_version": OCRVersion.PPOCRV4,
    })


def _ready_ocr_engine() -> RapidOCR:
    default_dir = Path(__file__).resolve().parents[2] / "models" / "rapidocr"
    model_dir = Path(os.getenv("G_CHECK_OCR_MODEL_DIR", str(default_dir)))
    required = (
        "PP-OCRv6_det_small.onnx",
        "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
        "korean_PP-OCRv4_rec_mobile.onnx",
    )
    if not all((model_dir / name).is_file() for name in required):
        raise ExtractionError(
            "OCR_UNAVAILABLE", "이 PC에 한국어 OCR 모델이 준비되지 않았습니다.",
            "README의 OCR 모델 준비 명령을 실행하거나 텍스트 PDF를 올려주세요.",
        )
    return _ocr_engine(str(model_dir))


def _image_pages(path: Path) -> list[str]:
    engine = _ready_ocr_engine()
    try:
        result = engine(path)
    except Exception as exc:
        raise ExtractionError(
            "OCR_FAILED", "사진 OCR 실행에 실패했습니다.", "선명한 사진으로 다시 올려주세요."
        ) from exc
    return ["\n".join(result.txts or [])]


def _scanned_pdf_pages(data: bytes, page_count: int) -> list[str]:
    if page_count > MAX_SCANNED_PAGES:
        raise ExtractionError(
            "SCAN_PDF_TOO_LONG", "스캔 PDF는 10쪽까지만 처리할 수 있습니다.",
            "필요한 쪽만 10쪽 이하로 나눠 올려주세요.",
        )
    engine = _ready_ocr_engine()
    pdf = None
    try:
        pdf = pdfium.PdfDocument(data)
        if len(pdf) != page_count:
            raise ValueError("Page count changed during rendering")
        pages = []
        for number in range(page_count):
            page = pdf[number]
            try:
                if page.get_width() * 2 > 5000 or page.get_height() * 2 > 5000:
                    raise ExtractionError(
                        "SCAN_PDF_TOO_LARGE", "스캔 PDF의 페이지 크기가 너무 큽니다.",
                        "페이지 크기를 줄이거나 사진으로 다시 올려주세요.",
                    )
                bitmap = page.render(scale=2)
                try:
                    result = engine(bitmap.to_pil())
                    pages.append("\n".join(result.txts or []))
                finally:
                    bitmap.close()
            finally:
                page.close()
        return pages
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(
            "SCAN_PDF_OCR_FAILED", "스캔 PDF의 문자 인식에 실패했습니다.",
            "선명한 사진이나 텍스트 PDF로 다시 올려주세요.",
        ) from exc
    finally:
        if pdf is not None:
            pdf.close()


def extract_document(data: bytes, path: Path, file_kind: str, document_type: str, original_name: str) -> dict:
    pages = _pdf_pages(data) if file_kind == "pdf" else _image_pages(path)
    method = "pdf_text" if file_kind == "pdf" else "rapidocr_korean_local"
    if file_kind == "pdf" and pages and not any(page.strip() for page in pages):
        pages = _scanned_pdf_pages(data, len(pages))
        method = "scanned_pdf_rapidocr_korean_local"
    if not any(page.strip() for page in pages):
        raise ExtractionError(
            "NO_READABLE_TEXT", "읽을 수 있는 문자가 없습니다.",
            "선명한 사진이나 텍스트 PDF로 다시 올려주세요.",
        )

    fields, evidence, issues = _extract_fields(pages, document_type, original_name)
    extraction_sources = {key: "label_parser" for key, value in fields.items() if value is not None}
    ai = extract_candidates(pages, [key for key, value in fields.items() if value is None and key not in issues], original_name)
    for field, value in ai["fields"].items():
        if field in DATE_FIELDS:
            value = normalize_date(value)
        elif field == "paid_amount":
            amount = re.fullmatch(r"(\d+|\d{1,3}(?:,\d{3})+)(?:\s*원)?", value)
            value = amount[1].replace(",", "") if amount else None
        if value is None:
            issues[field] = "invalid_format"
            continue
        fields[field] = value
        evidence[field] = ai["evidence"][field]
        extraction_sources[field] = "local_llm"
    issues.update(ai["issues"])

    return {
        "document_type": document_type,
        "file_name": original_name,
        "fields": fields,
        "evidence": evidence,
        "field_issues": issues,
        "extraction_sources": extraction_sources,
        "ai": {key: value for key, value in ai.items() if key not in {"fields", "evidence", "issues"}},
        "pages_read": len(pages),
        "requires_confirmation": True,
        "extraction_method": method,
    }
