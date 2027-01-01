"""National official intangible heritage register, structured factual review lane.

One fixed publisher register; no arbitrary URLs or copied narrative. Extract
designation metadata and conservative territorial reference hints, never
current boundaries, festival schedules, entity equivalence or publication.
"""
import hashlib
import json
import os
import re
import tempfile
import unicodedata
import urllib.robotparser
from collections import Counter
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from official_source_discovery import norm,_fetch,AGENT
from historical_province_references import GROUPS

ROOT=Path(__file__).resolve().parent
STATE=Path("data/acquisition/official_heritage_catalogue_state.json")
SOURCE="https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789"
ROBOTS="https://dsvh.gov.vn/robots.txt"
MAX_HTML=5_000_000
MAX_STATE=6_000_000
MAX_ROWS=5000
OLD={norm(name):("province-pre-2025-06-12:"+name,"adm:"+code)
     for code,_,names in GROUPS for name in names}
OLD[norm("Thừa Thiên Huế")]=OLD[norm("Huế")]
OLD[norm("Thừa Thiên - Huế")]=OLD[norm("Huế")]
OLD[norm("Bà Rịa-Vũng Tàu")]=OLD[norm("Bà Rịa - Vũng Tàu")]
CURRENT={norm(name):"adm:"+code for code,name,_ in GROUPS}
CUTOFF=date(2025,6,12)
DOMAINS={"HISTORY","CULTURE","FESTIVAL","TOURISM","GUIDE","FOOD","RELIGION","ENTITY_DISCOVERY"}
HEADERS=["stt","ten di san","quyet dinh","loai hinh","tinh/ thanh pho"]

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

class TableRows(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]
        self.row=None
        self.cell=None
        self.merged=False
    def handle_starttag(self,tag,attrs):
        if tag=="tr":
            self.row=[]
            self.merged=False
        elif tag in {"td","th"} and self.row is not None:
            self.cell=[]
            a=dict(attrs)
            if a.get("rowspan","1")!="1" or a.get("colspan","1")!="1":
                self.merged=True
        elif tag in {"br","p","div"} and self.cell is not None:
            self.cell.append(" ")
    def handle_data(self,data):
        if self.cell is not None:
            self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in {"td","th"} and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell=None
        elif tag=="tr" and self.row is not None:
            if len(self.rows)<MAX_ROWS+500:
                self.rows.append((self.row,self.merged))
            self.row=None
            self.cell=None

def _header(row):
    if len(row)!=5:
        return False
    values=[norm(x) for x in row]
    return values[:4]==HEADERS[:4] and re.sub(r"\s+","",values[4])=="tinh/thanhpho"

def _territory(value,stamp):
    # Match an explicitly labelled province, not a bare name in a commune
    # or district. Date is the designation date, not a claim about the
    # date of the publisher's territorial text.
    text=norm(value)
    matches=[]
    mapping=OLD if stamp<CUTOFF else CURRENT
    for name,scope in sorted(mapping.items(),key=lambda x:-len(x[0])):
        if re.search(r"(?:^|[\s,;])(?:tinh|tp\.?|thanh pho)\s+"+re.escape(name)+
                     r"(?=$|[\s,;.])",text):
            matches.append(scope)
    if not matches and text in mapping:
        matches.append(mapping[text])
    if stamp<CUTOFF:
        historical=sorted({m[0] for m in matches})
        current=sorted({m[1] for m in matches})
    else:
        historical=[]
        current=sorted(set(matches))
    return historical,current

def _kind(value):
    label=norm(value)
    if "le hoi" in label:
        return "FESTIVAL"
    if "nghe thu cong" in label:
        return "CRAFT"
    if "trinh dien" in label:
        return "PERFORMING_ART"
    if "tri thuc" in label:
        return "FOLK_KNOWLEDGE"
    if "tin nguong" in label or "tap quan" in label:
        return "CUSTOM"
    if "tieng noi" in label or "chu viet" in label:
        return "LANGUAGE"
    if "ngu van" in label:
        return "ORAL_LITERATURE"
    return "OTHER_CULTURAL"

