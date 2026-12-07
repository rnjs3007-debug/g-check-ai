"""Optional, read-only repair advice based on a completed approved-rule check."""

from __future__ import annotations

import http.client
import json
import logging
import os
import re
from datetime import date

from . import ai_runtime, local_ai, retrieval
from .explanation import _available_model, _guidance_has_conclusion, _timeout_seconds


NEXT_STEP = "서류를 교체한 뒤 [재검수 실행]을 눌러 다시 점검하세요."
DOCUMENT_NAMES = {
    "business_registration": "사업자등록증",
    "business_certificate": "사업자등록증명",
    "exam_proof": "응시확인서",
    "exam_receipt": "응시료 영수증",
    "residence_record": "주민등록초본",
    "health_insurance_record": "건강보험 확인서",
    "bank_account_copy": "통장사본",
}
FIELD_NAMES = {
    "registration_number": "사업자등록번호", "opened_on": "개업일",
    "applicant_name": "성명", "exam_date": "응시일", "issued_on": "발급일",
}
RANK = {"missing": 0, "mismatch": 1, "date": 2, "manual_review": 3}
_NUMBER = re.compile(r"(?<!\d)\d[\d,]*(?:[-./]\d[\d,]*)*(?:%|원|개월|일|년)?")
_CITATION_TEXT = re.compile(r"[「」]|\d+\s*쪽")
_EXTRA_FORBIDDEN = ("탈락", "승인", "자격", "불합격", "지원 가능", "신청 가능")
_COMPLETION_WORDS = ("수행", "대행", "대신", "완료")
_COMPLETION_PAST = re.compile(r"했|하였|하셨|됐|되었|마쳤|끝냈|받았")
_LIST_MARKER = re.compile(r"(?:^|\s)(?:[-*•]|\d+[.)])\s")
SENSITIVE_FIELDS = frozenset({
    "registration_number", "account_number", "bank_account_number", "account_no",
    "phone", "phone_number", "mobile", "mobile_number", "telephone",
    "resident_registration_number", "resident_number", "rrn",
})
_SENSITIVE_NUMBER = re.compile(
    r"(?<!\d)(?:\d{3}-?\d{2}-?\d{5}|\d{6}-?\d{7}|\d{10,16}|"
    r"\d{2,6}(?:-\d{2,6}){2,4})(?!\d)"
)
_DATE = re.compile(r"(\d{4})-(\d{2})(?:-(\d{2}))?\Z")


def _particle(word: str, kind: str) -> str:
    """Choose a Korean particle; omit it for numbers/punctuation of unknown reading."""
    last = word[-1:]  # Empty and non-Hangul endings must never raise or guess.
    if not ("가" <= last <= "힣"):
        return ""
    final = (ord(last) - ord("가")) % 28
    if kind == "object":
        return "을" if final else "를"
    if kind == "topic":
        return "은" if final else "는"
    if kind == "subject":
        return "이" if final else "가"
    if kind == "and":
        return "과" if final else "와"
    if kind == "direction":
        return "으로" if final and final != 8 else "로"  # ㄹ 받침 예외
    raise ValueError("unknown particle kind")


def _display_date(value: object, *, month_only: bool = False) -> str:
    raw = str(value)
    matched = _DATE.fullmatch(raw)
    if not matched:
        return raw
    year, month, day = matched.groups()
    try:
        date(int(year), int(month), int(day or 1))
    except ValueError:
        return raw
    return f"{year}-{month}" + (f"-{day}" if day and not month_only else "")


def _sensitive_comparison(field: object, compared: dict) -> bool:
    if field in SENSITIVE_FIELDS:
        return True
    return any(_has_sensitive_number(str(value)) for value in compared.values()
               if value is not None)


def _has_sensitive_number(text: str) -> bool:
    return any(len(re.sub(r"\D", "", match.group())) >= 10
               for match in _SENSITIVE_NUMBER.finditer(text))


def _category(item: dict, rule: dict) -> str:
    if item["status"] == "missing":
        return "missing"
    if rule.get("kind") in {"date_on_or_after", "date_same_month"}:
        return "date"
    if item["status"] == "mismatch":
        return "mismatch"
    return "manual_review"


