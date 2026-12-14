"""Official disaster bulletin review and exact-scope consumption, HDVIA 1.0.

A public website is a discovery lead, not an authorized live connector.
Only reviewed, timestamped snapshots from the approved acquisition path
may be consumed. This module never fetches a page or claims no danger.
"""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urlsplit
import json
import os

SOURCES={
    "nchmf":{"publisher":"Trung tâm Dự báo khí tượng thủy văn quốc gia","url":"https://nchmf.gov.vn/","hosts":{"nchmf.gov.vn","www.nchmf.gov.vn"}},
    "landslide":{"publisher":"Hệ thống cảnh báo lũ quét, sạt lở đất","url":"https://luquetsatlo.nchmf.gov.vn/","hosts":{"luquetsatlo.nchmf.gov.vn"}},
    "vndms":{"publisher":"Hệ thống giám sát thiên tai Việt Nam","url":"https://vndms.gov.vn/","hosts":{"vndms.gov.vn","www.vndms.gov.vn"}},
    "disaster_authority":{"publisher":"Cục Quản lý đê điều và Phòng, chống thiên tai","url":"https://phongchongthientai.mard.gov.vn/","hosts":{"phongchongthientai.mard.gov.vn"}},
    "meteorology_authority":{"publisher":"Cục Khí tượng Thủy văn","url":"https://vnmha.mae.gov.vn/","hosts":{"vnmha.mae.gov.vn"}},
}
FILE=Path(__file__).resolve().parent/"data/warehouse/reviewed_official_hazard_alerts.json"
MAX_AGE=timedelta(minutes=15)
LOCAL=ZoneInfo("Asia/Ho_Chi_Minh")

def research_policy():
    return {"source_leads":[{"source_id":k,"publisher":v["publisher"],"url":v["url"],
                "access":"REVIEW_REQUIRED","live_connector_confirmed":False} for k,v in SOURCES.items()],
            "required_fields":["bulletin_id","revision","publisher_id","source_url","checked_at",
               "issued_at","valid_from","valid_to","exact_affected_entity_ids",
               "hazard_type","official_risk_level_if_published","advice","status","supersedes_or_cancels"],
            "refresh_on_query":True,"target_review_interval_minutes":15,
            "priority":"OFFICIAL_CURRENT_BULLETIN_FIRST",
            "automatic_collection_authorized":False,"publication_authorized":False}

def _stamp(value):
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return dt if dt.tzinfo else None
    except (ValueError,TypeError):
        return None

def _source_ok(row):
    source=SOURCES.get(row.get("publisher_id"))
    if not source:
        return False
    try:
        p=urlsplit(row.get("source_url") or "")
        return p.scheme=="https" and p.hostname in source["hosts"] and not p.username and not p.password and p.port in (None,443) and p.path not in ("","/")
    except (ValueError,TypeError):
        return False

def read_reviewed_snapshot():
    path = Path(os.environ.get("HDVIA_OFFICIAL_HAZARD_SNAPSHOT") or FILE)
    try:
        with path.open("rb") as stream:
            raw = stream.read(2_000_001)
        if len(raw)>2_000_000:
            return {}
        return json.loads(raw)
    except (OSError,ValueError,TypeError):
        return {}

