"""Explain existing check results without changing their decisions."""

from __future__ import annotations

import http.client
import json
import os
import re
from time import perf_counter

from . import ai_runtime, local_ai, retrieval


DEFAULT_MODEL = "qwen3:1.7b"
BACKUP_MODEL = "qwen3:4b"
DEFAULT_TIMEOUT_SECONDS = 20
STATUS_LABELS = {
    "missing": "누락",
    "mismatch": "불일치",
    "needs_review": "확인 필요",
    "ok": "확인됨",
}
_CITATION = re.compile(r"「([^「」\n]+)」\s*\((\d+)쪽\)")
_GUIDANCE_FORBIDDEN = (
    "해당 없음", "문제없음", "문제 없습니다", "가능합니다", "불가", "적격",
    "자격이 됩니다", "충족", "통과", "선정", "합격", "제외", "판정",
)


def _rules(retrieved_rules: list[dict] | dict) -> list[dict]:
    items = retrieved_rules.get("items", []) if isinstance(retrieved_rules, dict) else retrieved_rules
    if not isinstance(items, list):
        return []
    seen = set()
    allowed = []
    for item in items:
        if not isinstance(item, dict):
            continue
        quote, page = item.get("quote"), item.get("page")
        if not isinstance(quote, str) or not quote or type(page) is not int or page < 1:
            continue
        pair = (quote, page)
        if pair not in seen:
            allowed.append({"quote": quote, "page": page})
            seen.add(pair)
    return allowed


def build_context(check_item: dict, retrieved_rules: list[dict] | dict) -> dict:
    """Keep the fixed decision, next action, and literal approved evidence."""
    rules = _rules(retrieved_rules)
    name = str(check_item.get("item_name") or check_item.get("label") or check_item.get("rule_id") or "검수 항목")
    name = name.removeprefix("확인할 공고 조건: ").strip()
    # The check API historically passed the entire quote as the item name.
    # Take a short subject where possible; never repeat the full quote as a label.
    if any(name == re.sub(r"^[①-⑳]\s*", "", rule["quote"]).strip() for rule in rules):
        subject = re.match(r"(.+?)(?:은|는|이|가|을|를)\s", name)
        name = subject.group(1).strip() if subject else name.rstrip(".!? ")
        if not name or len(name) > 40 or name in {rule["quote"] for rule in rules}:
            name = "해당 항목"
    return {
        "status": check_item.get("status"),
        "item_name": name,
        "next_action": check_item.get("next_action") or "",
        "rules": rules,
    }


def validate_citations(text: str, retrieved_rules: list[dict] | dict) -> bool:
    """Require every cited span and page to match one returned rule verbatim."""
    if not isinstance(text, str) or not text.strip():
        return False
    citations = list(_CITATION.finditer(text))
    if not citations or text.count("「") != len(citations) or text.count("」") != len(citations):
        return False
    allowed = _rules(retrieved_rules)
    return all(any(match.group(1) in rule["quote"] and int(match.group(2)) == rule["page"]
                   for rule in allowed) for match in citations)


def fallback_explanation(check_item: dict, retrieved_rules: list[dict] | dict) -> str:
    name = str(check_item.get("item_name") or check_item.get("label") or check_item.get("rule_id") or "검수 항목")
    status = check_item.get("status")
    particle = "이" if "가" <= name[-1] <= "힣" and (ord(name[-1]) - ord("가")) % 28 else "가"
    lead = (f"{name}{particle} 확인되었습니다." if status == "ok" else
            f"{name}{particle} {STATUS_LABELS.get(status, '확인 필요')}입니다.")
    rules = _rules(retrieved_rules)
    if not rules:
        return lead if status == "ok" else f"{lead} {check_item.get('next_action') or '공고 근거를 확인해 주세요.'}"
    first = rules[0]
    evidence = f"공고 근거는 「{first['quote']}」({first['page']}쪽)입니다."
    if status == "ok":
        return f"{lead} {evidence}"
    return f"{lead} {evidence} {check_item.get('next_action') or '해당 자료를 확인해 주세요.'}"