def _skeleton(item: dict, rule: dict) -> tuple[dict, tuple[str, ...]]:
    category = _category(item, rule)
    document = DOCUMENT_NAMES.get(rule.get("document_type"), "해당 서류")
    field = FIELD_NAMES.get(rule.get("field"), "해당")
    title = (f"{document} {field}" if rule.get("field") else
             document if rule.get("document_type") else "공고 조건")
    compared = item.get("compared_values") or {}
    protected = []
    if category == "missing":
        action = f"{document}{_particle(document, 'object')} 발급받아 업로드하세요."
        reason = "점검할 서류가 아직 연결되지 않았어요."
        protected.append(document)
    elif category == "mismatch":
        expected, actual = (str(compared.get(key)) if compared.get(key) is not None else ""
                            for key in ("expected", "actual"))
        if rule.get("field") == "applicant_name":
            action = ("신청 정보의 이름이 틀렸다면 새 신청으로 다시 시작하고, "
                      "서류가 틀렸다면 맞는 서류를 다시 올리세요.")
            protected.append(action)
        elif _sensitive_comparison(rule.get("field"), compared):
            action = (f"{document}의 {field} 값이 서로 다릅니다. "
                      "맞는 쪽을 확인하세요. 신청 정보가 틀렸다면 새 신청으로 다시 시작하세요. "
                      "서류가 틀렸다면 맞는 서류를 다시 업로드하세요.")
            protected.extend((document, field, "새 신청으로 다시 시작"))
        elif expected and actual:
            action = (f"{document}의 {field} 값이 다릅니다. "
                      f"신청 정보는 '{expected}', 서류는 '{actual}'입니다. "
                      "맞는 쪽을 확인하세요. 신청 정보가 틀렸다면 새 신청으로 다시 시작하세요. "
                      "서류가 틀렸다면 맞는 서류를 다시 업로드하세요.")
            protected.extend((document, expected, actual, "새 신청으로 다시 시작"))
        else:
            action = (f"{document}의 {field} 값이 서로 다릅니다. "
                      "맞는 쪽을 확인하세요. 신청 정보가 틀렸다면 새 신청으로 다시 시작하세요. "
                      "서류가 틀렸다면 맞는 서류를 다시 업로드하세요.")
            protected.extend((document, "새 신청으로 다시 시작"))
        reason = "신청 정보와 제출 서류의 값이 달라요."
    elif category == "date":
        reference = compared.get("cutoff") or compared.get("expected")
        reference = str(reference or (item.get("notice_evidence") or {}).get("quote") or "공고의 날짜 조건")
        reference = _display_date(reference, month_only=rule.get("kind") == "date_same_month")
        actual = _display_date(compared.get("actual")) if compared.get("actual") is not None else ""
        if actual and rule.get("kind") == "date_on_or_after":
            action = (f"서류의 {field}{_particle(field, 'topic')} {actual}이에요. "
                      f"공고 기준은 {reference} 이후예요. 기준에 맞는 새 "
                      f"{document}{_particle(document, 'direction')} 교체하세요.")
        elif actual:
            action = (f"서류의 {field}{_particle(field, 'topic')} {actual}이에요. "
                      f"공고 기준 월은 {reference}이에요. 기준에 맞는 새 "
                      f"{document}{_particle(document, 'direction')} 교체하세요.")
        else:
            action = (f"공고 기준은 {reference}예요. 기준에 맞는 새 "
                      f"{document}{_particle(document, 'direction')} 교체하세요.")
        reason = ("서류 날짜가 공고 기준에 맞지 않아요." if item["status"] == "mismatch"
                  else "서류 날짜를 자동으로 확인할 수 없어요.")
        protected.extend((reference, document, *((actual,) if actual else ())))
    else:
        action = f"{title}{_particle(title, 'object')} 직접 확인하세요."
        reason = "자동 확인이 어려워 직접 확인이 필요해요."
        protected.append(title)
    source = item.get("notice_evidence") or {}
    evidence = {"quote": source.get("quote") or "", "page": source.get("page") or 0}
    step = {"item_id": item["rule_id"], "category": category, "title": title,
            "reason": reason, "action": action, "evidence": evidence}
    # Field mismatch compares the application value with the named document,
    # rather than implying that two uploaded files were compared.
    if category == "mismatch" and rule.get("document_type") in DOCUMENT_NAMES:
        step["documents"] = ["신청 정보", document]
    return step, tuple(protected)


def _grounded_numbers(text: str, allowed_text: str) -> bool:
    return set(_NUMBER.findall(text)).issubset(set(_NUMBER.findall(allowed_text)))


def _valid_sentence(text: object) -> bool:
    return isinstance(text, str) and bool(text.strip()) and len(text) <= 500 and "\n" not in text


def _has_forbidden_conclusion(text: str) -> bool:
    return (_guidance_has_conclusion(text) or any(phrase in text for phrase in _EXTRA_FORBIDDEN)
            or _has_sensitive_number(text))


def _claims_completed_action(text: str) -> bool:
    return any(word in text for word in _COMPLETION_WORDS) or bool(_COMPLETION_PAST.search(text))


