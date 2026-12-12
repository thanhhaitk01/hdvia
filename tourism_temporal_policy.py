"""HDVIA 1.0: separate durable traditions from time-bound operational notices.

Refresh intervals below are conservative review cadence, not proof that a
publisher has changed a tariff or schedule. No source-access permission,
publication approval or fabricated future date is implied.
"""
from datetime import datetime, timedelta, timezone
import re


# Multiple labels are allowed. They describe the festival only after a
# source-backed profile review, never merely because its name has a keyword.
FESTIVAL_TYPES=("BELIEF_RELIGIOUS","HISTORICAL_COMMEMORATION","FOLK_COMMUNITY",
                "ETHNIC_CULTURAL","CRAFT_VILLAGE","CULTURAL_ARTS_FESTIVAL",
                "TOURISM_FOOD","INTERNATIONAL_EVENT")


def festival_request(question, domain="FESTIVAL"):
    """Classify the requested evidence, not an unverified festival identity."""
    q=" ".join(str(question or "").casefold().split())
    # Completed activities require evidence of actual occurrence, not a plan.
    if re.search(r"\b(?:đã diễn ra|đã tổ chức|đã thực hiện|đã kết thúc|sau khi kết thúc|sau lễ hội|tổng kết|kết quả|hoạt động thực tế)\b",q):
        return "ACTUAL_OUTCOME"
    if re.search(r"\b(?:đang diễn ra|đang tổ chức|đang thực hiện)\b",q):
        return "IN_PROGRESS"
    if re.search(r"\b(?:sắp tới|năm nay|năm sau|năm\s+\d{4}|lịch tổ chức|lịch diễn ra|chương trình|hoạt động đi kèm|ngày tổ chức|khi nào|thời gian)\b",q):
        return "ANNOUNCED_PROGRAMME"
    if re.search(r"\b(?:nguồn gốc|lịch sử|ý nghĩa|ngày lệ|nghi lễ|thường có|theo lệ|phong tục|truyền thống)\b",q):
        return "TRADITION_OR_BACKGROUND"
    if domain in {"EVENT","CURRENT_EVENTS"} or re.search(
            r"\b(?:festival|tuần lễ du lịch|lễ hội pháo hoa|hoạt động)\b",q):
        return "ANNOUNCED_PROGRAMME"
    return "FESTIVAL_PROFILE"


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
        stamp=datetime.fromisoformat(str(checked_at).replace("Z","+00:00"))
        if stamp.tzinfo is None or stamp>now:
            return True
        return now-stamp>=timedelta(hours=policy["refresh_interval_hours"])
    except (ValueError,TypeError):
        return True


def due_record(record, *, now=None):
    policy=policy_for(record.get("domain"),record.get("question") or record.get("query"))
    if not policy or not policy.get("refresh_interval_hours"):
        return False
    # Use the last explicit source check, not the time a local worker copied
    # or saved the record. A future/expired notice requires rechecking.
    if review_due(policy,record.get("checked_at"),now=now):
        return True
    from zoneinfo import ZoneInfo
    instant=now or datetime.now(timezone.utc)
    local=instant.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
    # Date-only values retain the stated local calendar-day scope; timestamps
    # must carry an offset and are compared at their actual instant.
    for field in ("valid_from","valid_to"):
        raw=record.get(field)
        if raw is None or raw=="":
            continue
        try:
            if not isinstance(raw,str):
                return True
            bound=datetime.fromisoformat(raw.replace("Z","+00:00"))
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}",raw):
                if (field=="valid_from" and bound.date()>local.date()) or (
                        field=="valid_to" and bound.date()<local.date()):
                    return True
            elif bound.tzinfo is None:
                return True
            elif (field=="valid_from" and bound>instant) or (field=="valid_to" and bound<=instant):
                return True
        except (ValueError,TypeError):
            return True
    return False
