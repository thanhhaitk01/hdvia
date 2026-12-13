"""Dated source-review references, not current operating-status evidence.

Retain manually inspected primary-publisher reports as exact-scope research
leads. A launch report cannot verify today's timetable or availability.
No network, no warehouse promotion, no provider or publication authority.
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

_ROWS=(
    {"reference_id":"dn-bangkok-air-route-launch-20261201",
     "entity_id":"dst:da-nang","domains":("CURRENT","SERVICE"),
     "event_date":"2026-12-01","reviewed_on":"2026-12-13",
     "source_urls":(
        "https://caa.gov.vn/Pages/Print.aspx?NewsId=20261201164102865",
        "https://danangfantasticity.com/en/tin-tuc/da-nang-don-chuyen-bay-cua-thai-airways-mo-rong-ket-noi-voi-cac-thi-truong-xa-qua-bangkok"),
     "source_families":("VIETNAM_CIVIL_AVIATION_AUTHORITY","DANANG_TOURISM_AUTHORITY"),
     "evidence_kind":"DATED_LAUNCH_REPORT",
     "reference_summary":"Hai cơ quan công bố việc khai trương tuyến Bangkok–Đà Nẵng của Thai Airways ngày 01/12/2026.",
     "user_note":"Thông tin thay đổi đã được công bố ngày 01/12/2026: Thai Airways khai trương đường bay Bangkok – Đà Nẵng. Đây là thông tin về ngày khai trương; chưa xác nhận lịch bay hoặc tình trạng khai thác hiện tại.",
     "review_state":"HOLD_CURRENT_OPERATION_RECHECK"},
)

def research_references(entity_id, domain, *, today=None):
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    result=[]
    for row in _ROWS:
        if row["entity_id"]!=entity_id or domain not in row["domains"]:
            continue
        if not date.fromisoformat(row["reviewed_on"])<=today:
            continue
        result.append({**row,"domains":list(row["domains"]),
            "source_urls":list(row["source_urls"]),"source_families":list(row["source_families"]),
            "current_operation_verified":False,"independence_verified":False,
            "automatic_collection":False,"publication_authorized":False,
            "requires_current_operator_check":True})
    return result

def recent_change_references(question, entity_id, *, today=None):
    """Only generic recent-change questions, never specific live status."""
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    q=" ".join(str(question or "").casefold().strip(" ?.").split())
    # Explicit generic recent-change scope only; do not answer a named
    # hotel, tariff, live flight or date-specific question with an unrelated lead.
    import re
    place_name={"dst:da-nang":"đà nẵng"}.get(entity_id)
    if not place_name or place_name not in q:
        return []
    pattern=rf"(?:thông tin nào về {re.escape(place_name)} (?:đã )?thay đổi gần đây(?: và cần xác minh lại)?|(?:tại )?{re.escape(place_name)},? (?:có gì mới|có thay đổi gì gần đây|có thông tin mới gì|có điểm mới, dịch vụ mới, quy định mới hoặc thay đổi vận hành nào cần cập nhật))"
    if not re.fullmatch(pattern,q):
        return []
    return [r for r in research_references(entity_id,"CURRENT",today=today)
            if timedelta(0)<=today-date.fromisoformat(r["event_date"])<=timedelta(days=30)]