def _timeout_seconds() -> float:
    try:
        value = float(os.getenv("G_CHECK_EXPLAIN_TIMEOUT_SECONDS",
                                os.getenv("G_CHECK_EXPLANATION_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS))))
        return value if 0 < value <= 120 else DEFAULT_TIMEOUT_SECONDS
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS


def _available_model(timeout: float) -> str | None:
    tags = local_ai._request("/api/tags", timeout=min(timeout, 3))
    available = {item.get("name") for item in tags.get("models", [])
                 if isinstance(item, dict) and not item.get("remote_model")}
    preferred = os.getenv("G_CHECK_EXPLANATION_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    if preferred in available:
        return preferred
    return BACKUP_MODEL if BACKUP_MODEL in available else None


def _at_most_two_sentences(text: str) -> bool:
    without_citations = _CITATION.sub("", text)
    return bool(text.strip()) and "\n" not in text and len(text) <= 500 and len(
        re.findall(r"[.!?](?=\s|$)", without_citations)) <= 2


def _numbers_grounded(text: str, context: dict, rules: list[dict]) -> bool:
    """Reject numbers invented or split outside the verbatim citation spans."""
    pattern = r"(?<!\d)\d[\d,]*(?:\.\d+)?%?(?!\d)"
    outside_citations = _CITATION.sub("", text)
    allowed = set(re.findall(pattern, str(context.get("item_name") or "") + " " +
                             " ".join(rule["quote"] for rule in rules)))
    return set(re.findall(pattern, outside_citations)).issubset(allowed)


def generate_explanation(context: dict) -> dict:
    """Try a local model twice; return a deterministic explanation on any failure."""
    started = perf_counter()
    rules = _rules(context.get("rules", []))
    check_item = {"status": context.get("status"), "item_name": context.get("item_name"),
                  "next_action": context.get("next_action")}
    model = None

    def fallback(reason: str) -> dict:
        return {"text": fallback_explanation(check_item, rules), "source": "fallback", "model": model,
                "citation_verified": False, "elapsed_ms": round((perf_counter() - started) * 1000),
                "fallback_reason": reason}

    if os.getenv("G_CHECK_LOCAL_AI") != "1":
        return fallback("disabled")
    if ai_runtime.phase() == "warming":
        return fallback("warming")
    if ai_runtime.phase() == "unavailable":
        return fallback(ai_runtime.failure_reason() or "unavailable")
    if not rules or not retrieval._model_location_is_allowed():
        return fallback("unavailable")
    timeout = _timeout_seconds()
    try:
        model = _available_model(timeout)
        if model is None:
            return fallback("model_missing")
        example_text = fallback_explanation(check_item, rules)
        example = json.dumps({"text": example_text}, ensure_ascii=False)
        payload = {
            "model": model, "stream": False, "think": False, "format": "json",
            "keep_alive": local_ai.KEEP_ALIVE,
            "options": {"temperature": 0, "seed": 0, "num_predict": 240},
            "messages": [
                {"role": "system", "content": "확정된 서류 검수 결과를 신청자에게 설명한다. JSON 객체의 text 문자열 하나로 답한다."},
                {"role": "user", "content":
                 f"/no_think\n확정 판정: {STATUS_LABELS.get(context.get('status'), '확인 필요')}\n"
                 f"승인된 설명 문장: {example_text}\n"
                 "판정·숫자·인용·쪽수·다음 행동을 바꾸지 마세요. JSON의 text에 승인된 설명 문장을 "
                 "글자 그대로 한 번만 넣으세요. 인용을 반복하거나 인용문 뒤에 조사를 붙이지 마세요. "
                 "확인된 항목에는 추가 행동을 붙이지 마세요. "
                 f"출력 형식: {example}"},
            ],
        }
        for _ in range(2):
            response = local_ai._request("/api/chat", payload, timeout=timeout)
            try:
                text = json.loads(response["message"]["content"])["text"]
            except (KeyError, TypeError, ValueError):
                continue
            if (isinstance(text, str) and text == example_text
                    and validate_citations(text, rules) and _numbers_grounded(text, context, rules)):
                return {"text": text, "source": "llm", "model": model,
                        "citation_verified": True, "elapsed_ms": round((perf_counter() - started) * 1000),
                        "fallback_reason": None}
            payload["messages"] = [*payload["messages"],
                {"role": "user", "content": "직전 답의 문구·쪽·숫자를 검증할 수 없었습니다. 위 입력의 숫자와 공고 원문만 그대로 사용해 다시 답하세요."}]
    except TimeoutError:
        return fallback("timeout")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
        return fallback("unavailable")
    return fallback("validation_failed")


def _guidance_has_conclusion(text: str) -> bool:
    return any(phrase in text for phrase in _GUIDANCE_FORBIDDEN)


def fallback_guidance(next_action: str, page: int) -> str:
    """Give a source-bound action without asserting eligibility or a decision."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", next_action)
    safe_action = next((part.strip().rstrip(".!? ") for part in parts
                        if part.strip() and not _guidance_has_conclusion(part)), "")
    if safe_action:
        return f"공고문 {page}쪽과 대조해 확인해 주세요: {safe_action}."
    return f"공고문 {page}쪽을 보며 해당 항목의 자료와 조건을 직접 확인해 주세요."


def generate_guidance(rule: dict) -> dict:
    """Explain one approved manual rule's next action without a check verdict."""
    started = perf_counter()
    rules = _rules([rule])
    action = rule.get("next_action") if isinstance(rule.get("next_action"), str) else ""
    page = rules[0]["page"] if rules else 0
    model = ""

    def fallback(reason: str) -> dict:
        return {"text": fallback_guidance(action, page), "source": "fallback", "model": model,
                "citation_verified": False, "elapsed_ms": round((perf_counter() - started) * 1000),
                "fallback_reason": reason}

    if os.getenv("G_CHECK_LOCAL_AI") != "1":
        return fallback("disabled")
    if ai_runtime.phase() == "warming":
        return fallback("warming")
    if ai_runtime.phase() == "unavailable":
        return fallback(ai_runtime.failure_reason() or "unavailable")
    if not rules or not action.strip() or not retrieval._model_location_is_allowed():
        return fallback("unavailable")
    timeout = _timeout_seconds()
    try:
        available = _available_model(timeout)
        if available is None:
            return fallback("model_missing")
        model = available
        quote = rules[0]["quote"]
        example = json.dumps({"text": f"{action.strip()}을 공고문 「{quote}」({page}쪽)와 "
                                      "대조해 확인해 주세요."}, ensure_ascii=False)
        payload = {
            "model": model, "stream": False, "think": False, "format": "json",
            "keep_alive": local_ai.KEEP_ALIVE,
            "options": {"temperature": 0, "seed": 0, "num_predict": 240},
            "messages": [
                {"role": "system", "content": "공고의 확인 방법만 안내한다. 판정이나 자격 결론을 내리지 않는다. JSON 객체의 text 문자열 하나로 답한다."},
                {"role": "user", "content":
                 f"/no_think\n공고 원문 ({page}쪽): {quote}\n승인 규칙의 다음 행동: {action}\n"
                 "이 두 문장과 쪽 번호 외의 사실, 신청자 정보, 판정 결과를 사용하지 마세요. "
                 "무엇을 어떻게 확인할지 쉬운 한국어 한두 문장으로 안내하세요. "
                 "자격, 적격, 제외, 선정 등의 결론을 말하지 마세요. "
                 "공고 원문 일부를 글자 그대로 「인용」(쪽수쪽) 형식으로 넣으세요. "
                 f"출력 형식 예: {example}"},
            ],
        }
        for attempt in range(2):
            response = local_ai._request("/api/chat", payload, timeout=timeout)
            try:
                text = json.loads(response["message"]["content"])["text"]
            except (KeyError, TypeError, ValueError):
                text = None
            if isinstance(text, str) and _guidance_has_conclusion(text):
                return fallback("validation_failed")
            if (isinstance(text, str) and _at_most_two_sentences(text)
                    and validate_citations(text, rules)
                    and _numbers_grounded(text, {"item_name": action}, rules)):
                return {"text": text, "source": "llm", "model": model,
                        "citation_verified": True, "elapsed_ms": round((perf_counter() - started) * 1000),
                        "fallback_reason": None}
            if attempt == 0:
                payload["messages"] = [*payload["messages"],
                    {"role": "user", "content": "직전 문장의 인용·쪽·숫자를 검증할 수 없었습니다. 승인 규칙의 문장만 사용해 다시 안내하세요."}]
    except TimeoutError:
        return fallback("timeout")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
        return fallback("unavailable")
    return fallback("validation_failed")
