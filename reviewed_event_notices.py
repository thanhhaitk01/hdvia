"""Consume exact reviewed event notices; never equate a search lead with truth.

The read path is deliberately independent of search access permission. Only a
curated structured snapshot with explicit full-document review and source
identity may enter this lane. No HTML fetching, credentials, or network calls.
"""
from datetime import datetime,date,timedelta,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import json,re

FILE=Path(__file__).resolve().parent/"data/warehouse/reviewed_event_notices.json"
LOCAL=ZoneInfo("Asia/Ho_Chi_Minh")
MAX_AGE=timedelta(hours=24)

def _generic_upcoming(question):
    # Narrow explicit general event requests only. Do not return a different
    # named event, an exact-date result, past outcomes or a festival history.
    q=" ".join(str(question or "").casefold().strip(" ?.!").split())
    return bool(re.search(r"\b(?:sự kiện|lễ hội)(?: du lịch)? (?:sắp tới|sắp diễn ra)\b",q) and
                not re.search(r"\b(?:đã|đang diễn ra|nguồn gốc|lịch sử|năm\s+\d{4}|ngày\s+\d|tháng\s+\d|festival)\b",q))

def upcoming_reference_leads(question,place,*,today=None):
    if not _generic_upcoming(question) or not place.get("entity_id"):
        return []
    from event_reference_leads import event_leads_for_task
    return event_leads_for_task({"domain":"EVENT","entity_id":place["entity_id"],
                                 "question":question},today=today)


def unresolved_schedule_messages(leads):
    """Explain retained discrepancies without confirming either schedule."""
    lines=[]
    for lead in leads:
        conflict=lead.get("schedule_conflict")
        if not conflict or conflict.get("state")!="HOLD_SCHEDULE_RECONCILIATION":
            continue
        ranges=sorted({(r["start"],r["end"]) for r in conflict["source_records"]})
        dates=[" – ".join(date.fromisoformat(value).strftime("%d/%m/%Y")
                          for value in (start,end)) for start,end in ranges]
        lines.append(f"{lead['title']}: các nguồn công bố ghi lịch khác nhau ({'; '.join(dates)}). "
                     "Chưa xác nhận lịch nào còn hiệu lực; cần đối chiếu thông báo mới nhất của ban tổ chức.")
    return lines

def dated_official_plan(question,place,leads,*,today=None):
    """Only the exact scope of a directly read government announcement.

    A dated publisher statement is not live confirmation or authorization to
    publish new warehouse claims. Do not generalize its dates to branch events.
    """
    today=today or datetime.now(LOCAL).date()
    if not _generic_upcoming(question) or place.get("entity_id")!="dst:da-nang":
        return None
    source="https://tienphuoc.danang.gov.vn/chi-tiet-tin/group/119/nid/6897/default"
    checked=date(2026,12,15)
    # This is a manual read of the public announcement, not an automated
    # retrieval timestamp or guarantee against later amendments.
    if not checked<=today<=checked+timedelta(days=1):
        return None
    matched=[r for r in leads if r.get("entity_id")=="dst:da-nang"
             and r.get("title")=="Lễ hội Chào năm mới 2027"
             and r.get("start")=="2026-12-30" and r.get("end")=="2027-01-03"
             and source in r.get("source_urls",[])
             and not r.get("schedule_conflict")
             and (r.get("publisher_page_review") or {}).get("source_url")==source]
    if len(matched)!=1:
        return None
    return {"messages":[
        "Theo thông báo ngày 05/11/2026 của cổng thông tin xã Tiên Phước về Kế hoạch 561/KH-UBND, Lễ hội Chào năm mới Đà Nẵng 2027 dự kiến từ 30/12/2026 đến 03/01/2027.",
        "Khai mạc theo kế hoạch: 19–22 giờ ngày 31/12/2026, tại khu sân khấu vòng bán nguyệt phố đi bộ Bạch Đằng; nội dung là chương trình nghệ thuật.",
        "Đây là lịch đã công bố, đối chiếu nội dung thông báo ngày 15/12/2026; chưa xác nhận phiên bản mới nhất hoặc việc chương trình thực sự diễn ra."],
        "sources":[source],"claim_verified":False,"live_confirmed":False,
        "publication_authorized":False}


def _stamp(value):
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return dt if dt.tzinfo else None
    except (ValueError,TypeError):
        return None

