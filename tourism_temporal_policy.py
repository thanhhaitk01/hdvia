"""HDVIA 1.0: separate durable traditions from time-bound operational notices.

Refresh intervals below are conservative review cadence, not proof that a
publisher has changed a tariff or schedule. No source-access permission,
publication approval or fabricated future date is implied.
"""
from datetime import datetime, timedelta, timezone
import re
from answer_focus import request_phrase


# Multiple labels are allowed. They describe the festival only after a
# source-backed profile review, never merely because its name has a keyword.
FESTIVAL_TYPES=("BELIEF_RELIGIOUS","HISTORICAL_COMMEMORATION","FOLK_COMMUNITY",
                "ETHNIC_CULTURAL","CRAFT_VILLAGE","CULTURAL_ARTS_FESTIVAL",
                "TOURISM_FOOD","INTERNATIONAL_EVENT")


_ANNOUNCEMENT_FRAME = re.compile(
    r"^(?:theo|căn cứ(?: vào)?) (?:thông báo|công bố|bản tin)\b[^,;.!?]*[,;]\s*")
_TRIP_PREPARATION = re.compile(
    r"\s+(?:để (?:(?:tôi|mình|đoàn) )?(?:chuẩn bị|lên kế hoạch (?:đi|tour)|lập tour|đi (?:chơi|tham quan))"
    r"|cho chuyến (?:đi|tham quan))\b")
# Use the same time grammar for the requested event and a traveller's
# arrival. An arrival qualifies the event unless the next clause asks
# explicitly about cultural background.
_DURATION = (
    r"(?:\d{1,4} ?(?:h|giờ|tiếng|phút|ngày|tuần|tháng)|"
    r"(?:một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|vài|mấy) (?:giờ|tiếng|phút|ngày|tuần|tháng))"
    r"(?: đồng hồ)?")
_RELATIVE_WINDOW = (
    r"(?:(?:tuần|tháng|năm) (?:này|tới|sau)|"
    r"(?:sáng|trưa|chiều|tối|đêm) (?:nay|mai|mốt|ngày mai)|"
    r"(?:thứ (?:hai|ba|tư|năm|sáu|bảy|bẩy|[2-7])|chủ nhật) (?:này|tới|sắp tới|sau)|"
    rf"(?:trong (?:vòng )?)?{_DURATION} (?:tới(?: đây)?|sắp tới|tiếp theo|nữa))")
_EVENT_WINDOW = re.compile(rf"\b{_RELATIVE_WINDOW}\b")
# A clock can be part of a ritual description. Treat it as a programme
# constraint only for an event search, never for the date of a source.
_CLOCK = r"(?:(?:lúc|vào) )?(?:[01]?\d|2[0-3])(?::[0-5]\d| ?(?:h|giờ)(?: ?[0-5]\d(?: phút)?)?)"
_TIME_FOCUS = rf"(?:{_RELATIVE_WINDOW}|{_CLOCK}|trong (?:vòng )?{_DURATION})"
_SEARCH_TIME = re.compile(rf"\b(?:{_CLOCK}|trong (?:vòng )?{_DURATION}|(?:vào )?tháng (?:0?[1-9]|1[0-2]))\b")
_EVENT_SEARCH = re.compile(
    r"\b(?:(?:lễ hội|sự kiện)(?: \w+){0,4} (?:nào|gì)|có (?:những |các )?(?:lễ hội|sự kiện))\b")
_VISIT_FRAME = re.compile(
    rf"^{_TIME_FOCUS} (?:tôi|mình|đoàn) (?:đi|đến|tới) "
    r"(?P<destination>[^,;.!?]{1,70})[,;.]\s*(?=\w)")
_VISIT_BACKGROUND = re.compile(
    r"\b(?:nguồn gốc|ý nghĩa|lịch sử|giới thiệu (?:về )?lễ hội truyền thống)\b")
_EXCLUDED_SCHEDULE = re.compile(
    rf"[,;]\s*không hỏi (?:về )?lịch {_TIME_FOCUS}[.!?]*$")
_EXPLICIT_PROGRAMME = (
    "sắp tới", "sắp diễn ra", "hôm nay", "ngày mai", "năm nay", "năm sau",
    "ngày kia", "ngày mốt", "sẽ có", "cuối tuần", "cuối tháng", "cuối năm",
    "sắp có", "sắp tổ chức", "sắp được tổ chức", "sẽ diễn ra", "sẽ tổ chức", "sẽ được tổ chức",
    "tuần này", "tuần tới", "tuần sau", "tháng này", "tháng tới", "tháng sau", "năm tới", "ngày tới",
    "dự kiến", "kế hoạch", "lịch tổ chức", "lịch diễn ra",
)