def _row_quality(subject, kind, area, historical, current):
    """Check the *publisher's recorded fields*, not independent truth.

    The issuing authority is sufficient to establish what the register
    explicitly lists. No second website is required merely to recognize
    that metadata. Scope, category and current operation are distinct
    claims and cannot inherit this result.
    """
    name=norm(subject)
    # Accent folding merges "nghệ" (art) with "nghề" (craft). Only disambiguate
    # an explicit, accented art title and retain the publisher's category check.
    title_words=unicodedata.normalize("NFC",subject.casefold()).split()
    categories={_kind(part.strip()) for part in re.split(r"[;]",kind)}
    issues=[]
    if title_words[:2]==["nghệ","thuật"]:
        if "PERFORMING_ART" not in categories:
            issues.append("TITLE_CATEGORY_MISMATCH")
    elif name.startswith("nghe ") and "CRAFT" not in categories:
        issues.append("TITLE_CATEGORY_MISMATCH")
    if name.startswith("le hoi ") and "FESTIVAL" not in categories:
        issues.append("TITLE_CATEGORY_MISMATCH")
    if len(categories)>1 or "OTHER_CULTURAL" in categories:
        issues.append("CATEGORY_REVIEW_REQUIRED")
    if not current:
        issues.append("TERRITORIAL_LABEL_UNRESOLVED")
    return {"decision_metadata":"PRIMARY_REGISTER_FIELDS_CHECKED",
            "category_routing":"HOLD" if any("CATEGORY" in x for x in issues) else "CANDIDATE",
            "geographic_routing":"HOLD" if not current else "HISTORICAL_ASSOCIATION_REVIEW",
            "issues":issues,"source_claim_only":True,
            "independent_verification":False,"publication_authorized":False}


def parse(html,*,today):
    require(isinstance(html,str) and 0<len(html)<=MAX_HTML,"Page size")
    parser=TableRows()
    parser.feed(html)
    found=False
    rows=[]
    seen=set()
    skipped=0
    for cells,merged in parser.rows:
        if _header(cells):
            found=True
            continue
        if not found or not cells or not re.fullmatch(r"[1-9][0-9]{0,5}",cells[0]):
            continue
        if merged or len(cells)!=5:
            skipped+=1
            continue
        number,subject,decision,kind,area=cells
        if not 0<len(subject)<=240 or not 0<len(kind)<=160 or len(area)>4000:
            skipped+=1
            continue
        m=re.fullmatch(r"\s*([0-9]{1,6})\s*/\s*QĐ\s*-\s*BVHTTDL\s*(?:Ngày|ngày)\s*([0-9]{1,2})\s*/\s*([0-9]{1,2})\s*/\s*([0-9]{4})\s*",decision,flags=re.I)
        if m is None:
            skipped+=1
            continue
        try:
            stamp=date(int(m[4]),int(m[3]),int(m[2]))
        except ValueError:
            skipped+=1
            continue
        if not date(1990,1,1)<=stamp<=today:
            skipped+=1
            continue
        doc=m[1]+"/QĐ-BVHTTDL"
        key=hashlib.sha256(json.dumps([norm(subject),doc,stamp.isoformat(),number],ensure_ascii=False).encode()).hexdigest()[:24]
        if key in seen:
            skipped+=1
            continue
        seen.add(key)
        historical,current=_territory(area,stamp)
        rows.append({"record_id":"official-intangible:"+key,"source_url":SOURCE,
                     "source_row_label":number,"subject":subject,"designation_type":"national_intangible_heritage",
                     "decision_number":doc,"decision_date":stamp.isoformat(),
                     "research_kind":_kind(kind),"publisher_category":kind,
                     "publisher_territory":area,
                     "field_quality":_row_quality(subject,kind,area,historical,current),
                     "historical_scope_ids":historical,
                     "successor_entity_ids":current,"territorial_text_date_verified":False,
                     "scope_relation":"PUBLISHER_TERRITORIAL_LABEL_REVIEW",
                     "exact_subject_mapping_verified":False,"source_read":True,
                     "independent_verification":False,"publication_authorized":False,
                     "current_status_verified":False})
    require(found and 0<len(rows)<=MAX_ROWS,"No valid register rows")
    labels=Counter(r["source_row_label"] for r in rows)
    for r in rows:
        # The row number alone is not a unique identifier in the live register.
        if labels[r["source_row_label"]]>1:
            r["field_quality"]["issues"].append("DUPLICATE_PUBLISHER_ROW_LABEL")
        # Include the actual publisher fields in the locator; never pick
        # a different row solely because it shares a printed ordinal.
        r["source_locator"]={"row_label":r["source_row_label"],"subject":r["subject"],
                              "decision_number":r["decision_number"],"decision_date":r["decision_date"]}
    return {"records":rows,"skipped_rows":skipped,
            "primary_metadata_checked":len(rows),
            "category_hold_rows":sum(r["field_quality"]["category_routing"]=="HOLD" for r in rows),
            "duplicate_label_rows":sum(labels[r["source_row_label"]]>1 for r in rows),
            "row_count":len(rows),"historical_scope_count":len({x for r in rows for x in r["historical_scope_ids"]}),
            "successor_scope_count":len({x for r in rows for x in r["successor_entity_ids"]}),
            "unmapped_rows":sum(not r["successor_entity_ids"] for r in rows),
            "kinds":dict(Counter(r["research_kind"] for r in rows))}

