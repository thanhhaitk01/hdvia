"""HDVIA 1.0: separate durable traditions from time-bound operational notices.

Refresh intervals below are conservative review cadence, not proof that a
publisher has changed a tariff or schedule. No source-access permission,
publication approval or fabricated future date is implied.
"""
from datetime import datetime, timedelta, timezone
import re


def policy_for(domain, question=""):
    domain=str(domain or "").upper()
    q=" ".join(str(question or "").casefold().split())
    if domain=="PRICE":
        kind="OPERATOR_TARIFF"
        fields=["exact_venue_id","operator","ticket_type","visitor_category","currency","effective_from","effective_to_or_current_confirmation","source_url","checked_at"]
    elif domain=="OPENING_HOURS":
        kind="OPERATOR_HOURS"
        fields=["exact_venue_id","operator","day_or_season","opening_and_last_admission","temporary_exceptions","effective_from","effective_to_or_current_confirmation","source_url","checked_at"]
    elif domain in {"EVENT","CURRENT_EVENTS"} or (domain=="FESTIVAL" and re.search(
            r"\b(?:sắp tới|năm nay|năm sau|năm\s+\d{4}|lịch tổ chức|khi nào|thời gian|chương trình|hoạt động đi kèm|ngày tổ chức)\b",q)):
        kind="ANNUAL_EVENT_EDITION"
        fields=["exact_event_id","edition_year","organizer","announced_start_end","venue","activity_schedule","announcement_date","revision_or_status","source_url","checked_at"]
    elif domain=="FESTIVAL":
        return {"kind":"FESTIVAL_TRADITION","refresh_interval_hours":None,
                "required_fields":["exact_festival_id","traditional_calendar","local_tradition_source"],
                "rule":"Keep the traditional date separate from each year's confirmed programme; do not assume all festivals are lunar or every edition is unchanged."}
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
    valid_to=record.get("valid_to")
    if valid_to:
        try:
            from zoneinfo import ZoneInfo
            current=(now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()
            return datetime.fromisoformat(str(valid_to)).date()<current
        except (ValueError,TypeError):
            return True
    return False