def _valid_summary(text: object) -> bool:
    return (_valid_sentence(text) and len(text) <= 80 and not _LIST_MARKER.search(text)
            and not any(marker in text for marker in (";", "；", "\u2022"))
            and len(re.findall(r"[.!?](?=\s|$)", text)) <= 1)


def _validation_result(proposal: object, skeleton: list[dict],
                       protected: dict[str, tuple[str, ...]]) -> tuple[bool, str | None, object]:
    def fail(reason: str, value: object) -> tuple[bool, str, object]:
        return False, reason, value

    if not isinstance(proposal, dict) or set(proposal) != {"summary", "steps"}:
        return fail("format", proposal)
    summary, steps = proposal["summary"], proposal["steps"]
    if not _valid_summary(summary) or not isinstance(steps, list) or len(steps) != len(skeleton):
        return fail("format", {"summary": summary, "steps": steps})
    if any(not isinstance(step, dict) or not isinstance(step.get("item_id"), str) for step in steps):
        return fail("item_id", steps)
    ids = [step["item_id"] for step in steps]
    expected = {step["item_id"] for step in skeleton}
    if len(ids) != len(steps) or len(set(ids)) != len(ids) or set(ids) != expected:
        return fail("item_id", {"received": ids, "expected": sorted(expected)})
    baseline = {step["item_id"]: step for step in skeleton}
    ranks = [RANK[baseline[item_id]["category"]] for item_id in ids]
    if ranks != sorted(ranks):
        return fail("order", ids)
    allowed_text = json.dumps(skeleton, ensure_ascii=False)
    for value in [summary, *(part.get(key) for part in steps for key in ("reason", "action"))]:
        if not _valid_sentence(value):
            return fail("format", value)
        if _has_forbidden_conclusion(value):
            return fail("forbidden", value)
        if _claims_completed_action(value):
            return fail("completed_action", value)
        if _CITATION_TEXT.search(value):
            return fail("citation", value)
        if not _grounded_numbers(value, allowed_text):
            return fail("number", {"value": value, "unmatched": sorted(
                set(_NUMBER.findall(value)) - set(_NUMBER.findall(allowed_text)))})
    if any(len(re.findall(r"[.!?](?=\s|$)", value)) > 1
           for value in [summary, *(step["reason"] for step in steps)]):
        return fail("format", "summary/reason has more than one sentence")
    for step in steps:
        if set(step) != {"item_id", "reason", "action"}:
            return fail("format", step)
        action, item_id = step["action"], step["item_id"]
        if any(term not in action for term in protected[item_id]):
            return fail("document_name", {"item_id": item_id, "action": action,
                                          "missing": [term for term in protected[item_id] if term not in action]})
        category = baseline[item_id]["category"]
        if category == "mismatch":
            # The fixed rule action offers both supported paths: start a new
            # application for wrong application data, or re-upload the document.
            if ("새 신청으로 다시 시작" not in action
                    or not any(term in action for term in ("다시 올리", "다시 업로드"))
                    or ("확인" in baseline[item_id]["action"] and "확인" not in action)):
                return fail("action", {"item_id": item_id, "action": action})
        else:
            required = {"missing": ("업로드",), "date": ("교체",),
                        "manual_review": ("확인",)}
            if any(term not in action for term in required[category]):
                return fail("action", {"item_id": item_id, "action": action})
    return True, None, None


def _validate(proposal: object, skeleton: list[dict], protected: dict[str, tuple[str, ...]]) -> bool:
    return _validation_result(proposal, skeleton, protected)[0]