def active_alerts(place,*,now=None,dates=None,snapshot=None):
    now=now or datetime.now(timezone.utc)
    out={"status":"OFFICIAL_COVERAGE_UNCONFIRMED","alerts":[],"sources":[],
         "messages":[],"safety_clearance":False}
    entity=place.get("entity_id")
    doc=read_reviewed_snapshot() if snapshot is None else snapshot
    if not entity or not isinstance(doc,dict) or doc.get("schema_version")!=1:
        return out
    checked=_stamp(doc.get("checked_at"))
    if not checked or not timedelta(0)<=now-checked<=MAX_AGE:
        return out
    rows=doc.get("records")
    if not isinstance(rows,list):
        return out
    # Fail closed on conflicting same-revision records. Resolve each publisher's
    # own bulletin stream before filtering by place or validity. A cancellation
    # must not resurrect the previous warning.
    latest={}
    observed_revisions={}
    for row in rows:
        if not isinstance(row,dict) or not _source_ok(row):
            continue
        bid=row.get("bulletin_id"); rev=row.get("revision")
        if not isinstance(bid,str) or not bid or type(rev)!=int or rev<1:
            continue
        key=(row["publisher_id"],bid)
        # A pending higher revision on this exact official stream cannot
        # cancel a reviewed warning, but the older version is no longer
        # safe to describe as confirmed current.
        observed_revisions[key]=max(observed_revisions.get(key,0),rev)
        issued=_stamp(row.get("issued_at"))
        if row.get("review_status")!="REVIEWED_OFFICIAL_BULLETIN" or not issued or issued>checked:
            continue
        old=latest.get(key)
        if old and old["revision"]==rev and old!=row:
            return out
        if old is None or rev>old["revision"]:
            latest[key]=row
    # A reviewed later bulletin may explicitly replace/cancel a different
    # bulletin ID. Only honor same-publisher links to strictly older issues.
    # Never infer replacement from overlapping geography or hazard names.
    superseded=set()
    uncertain_replacements=set()
    for key,row in latest.items():
        refs=row.get("supersedes_or_cancels")
        if (row.get("status") not in {"ACTIVE","CANCELLED","SUPERSEDED"}
                or not isinstance(refs,list) or len(refs)>100
                or not all(isinstance(ref,str) and ref and ref!=key[1] for ref in refs)):
            continue
        for ref in refs:
            target=(key[0],ref)
            older=latest.get(target)
            if older and _stamp(older["issued_at"])<_stamp(row["issued_at"]):
                # A supersession/cancellation is authoritative only while its
                # own stream's latest observed revision has been reviewed.
                # Keep the original precaution when a newer revision is pending.
                if observed_revisions[key]>row["revision"]:
                    uncertain_replacements.add(target)
                else:
                    superseded.add(target)
    today=now.astimezone(LOCAL).date().isoformat()
    target_dates={d for d in dates if isinstance(d,str) and d>=today} if dates is not None else {today}
    if not target_dates:
        return out
    for key,row in latest.items():
        if key in superseded or row.get("status")!="ACTIVE":
            continue
        start=_stamp(row.get("valid_from")); end=_stamp(row.get("valid_to"))
        if not start or not end or not start<end or end<=now:
            continue
        scope=row.get("exact_affected_entity_ids")
        if not isinstance(scope,list) or entity not in scope:
            continue
        # Include a currently issued warning only if its validity overlaps a
        # requested local calendar day (never a past event in an old archive).
        if not any(start.astimezone(LOCAL).date().isoformat()<=d<=
                   (end-timedelta(microseconds=1)).astimezone(LOCAL).date().isoformat()
                   for d in target_dates if isinstance(d,str)):
            continue
        advice=row.get("advice"); hazard=row.get("hazard_type")
        if not isinstance(advice,str) or not advice.strip() or not isinstance(hazard,str) or not hazard.strip():
            continue
        out["alerts"].append({"publisher":SOURCES[row["publisher_id"]]["publisher"],
             "place":place.get("name"),"entity_id":entity,"revision":row["revision"],
             "issued_at":row["issued_at"],"checked_at":checked.isoformat(),"advice":advice,
             "bulletin_id":row["bulletin_id"],"hazard_type":hazard,"valid_from":start.isoformat(),"valid_to":end.isoformat(),
             "official_risk_level":row.get("official_risk_level"),"source_url":row["source_url"],
             "newer_revision_unconfirmed":observed_revisions[key]>row["revision"] or key in uncertain_replacements})
        pending=observed_revisions[key]>row["revision"] or key in uncertain_replacements
        out["sources"].append(row["source_url"])
        label="Bản tin cảnh báo chính thức đã đối chiếu trước đó" if pending else "Cảnh báo chính thức"
        out["messages"].append(f"{label} tại {place.get('name') or 'khu vực được hỏi'} — "
            f"{SOURCES[row['publisher_id']]['publisher']}: {hazard}. "
            f"Hiệu lực từ {start.astimezone(LOCAL):%H:%M %d/%m/%Y} đến {end.astimezone(LOCAL):%H:%M %d/%m/%Y}. {advice} "
            "Bạn nên tuân thủ hướng dẫn của cơ quan chức năng và kiểm tra lại trước khi di chuyển.")
        if pending:
            out["messages"].append("Có phiên bản mới chưa được xác minh; chưa xác nhận bản tin trước còn là bản hiện hành. Không coi đây là thông báo hết nguy hiểm.")
    if out["alerts"]:
        out["status"]=("MATCHING_OFFICIAL_BULLETIN_UPDATE_PENDING"
                       if any(a["newer_revision_unconfirmed"] for a in out["alerts"])
                       else "MATCHING_OFFICIAL_BULLETIN")
    return out

def apply_to_risk(risk,official):
    if not official.get("alerts"):
        return risk
    # HIGH is HDVIA's conservative trip-planning priority, not an official
    # disaster risk level. Preserve the official level as separate metadata.
    return {**risk,"level":"HIGH","official_alerts":official,
            "reason":" ".join(official["messages"])+" "+risk.get("reason",""),
            "action":"Ưu tiên hướng dẫn chính thức; kiểm tra việc hoãn, đổi tuyến hoặc dừng hoạt động trước khi tiếp tục."}