def festival_activity_question(question):
    """Set aside a citation lead-in whose date qualifies the announcement."""
    q = " ".join(str(question or "").casefold().split())
    return _ANNOUNCEMENT_FRAME.sub("", q)


def festival_request(question, domain="FESTIVAL", *, explicit_programme_only=False):
    """Classify the requested evidence, not an unverified festival identity."""
    q = _TRIP_PREPARATION.split(festival_activity_question(question), maxsplit=1)[0]
    q = _EXCLUDED_SCHEDULE.sub("", q)
    visit = _VISIT_FRAME.match(q)
    if visit:
        focus = q[visit.end():]
        if (_VISIT_BACKGROUND.search(focus)
                and not request_phrase(focus, "lễ hội nào", "khi nào", "lịch", "diễn ra", "sự kiện nào")):
            q = focus
    # Completed activities require evidence of actual occurrence, not a plan.
    if re.search(r"\b(?:đã (?:thực sự |thực tế )?(?:diễn ra|tổ chức|thực hiện|kết thúc)|"
                 r"vừa kết thúc|sau khi kết thúc|sau lễ hội|tổng kết|kết quả|hoạt động thực tế)\b", q):
        return "ACTUAL_OUTCOME"
    if re.search(r"\b(?:đang diễn ra|đang tổ chức|đang thực hiện)\b",q):
        return "IN_PROGRESS"
    if _SEARCH_TIME.search(q) and _EVENT_SEARCH.search(q):
        return "ANNOUNCED_PROGRAMME"
    if _EVENT_WINDOW.search(q) or request_phrase(q, *_EXPLICIT_PROGRAMME) or (
        re.search(r"\b(?:năm|nam) \d{4}\b", q)
        and request_phrase(q, "lịch", "chương trình", "tổ chức khi nào")
    ):
        return "ANNOUNCED_PROGRAMME"
    if re.search(r"\b(?:vừa qua|(?:thực tế )?đã có (?:những )?hoạt động)\b", q):
        return "ACTUAL_OUTCOME"
    if explicit_programme_only:
        return "FESTIVAL_PROFILE"
    if re.search(r"\b(?:sắp tới|năm nay|năm sau|năm\s+\d{4}|lịch tổ chức|lịch diễn ra|chương trình|hoạt động đi kèm|ngày tổ chức|khi nào|thời gian)\b",q):
        return "ANNOUNCED_PROGRAMME"
    if re.search(r"\b(?:nguồn gốc|lịch sử|ý nghĩa|ngày lệ|nghi lễ|thường có|theo lệ|phong tục|truyền thống)\b",q):
        return "TRADITION_OR_BACKGROUND"
    if domain in {"EVENT","CURRENT_EVENTS"} or re.search(
            r"\b(?:festival|tuần lễ du lịch|lễ hội pháo hoa|hoạt động)\b",q):
        return "ANNOUNCED_PROGRAMME"
    return "FESTIVAL_PROFILE"


def local_festival_profile_focus(question, locality_names):
    """Remove only non-event timing from an explicitly local profile request."""
    if festival_request(question) not in {"FESTIVAL_PROFILE", "TRADITION_OR_BACKGROUND"}:
        return ""
    text = _EXCLUDED_SCHEDULE.sub("", " ".join(str(question or "").casefold().split()))
    visit = _VISIT_FRAME.match(text)
    if visit:
        # Never discard an unrecognized destination or an additional task.
        if visit.group("destination").strip() not in locality_names:
            return ""
        text = text[visit.end():]
    return text


