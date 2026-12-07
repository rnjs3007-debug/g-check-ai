"""Deterministic checks against explicitly approved, source-backed rules."""

from __future__ import annotations

from datetime import date


class RuleSetNotReady(ValueError):
    pass


def _source(rule: dict) -> dict:
    evidence = rule.get("notice_evidence") or {}
    if not (evidence.get("file_name") and isinstance(evidence.get("page"), int)
            and evidence["page"] > 0 and evidence.get("quote")):
        raise RuleSetNotReady("승인 규칙에는 확인된 원문 파일·쪽·조건 문장이 필요합니다.")
    return evidence


def _document_evidence(document: dict | None, field: str | None = None) -> list[dict]:
    if document is None:
        return []
    if field is not None:
        evidence = (document.get("evidence") or {}).get(field)
        if evidence:
            return [evidence]
        if (document.get("field_sources") or {}).get(field) == "user_corrected":
            return [{"file_name": document.get("file_name"), "page": None, "quote": None,
                     "basis": "user_corrected", "field": field}]
        return []
    return [{"file_name": document["file_name"], "page": None, "quote": None,
             "basis": document.get("confirmation_source")}] if document.get("file_name") else []


def evaluate_rules(rule_set: dict, documents: dict[str, dict], expected_values: dict[str, str] | None = None) -> dict:
    """Evaluate a synthetic/approved rule set without inventing unknown facts."""
    if rule_set.get("approval_status") != "approved" or not rule_set.get("version"):
        raise RuleSetNotReady("승인되지 않은 공고 규칙은 검수할 수 없습니다.")
    rules = rule_set.get("rules") or []
    if not rules:
        raise RuleSetNotReady("승인 규칙이 비어 있습니다.")
    expected_values = expected_values or {}
    items = []
    for rule in rules:
        notice_evidence = _source(rule)
        document_type = rule.get("document_type")
        kind = rule.get("kind")
        field = rule.get("field")
        if not rule.get("rule_id") or kind not in {
            "required_document", "field_match", "date_on_or_after", "date_same_month", "manual_review",
        }:
            raise RuleSetNotReady("규칙 ID·문서 유형·검사 종류를 확인해야 합니다.")
        if kind != "manual_review" and not document_type:
            raise RuleSetNotReady("자동 검사에는 문서 유형이 필요합니다.")
        if kind == "manual_review" and (not rule.get("review_message") or not rule.get("next_action")):
            raise RuleSetNotReady("사람 확인 규칙에는 확인 내용과 다음 행동이 필요합니다.")
        if kind == "field_match" and (not field or not rule.get("expected_key")):
            raise RuleSetNotReady("필드 비교 규칙의 입력이 부족합니다.")
        if kind == "date_same_month" and (not field or not rule.get("expected_key")):
            raise RuleSetNotReady("발급월 비교 규칙의 입력이 부족합니다.")
        if kind == "date_on_or_after":
            try:
                date.fromisoformat(rule["cutoff"])
            except (KeyError, TypeError, ValueError) as exc:
                raise RuleSetNotReady("날짜 규칙의 기준일이 잘못됐습니다.") from exc
            if not field:
                raise RuleSetNotReady("날짜 규칙의 비교 필드가 없습니다.")
        document = documents.get(document_type)
        actual = (document.get("fields") or {}).get(field) if document and field else None
        compared_values: dict[str, str | None] = {}
        if kind == "manual_review" and document_type is None:
            status, message, action = "needs_review", rule["review_message"], rule["next_action"]
        elif document is None:
            status, message, action = "missing", "필수 자료가 없습니다.", "해당 자료를 올려주세요."
        elif kind == "manual_review":
            status, message, action = "needs_review", rule["review_message"], rule["next_action"]
        elif document.get("readable") is not True or document.get("requires_confirmation"):
            status, message, action = "needs_review", "자료를 확인해야 합니다.", "선명한 파일을 올리거나 추출값을 확인해주세요."
        elif kind == "required_document":
            status, message, action = "ok", "필수 자료가 있습니다.", "추가 조치가 없습니다."
        elif (document.get("fields_confirmed") is False
              or document.get("confirmation_source") == "user_document_type_review"):
            status, message, action = "needs_review", "문서의 비교값을 아직 확인하지 않았습니다.", "추출된 날짜·이름 등 내용을 확인해주세요."
        elif kind == "field_match":
            expected = expected_values.get(rule.get("expected_key"))
            compared_values = {"expected": expected, "actual": actual}
            if not expected or not actual:
                status, message, action = "needs_review", "비교할 값이 부족합니다.", "신청 정보와 문서의 해당 값을 확인해주세요."
            elif actual != expected:
                status, message, action = "mismatch", "신청 정보와 문서 값이 다릅니다.", "두 값을 대조하고 수정해주세요."
            else:
                status, message, action = "ok", "확인한 값이 일치합니다.", "추가 조치가 없습니다."
        elif kind == "date_on_or_after":
            cutoff = rule.get("cutoff")
            compared_values = {"cutoff": cutoff, "actual": actual}
            try:
                actual_date = date.fromisoformat(actual) if actual else None
                cutoff_date = date.fromisoformat(cutoff)
            except (TypeError, ValueError):
                actual_date = None
                cutoff_date = None
            if actual_date is None or cutoff_date is None:
                status, message, action = "needs_review", "날짜를 확인할 수 없습니다.", "기준일과 증빙 날짜를 확인해주세요."
            elif actual_date < cutoff_date:
                status, message, action = "mismatch", "문서 날짜가 공고 기준일보다 빠릅니다.", "공고 기준일과 증빙 날짜를 확인해주세요."
            else:
                status, message, action = "ok", "문서 날짜가 기준일 이후입니다.", "추가 조치가 없습니다."
        elif kind == "date_same_month":
            expected = expected_values.get(rule["expected_key"])
            compared_values = {"expected": expected, "actual": actual}
            try:
                actual_date = date.fromisoformat(actual)
                expected_date = date.fromisoformat(expected)
            except (TypeError, ValueError):
                status, message, action = "needs_review", "발급일 또는 신청일이 부족합니다.", "두 날짜를 확인해주세요."
            else:
                if (actual_date.year, actual_date.month) != (expected_date.year, expected_date.month):
                    status, message, action = "mismatch", "신청월에 발급된 서류가 아닙니다.", "신청월에 발급한 서류로 교체해주세요."
                elif actual_date > expected_date:
                    status, message, action = "mismatch", "발급일이 신청일보다 늦습니다.", "발급일과 신청일을 다시 확인해주세요."
                else:
                    status, message, action = "ok", "신청월에 발급된 서류입니다.", "추가 조치가 없습니다."
        items.append({
            "rule_id": rule["rule_id"],
            "status": status,
            "message": message,
            "next_action": action,
            "notice_evidence": notice_evidence,
            "document_evidence": _document_evidence(document, field),
            "compared_values": compared_values,
            "resolved": status == "ok",
        })
    statuses = {item["status"] for item in items}
    overall_status = next((status for status in ("missing", "mismatch", "needs_review") if status in statuses), "ok")
    return {
        "rule_version": rule_set["version"],
        "overall_status": overall_status,
        "items": items,
        "can_mark_ready": overall_status == "ok",
    }
