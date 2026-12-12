"""Nationwide discovery planning for new tourism events.

Build province-scoped, date-scoped search work without requiring a known
festival identity. Reference leads and queries are not evidence, nor permission
to crawl. A bounded cursor rotates across all province units and persists
pending tasks; no network or paid search is invoked by this module.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib,json

BASE=Path(__file__).resolve().parent
WATCH_STATE=BASE/"data/acquisition/festival_discovery_watch.json"
TOPICS=("lễ hội mới, lần đầu tổ chức, festival",
        "tuần lễ du lịch, ngày hội văn hóa, sự kiện quảng bá",
        "lễ hội ẩm thực, làng nghề, nghệ thuật, thể thao du lịch")
LOCAL=ZoneInfo("Asia/Ho_Chi_Minh")

def plan_watch(root,previous=None,*,today=None,cap=12):
    today=today or datetime.now(LOCAL).date()
    doc=json.loads((Path(root)/"data/province_catalog_2026.json").read_text(encoding="utf8"))
    units=doc["provinces"]
    codes=[str(u["code"]) for u in units]
    if len(codes)!=doc["count"] or len(codes)!=len(set(codes)) or not codes:
        raise ValueError("Invalid province inventory")
    # Include future year from October; annual events may be announced early.
    years=[today.year,today.year+1] if today.month>=10 else [today.year]
    specs=[(u,year) for year in years for u in units]
    old=previous if isinstance(previous,dict) else {}
    cursor=old.get("cursor",0)
    cursor=cursor if type(cursor)==int and cursor>=0 else 0
    if old.get("scope_years")!=years or old.get("province_codes")!=codes:
        cursor=0
    cap=max(1,min(34,int(cap),len(specs)))
    tasks=[]
    for offset in range(cap):
        u,year=specs[(cursor+offset)%len(specs)]
        code=str(u["code"]); name=u["name"]
        key=hashlib.sha256(f"festival-discovery|{code}|{year}".encode()).hexdigest()[:24]
        tasks.append({"task_id":"festival-watch:"+key,"domain":"FESTIVAL",
            "province_code":code,"province_name":name,"edition_year":year,
            "question":f"{name} có những lễ hội hoặc sự kiện du lịch mới công bố cho năm {year} nào?",
            "search_queries":[f"{name} {topic} {year} thông báo chính thức" for topic in TOPICS],
            "source_priority":["cổng thông tin tỉnh/thành","cơ quan quản lý du lịch",
                "cổng thông tin xã/phường/đặc khu","ban tổ chức hoặc đơn vị khai thác",
                "Cục Du lịch Quốc gia Việt Nam"],
            "required_evidence":["event_identity","edition_year","organizer",
               "exact_venue","official_announcement","programme_status",
               "issued_at","checked_at","source_url"],
            "candidate_status":"HOLD_DISCOVERY_AND_SOURCE_REVIEW",
            "publication_authorized":False,"live_search_executed":False})
    # Carry unresolved requests across rotations; rediscovery does not mark done.
    prior={r["task_id"]:r for r in old.get("pending",[]) if isinstance(r,dict)
           and r.get("candidate_status")=="HOLD_DISCOVERY_AND_SOURCE_REVIEW"
           and r.get("edition_year") in years and r.get("province_code") in codes
           and isinstance(r.get("task_id"),str)}
    # Rebuild retained rows from the canonical province/year contract rather
    # than trusting a stale or altered persisted question/source-priority list.
    canonical={}
    for unit,year in specs:
        code=str(unit["code"])
        key="festival-watch:"+hashlib.sha256(f"festival-discovery|{code}|{year}".encode()).hexdigest()[:24]
        canonical[key]=(code,unit["name"],year)
    prior={key:row for key,row in prior.items()
           if canonical.get(key)==(row.get("province_code"),row.get("province_name"),row.get("edition_year"))}
    # A persisted candidate cannot grant itself permission or claim a live read.
    prior={key:{**row,"publication_authorized":False,"live_search_executed":False,
                 "source_read_authorized":False,"execution_authorized":False}
           for key,row in prior.items()}
    for row in tasks:
        row.update(source_read_authorized=False,execution_authorized=False)
    prior.update({r["task_id"]:r for r in tasks})
    return {"schema_version":1,"scope_years":years,"province_codes":codes,
            "coverage_units":len(units),"cursor":(cursor+cap)%len(specs),
            "tasks":tasks,"pending":list(prior.values()),"planned_on":today.isoformat(),
            "live_search_executed":False,"publication_authorized":False}