def policy_for(domain, question=""):
    domain=str(domain or "").upper()
    q=" ".join(str(question or "").casefold().split())
    if domain=="PRICE":
        kind="OPERATOR_TARIFF"
        fields=["exact_venue_id","operator","ticket_type","visitor_category","currency","effective_from","effective_to_or_current_confirmation","source_url","checked_at"]
    elif domain=="OPENING_HOURS":
        kind="OPERATOR_HOURS"
        fields=["exact_venue_id","operator","day_or_season","opening_and_last_admission","temporary_exceptions","effective_from","effective_to_or_current_confirmation","source_url","checked_at"]
    elif domain in {"SERVICE","ACCOMMODATION","ACCESSIBILITY","CURRENT","ROUTE"}:
        kind={"SERVICE":"OPERATOR_SERVICE_STATUS","ACCOMMODATION":"OPERATOR_ACCOMMODATION_STATUS",
              "ACCESSIBILITY":"VENUE_ACCESS_STATUS","CURRENT":"CURRENT_NOTICE",
              "ROUTE":"ROUTE_OPERATING_STATUS"}[domain]
        fields=["exact_entity_id","authoritative_publisher","specific_service_or_notice",
                "effective_from","effective_to_or_current_confirmation","source_url","checked_at"]
        if domain=="ROUTE":
            fields+=["exact_origin_id","exact_destination_id","travel_mode","route_status",
                     "restriction_or_closure_if_published"]
        if domain in {"SERVICE","ACCOMMODATION","ACCESSIBILITY"}:
            fields+=["operator","service_status","temporary_exceptions"]
    elif domain in {"FESTIVAL","EVENT","CURRENT_EVENTS"}:
        stage=festival_request(q,domain)
        profile_fields=["exact_festival_id","reviewed_festival_type_labels",
                        "classification_source","traditional_calendar_if_applicable",
                        "usual_rituals_if_evidenced","usual_community_activities_if_evidenced"]
        if stage in {"FESTIVAL_PROFILE","TRADITION_OR_BACKGROUND"}:
            return {"kind":"FESTIVAL_TRADITION" if stage=="TRADITION_OR_BACKGROUND" else "FESTIVAL_PROFILE",
                    "festival_request_stage":stage,"refresh_interval_hours":None,
                    "allowed_type_labels":list(FESTIVAL_TYPES),
                    "required_fields":profile_fields,
                    "rule":"Verify the type and usual practices; do not infer a specific year's programme from tradition."}
        fields=["exact_event_id","edition_year","organizer","announced_start_end","venue","activity_schedule","announcement_date","revision_or_status","source_url","checked_at"]
        if stage=="ACTUAL_OUTCOME":
            fields+=["actual_activity_results","actual_occurrence_evidence","outcome_report_date","changes_from_announcement"]
        elif stage=="IN_PROGRESS":
            fields+=["current_activity_confirmation","confirmation_time","changes_from_announcement"]
        return {"kind":"ANNUAL_EVENT_EDITION","festival_request_stage":stage,
                "allowed_type_labels":list(FESTIVAL_TYPES),
                "profile_required_fields":profile_fields,
                "refresh_interval_hours":24,"required_fields":fields,
                "publication_policy":"REVIEW_REQUIRED",
                "rule":"Keep usual rituals, announced activities, current confirmations and actual outcomes separate. Never use a programme as proof of occurrence."}
    else:
        return None
    return {"kind":kind,"refresh_interval_hours":24,"required_fields":fields,
            "publication_policy":"REVIEW_REQUIRED","rule":"Use exact authoritative notice and effective scope; do not present stale or unconfirmed details as current."}


def review_due(policy, checked_at, *, now=None):
    if not policy or not policy.get("refresh_interval_hours"):
        return False
    now=now or datetime.now(timezone.utc)
    try:
        if not isinstance(checked_at,str) or now.tzinfo is None or now.utcoffset() is None:
            return True
        stamp=datetime.fromisoformat(checked_at.replace("Z","+00:00"))
        if stamp.tzinfo is None or stamp.utcoffset() is None or stamp>now:
            return True
        return now-stamp>=timedelta(hours=policy["refresh_interval_hours"])
    except (ValueError,TypeError,OverflowError):
        return True


def due_record(record, *, now=None):
    policy=policy_for(record.get("domain"),record.get("question") or record.get("query"))
    if not policy or not policy.get("refresh_interval_hours"):
        return False
    # Use the last explicit source check, not the time a local worker copied
    # or saved the record. A future/expired notice requires rechecking.
    if review_due(policy,record.get("checked_at"),now=now):
        return True
    # Use the same validity rule as the answer engine, including Vietnam
    # local dates, exclusive timestamp ends and contradictory bounds.
    from source_freshness import temporal_status
    try:
        return temporal_status(record, now) != "CURRENT_OR_UNDATED"
    except (ValueError,TypeError,OverflowError):
        return True
