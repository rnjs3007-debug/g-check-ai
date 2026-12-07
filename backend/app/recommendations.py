"""Conservative, explainable candidate matching; no eligibility guarantees."""

from datetime import date, datetime, timedelta, timezone


def today_korea() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()


def effective_status(notice: dict, today: date) -> str:
    status = notice.get("application_status", "unknown")
    if status != "open":
        return status
    try:
        opens = date.fromisoformat(notice["opens_on"]) if notice.get("opens_on") else None
        closes = date.fromisoformat(notice["closes_on"]) if notice.get("closes_on") else None
    except (ValueError, TypeError):
        return "unknown"
    if opens and closes and opens > closes:
        return "unknown"
    if closes and closes < today:
        return "closed"
    if opens and opens > today:
        return "scheduled"
    return "open"


def is_current_notice(notice: dict, today: date) -> bool:
    return (notice.get("approval_status") == "approved" and notice.get("demo_only") is False
            and effective_status(notice, today) == "open")


def recommend(profile: dict, notices: list[dict], today: date, mode: str = "current") -> list[dict]:
    if not profile.get("confirmed"):
        return []
    items = []
    for notice in notices:
        if mode == "current":
            if not is_current_notice(notice, today):
                continue
        elif (notice.get("approval_status") != "approved" or notice.get("demo_only") is not True
              or effective_status(notice, today) != "closed"):
            continue
        if notice.get("applicant_type") != profile.get("applicant_type"):
            continue
        matched = ["신청 유형 일치"]
        unknown = ["세부 자격·제외 조건·기존 지원 이력은 별도 확인이 필요합니다."]
        target_region = notice.get("region") or {}
        user_region = profile.get("region") or {}
        mismatch = False
        for key, label in (("province", "시·도"), ("city", "시·군")):
            target = target_region.get(key)
            if target in {"전국", "전체"}:
                matched.append(f"{label} 제한 없음")
            elif not target or not user_region.get(key):
                unknown.append(f"{label} 조건을 확인해야 합니다.")
            elif target != user_region[key]:
                mismatch = True
            else:
                matched.append(f"{label}: {target}")
        if mismatch:
            continue
        overlap = sorted(set(profile.get("interests") or []) & set(notice.get("interests") or []))
        if overlap:
            matched.append("관심 분야: " + ", ".join(overlap))
        elif not notice.get("interests"):
            unknown.append("공고 관심 분야가 분류되지 않았습니다.")
        if not notice.get("closes_on"):
            unknown.append("정확한 접수 종료일을 확인해야 합니다.")
        items.append({
            "notice_id": notice["notice_id"], "title": notice.get("title", notice["notice_id"]),
            "application_status": effective_status(notice, today), "deadline": notice.get("closes_on"),
            "last_verified_at": notice.get("last_verified_at"), "last_verified_on": notice.get("last_verified_on"),
            "source_url": notice.get("source_url"), "check_supported": notice.get("check_supported", False),
            "demo_only": notice.get("demo_only", False), "matched_conditions": matched,
            "unconfirmed_conditions": unknown, "eligibility_confirmed": False,
            "reason": " · ".join(matched), "interest_match_count": len(overlap),
        })
        for field in ("applicant_type", "region", "opens_on", "closes_on"):
            if notice.get(field):
                items[-1][field] = notice[field]
    return sorted(items, key=lambda item: (-item["interest_match_count"], item["deadline"] or "9999-12-31", item["notice_id"]))