def _source_ok(value):
    # Explicit authority website scope, not an arbitrary link that mentions
    # the event. Curator must also attest publisher and exact notice scope.
    try:
        p=urlsplit(value)
        host=(p.hostname or "").lower()
        return (p.scheme=="https" and not p.username and not p.password
                and p.port in (None,443) and p.path not in ("","/")
                and (host=="vietnamtourism.gov.vn" or host.endswith(".gov.vn")))
    except (ValueError,TypeError,AttributeError):
        return False

def _read():
    try:
        if FILE.stat().st_size>2_000_000:
            return {}
        return json.loads(FILE.read_text(encoding="utf8"))
    except (OSError,ValueError,TypeError):
        return {}

def answer_upcoming(question,place,*,now=None,snapshot=None):
    if not _generic_upcoming(question) or not place.get("entity_id"):
        return None
    now=now or datetime.now(timezone.utc)
    doc=_read() if snapshot is None else snapshot
    if not isinstance(doc,dict) or doc.get("schema_version")!=1:
        return None
    if not isinstance(doc.get("records"),list):
        return None
    today=now.astimezone(LOCAL).date()
    latest={}
    for r in doc["records"]:
        if not isinstance(r,dict):
            continue
        # Select revisions before evaluating their evidence. A newer pending
        # or invalid notice must not silently revive an older approved one.
        key=r.get("event_edition_id");rev=r.get("revision")
        if not isinstance(key,str) or not key or type(rev)!=int or rev<1:
            continue
        old=latest.get(key)
        if old and old["revision"]==rev and old!=r:
            return None
        if not old or rev>old["revision"]:
            latest[key]=r
    rows=[]
    for r in latest.values():
        if r.get("place_entity_id")!=place["entity_id"]:
            continue
        # Check the latest revision first: never revive a stale, superseded
        # or cancelled schedule even if an older revision is fresh.
        if r.get("review_status")!="REVIEWED_FULL_OFFICIAL_NOTICE":
            continue
        if not _source_ok(r.get("source_url")) or r.get("source_access_reviewed") is not True:
            continue
        issued=_stamp(r.get("issued_at"))
        if not issued or issued>now:
            continue
        checked=_stamp(r.get("checked_at"))
        if not checked or not timedelta(0)<=now-checked<=MAX_AGE or checked<issued:
            continue
        if r.get("status")!="ANNOUNCED":
            continue
        try:
            start=date.fromisoformat(r["start"]);end=date.fromisoformat(r["end"])
        except (TypeError,ValueError,KeyError):
            continue
        if not today<=start<=end:
            continue
        # An edition may be named for the new year even when its
        # programme starts in December. Keep the year within the actual
        # announced date range, without inferring it from the title.
        if type(r.get("edition_year"))!=int or not start.year<=r["edition_year"]<=end.year:
            continue
        if not all(isinstance(r.get(k),str) and r[k].strip() for k in
                   ("title","venue","organizer","activity","reviewed_document_sha256")):
            continue
        if not re.fullmatch(r"[a-f0-9]{64}",r["reviewed_document_sha256"]):
            continue
        rows.append((start,end,r,checked))
    if not rows:
        return None
    rows.sort(key=lambda x:(x[0],x[2]["event_edition_id"]))
    lines=[f"Tại {place['name']}, HDVIA có các thông báo chương trình sắp tới đã đối chiếu:"]
    evidence=[];sources=[]
    for start,end,r,checked in rows[:5]:
        dates=start.strftime("%d/%m/%Y")
        if end!=start: dates+=" – "+end.strftime("%d/%m/%Y")
        fact=f"{r['title']}: dự kiến {dates}, tại {r['venue']}. Hoạt động công bố: {r['activity']}. Đơn vị tổ chức: {r['organizer']}."
        lines.append(fact+" Kiểm tra thông báo lần cuối: "+checked.astimezone(LOCAL).strftime("%H:%M %d/%m/%Y")+".")
        evidence.append({"subject":place["name"],"entity_id":place["entity_id"],"claim_key":"CURRENT_EVENTS",
                         "fact":fact,"status":"REFERENCE","source_urls":[r["source_url"]],
                         "updated_at":checked.isoformat(),"review_status":r["review_status"]})
        sources.append(r["source_url"])
    lines.append("Đây là kế hoạch đã công bố, không phải xác nhận sự kiện đã diễn ra hay danh sách đầy đủ. Bạn nên kiểm tra lại trước ngày tham quan.")
    # PARTIAL preserves the difference between a reviewed programme and
    # current independent confirmation or an exhaustive event calendar.
    return {"answer":"\n".join(lines),"confidence":"MEDIUM","data_status":"PARTIAL",
            "knowledge_evidence":evidence,"sources":list(dict.fromkeys(sources))}