def empty():
    return {"schema":1,"source_url":SOURCE,"publication_authorized":False,
            "status":"NOT_REQUESTED","records":[],"last_attempt_at":None}

@lru_cache(maxsize=4)
def _load_cached(path,mtime,size):
    require(size<=MAX_STATE,"State size")
    doc=json.loads(Path(path).read_text(encoding="utf-8"))
    require(doc.get("schema")==1 and doc.get("source_url")==SOURCE
            and doc.get("publication_authorized") is False and isinstance(doc.get("records"),list)
            and len(doc["records"])<=MAX_ROWS,"Invalid register checkpoint")
    seen=set()
    for r in doc["records"]:
        require(r.get("source_url")==SOURCE and r.get("source_read") is True
                and all(r.get(k) is False for k in ("publication_authorized","exact_subject_mapping_verified",
                         "independent_verification","current_status_verified","territorial_text_date_verified"))
                and set(r["historical_scope_ids"])<={v[0] for v in OLD.values()}
                and set(r["successor_entity_ids"])<=set(CURRENT.values())
                and r["record_id"] not in seen,"Invalid retained record")
        seen.add(r["record_id"])
    return doc

def load(root=ROOT):
    path=Path(root)/STATE
    if not path.exists():
        return empty()
    st=path.stat()
    return deepcopy(_load_cached(str(path),st.st_mtime_ns,st.st_size))

def reference_leads(entity_id,domain,root=ROOT):
    if not isinstance(entity_id,str) or domain not in DOMAINS:
        return []
    rows=load(root)["records"]
    # Never infer an individual commune/POI or current locality from a
    # historical provincial association.
    return [r for r in rows if entity_id in r["historical_scope_ids"] or entity_id in r["successor_entity_ids"]
            if domain!="FESTIVAL" or (r["research_kind"]=="FESTIVAL"
                and (r.get("field_quality") or {}).get("category_routing")!="HOLD")]