def build_plan(check: dict, rule_set: dict) -> dict:
    """Return a verified AI proposal or the deterministic rule plan; never alter check."""
    rules = {rule["rule_id"]: rule for rule in rule_set["rules"]}
    ordered = []
    protected = {}
    for index, item in enumerate(check.get("items", [])):
        if item.get("status") == "ok":
            continue
        rule = rules.get(item.get("rule_id"))
        if rule is None:
            raise ValueError("검수 항목에 대응하는 승인 규칙이 없습니다.")
        step, terms = _skeleton(item, rule)
        ordered.append((RANK[step["category"]], index, step))
        protected[step["item_id"]] = terms
    ordered.sort(key=lambda part: (part[0], part[1]))
    skeleton = [step for _, _, step in ordered]
    counts = {category: sum(step["category"] == category for step in skeleton)
              for category in RANK}
    labels = {"missing": "누락", "mismatch": "값 불일치", "date": "날짜 조건",
              "manual_review": "직접 확인"}
    breakdown = " · ".join(f"{labels[category]} {counts[category]}" for category in RANK
                           if counts[category])
    summary = (f"보완·확인할 항목 {len(skeleton)}건이에요. ({breakdown})" if skeleton
               else "현재 보완할 항목이 없어요.")

    def finish(source: str, verified: bool, reason: str | None,
               ordered_steps: list[dict] = skeleton, text: str = summary) -> dict:
        return {"source": source, "verified": verified, "summary": text,
                "fallback_reason": reason, "next_step": NEXT_STEP,
                "steps": [{"order": index, **step} for index, step in enumerate(ordered_steps, 1)]}

    if not skeleton:
        return finish("rule", False, None)
    if os.getenv("G_CHECK_LOCAL_AI") != "1":
        return finish("rule", False, "disabled")
    if ai_runtime.phase() == "warming":
        return finish("rule", False, "warming")
    if ai_runtime.phase() == "unavailable":
        return finish("rule", False, ai_runtime.failure_reason() or "unavailable")
    if not retrieval._model_location_is_allowed():
        return finish("rule", False, "unavailable")
    timeout = _timeout_seconds()
    try:
        model = _available_model(timeout)
        if model is None:
            return finish("rule", False, "model_missing")
        material = json.dumps(skeleton, ensure_ascii=False)
        payload = {"model": model, "stream": False, "think": False, "format": "json",
                   "keep_alive": local_ai.KEEP_ALIVE,
                   "options": {"temperature": 0, "seed": 0, "num_predict": 500},
                   "messages": [
                       {"role": "system", "content":
                        "승인 규칙의 판정은 확정됐다. 보완 방법만 JSON으로 제안한다. "
                        "자격·선정 결론, 새 숫자·날짜·기간을 만들지 않는다. "
                        "공고 인용과 쪽은 출력하지 않는다. "
                        "이미 한 일을 쓰지 말고 사용자가 앞으로 할 일을 현재형·명령형으로만 쓴다. "
                        "시스템이 업로드·수정하거나 대신 처리했다고 주장하지 않는다."},
                       {"role": "user", "content":
                        "/no_think\n아래 항목만 사용하세요. 같은 category 안에서만 순서를 바꾸세요. "
                        "item_id, 서류 이름, 비교값, 조치의 뜻을 보존하세요. "
                        "값 불일치에서는 '새 신청으로 다시 시작'과 서류 '다시 올리세요' 또는 '다시 업로드하세요'를 모두 안내하세요. "
                        "summary와 reason은 각각 짧은 한 문장으로 쓰세요. "
                        "좋은 예: '누락된 서류를 업로드하고 다른 값을 확인하세요.' "
                        "나쁜 예: '업로드와 수정을 수행했습니다.' "
                        "상황은 '서류가 없습니다/값이 다릅니다/날짜가 맞지 않습니다'처럼 쓰고 "
                        "조치는 '~하세요'로 쓰세요. "
                        "JSON 최상위 키는 정확히 summary와 steps 두 개입니다. "
                        "steps는 객체 배열이며 각 객체의 키는 정확히 item_id, reason, action입니다. "
                        "'item_id/reason/action'이라는 합친 키를 만들지 마세요. "
                        "형식: {\"summary\":\"한 문장\",\"steps\":[{\"item_id\":\"원래 ID\","
                        "\"reason\":\"한 문장\",\"action\":\"보존된 조치\"}]}\n"
                        + material},
                   ]}
        for attempt in range(2):
            response = local_ai._request("/api/chat", payload, timeout=timeout)
            raw = response.get("message", {}).get("content")
            try:
                proposal = json.loads(raw)
                parsed = True
            except (KeyError, TypeError, ValueError):
                proposal = None
                parsed = False
            valid, failure, failed_value = _validation_result(proposal, skeleton, protected)
            if os.getenv("G_CHECK_REPAIR_PLAN_DEBUG") == "1":
                logging.getLogger(__name__).warning("repair_plan_debug %s", json.dumps({
                    "attempt": attempt + 1, "raw": raw, "parsed": parsed,
                    "valid": valid, "failure": failure, "failed_value": failed_value,
                }, ensure_ascii=False, default=str))
            if valid:
                by_id = {step["item_id"]: step for step in skeleton}
                steps = [{**by_id[entry["item_id"]], "reason": entry["reason"],
                          "action": entry["action"]} for entry in proposal["steps"]]
                return finish("ai", True, None, steps)
            if attempt == 0:
                payload["messages"].append({"role": "user", "content":
                    "직전 답은 검증에 실패했습니다. 항목 집합·분류 순서·서류명·비교값을 "
                    "그대로 두고, 결론이나 새로운 숫자 없이 다시 JSON으로 답하세요. "
                    "이미 한 일을 주장하지 말고 앞으로 할 일만 '~하세요'로 쓰세요."})
    except TimeoutError:
        return finish("rule", False, "timeout")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
        return finish("rule", False, "unavailable")
    return finish("rule", False, "validation_failed")