def cycle(state,*,clock,reader=_fetch):
    last=state.get("last_attempt_at")
    if last:
        previous=datetime.fromisoformat(last)
        require(previous.tzinfo is not None and previous<=clock,"Invalid checkpoint time")
        delay=timedelta(days=7 if state["status"]=="REFERENCE_REVIEW_REQUIRED" else 1)
        if clock-previous<delay:
            return state,{"state":"NOT_DUE","external_calls":0,"records_retained":len(state["records"])}
    calls=0
    updated=deepcopy(state)
    updated.update(last_attempt_at=clock.isoformat(),status="SOURCE_UNAVAILABLE_OR_HELD")
    try:
        calls+=1
        robots=reader(ROBOTS,100000)
        require(isinstance(robots,str) and "user-agent:" in robots.casefold(),"Robots unavailable")
        rp=urllib.robotparser.RobotFileParser()
        rp.parse(robots.splitlines())
        require(rp.can_fetch(AGENT,SOURCE) and not (rp.crawl_delay(AGENT) or rp.crawl_delay("*")),
                "Source policy hold")
        calls+=1
        html=reader(SOURCE,MAX_HTML)
        receipt=parse(html,today=clock.date())
        updated.update(receipt,source_sha256=hashlib.sha256(html.encode()).hexdigest(),
                       status="REFERENCE_REVIEW_REQUIRED",checked_at=clock.isoformat())
    except (OSError,ValueError,TypeError,UnicodeError) as exc:
        updated["failure_type"]=type(exc).__name__
    if updated["status"]=="REFERENCE_REVIEW_REQUIRED":
        updated.pop("failure_type",None)
    return updated,{"state":updated["status"],"external_calls":calls,"records_retained":len(updated["records"]),
                    **{k:updated[k] for k in ("row_count","skipped_rows","historical_scope_count",
                       "successor_scope_count","unmapped_rows","kinds","primary_metadata_checked",
                       "category_hold_rows","duplicate_label_rows") if k in updated}}

def save(doc,root=ROOT):
    path=Path(root)/STATE
    raw=(json.dumps(doc,ensure_ascii=False,indent=2)+"\n").encode()
    require(len(raw)<=MAX_STATE,"State size")
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        stream.write(raw)
        temp=Path(stream.name)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)

def main():
    import sys
    qa="--qa" in sys.argv
    require(os.getenv("GITHUB_ACTIONS")=="true" and os.getenv("GITHUB_REPOSITORY")=="thanhhaitk01/hdvia"
            and os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Workflow not authorized")
    if qa:
        require(os.getenv("GITHUB_EVENT_NAME")=="pull_request" and os.getenv("GITHUB_RUN_ATTEMPT")=="1",
                "Isolated PR only")
    else:
        require(os.getenv("GITHUB_REF")=="refs/heads/main"
                and os.getenv("GITHUB_EVENT_NAME") in {"schedule","workflow_dispatch"},"Release workflow only")
    state=empty() if qa else load()
    updated,report=cycle(state,clock=datetime.now(timezone.utc))
    report.update(verified=0,published=0,paid_calls=0,publication_authorized=False)
    if qa:
        # Use the same actual publisher snapshot to prioritize missing
        # provincial facets. Metadata is accepted once, but this report does
        # not equate a register category with a complete cultural answer.
        from official_authority_review import catalogue_depth_candidates
        depth=[]
        for entity_id in sorted(set(CURRENT.values())):
            for topic in ("topic:18/customs","topic:20","topic:25"):
                candidates=catalogue_depth_candidates(updated,entity_id,topic)
                depth.append({"entity_id":entity_id,"topic_id":topic,
                    "candidate_count":len(candidates),"candidates":candidates[:3],
                    "claim_verified":False,"publication_authorized":False})
        report["depth_scope_count"]=len(depth)
        report["depth_scopes_with_candidates"]=sum(r["candidate_count"]>0 for r in depth)
        report["depth_candidates_total"]=sum(r["candidate_count"] for r in depth)
        updated["depth_review_queue"]=depth
        Path("qa-results/official-heritage-catalogue.json").write_text(
            json.dumps({"report":report,"state":updated},ensure_ascii=False,indent=2),encoding="utf-8")
    elif updated!=state:
        save(updated)
    print("OFFICIAL_HERITAGE_CATALOGUE "+json.dumps(report,ensure_ascii=False))

if __name__=="__main__":
    main()
