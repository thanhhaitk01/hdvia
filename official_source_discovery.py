"""Bounded discovery of public Vietnamese institutional reference pointers.

Follow the published central-government locality directory, never an arbitrary
user/provider URL. Newly found links are held, not recursive fetch authority.
No personal contact data, article text, account access, claims or publication.
"""
import json
import os
import re
import tempfile
import unicodedata
import urllib.request
import urllib.robotparser
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from source_reference_catalog import reference_locator

ROOT=Path(__file__).resolve().parent
REL=Path("data/acquisition/official_source_discovery_state.json")
PORTAL="https://chinhphu.vn"
AGENT="HDVIA-SourceDiscovery/1.0 (+https://hdvia.vn; public link metadata)"
MAX_HTML=2_000_000
MAX_STATE=8_000_000
MAX_LINKS_PER_PROVINCE=120
REFRESH=timedelta(days=7)
RETRY=timedelta(hours=24)
DOMAINS={"HISTORY","CULTURE","GEOGRAPHY","ADMIN","PEOPLE","FOOD","RELIGION",
         "FESTIVAL","ARCHITECTURE","TOURISM","GUIDE","ECONOMY","CURRENT","SERVICE",
         "ENTITY_DISCOVERY","DESTINATION"}

def require(ok,msg):
    if not ok:
        raise ValueError(msg)

def norm(value):
    value=unicodedata.normalize("NFD",value.casefold()).replace("đ","d")
    return " ".join("".join(ch for ch in value if unicodedata.category(ch)!="Mn").split())

def seeds():
    from source_registry import national_provincial_reference_catalog
    rows=national_provincial_reference_catalog()
    require(len(rows)==34 and len({r["scope_entity_id"] for r in rows})==34
            and all(re.fullmatch(r"https://chinhphu\.vn/thong-tin-tinh-thanh\?city=[0-9]+",r["url"])
                    and r.get("discovery_preapproved") is True for r in rows),"Invalid official directory")
    return {r["scope_entity_id"]:r for r in rows}

class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors=[]
        self.headings=[]
        self.anchor=None
        self.heading=None
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            self.anchor=[dict(attrs).get("href"),[]]
        if tag in {"h1","h2","h3"}:
            self.heading=[]
    def handle_data(self,data):
        if self.anchor is not None:
            self.anchor[1].append(data)
        if self.heading is not None:
            self.heading.append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.anchor is not None:
            if len(self.anchors)<10000:
                self.anchors.append((self.anchor[0]," ".join(self.anchor[1])))
            self.anchor=None
        if tag in {"h1","h2","h3"} and self.heading is not None:
            self.headings.append(" ".join(self.heading))
            self.heading=None

def _public_locator(raw):
    parsed=reference_locator(raw)
    if parsed is None:
        return None
    locator,host,stripped=parsed
    if stripped or not host.endswith(".gov.vn"):
        return None
    if any(part in host.split(".") for part in ("mail","login","sso","auth","dichvucong","tthc","hoidap")):
        return None
    return locator,host

LABELS={"gioi thieu":"OVERVIEW","so do to chuc":"AGENCY_DIRECTORY",
        "tin tuc – su kien":"NEWS_EVENTS","tin tuc - su kien":"NEWS_EVENTS",
        "van ban quy pham phap luat":"LEGAL_DOCUMENTS",
        "van ban chi dao dieu hanh":"LEGAL_DOCUMENTS",
        "thong tin ve chuong trinh nghien cuu, de tai khoa hoc":"RESEARCH",
        "du khach":"TOURISM","hoat dong cua cac so, nganh va dia phuong":"AGENCY_DIRECTORY",
        "van hoa":"CULTURE","lich su":"HISTORY","du lich":"TOURISM",
        "thu vien":"LIBRARY","bao tang":"MUSEUM","luu tru":"ARCHIVE",
        "chien luoc, dinh huong, quy hoach, ke hoach phat trien":"DEVELOPMENT"}

def parse_directory(html,seed):
    require(isinstance(html,str) and 0<len(html)<=MAX_HTML,"Invalid public page")
    parser=Links()
    parser.feed(html)
    short=norm(seed["province_name"])
    require(any(norm(h) in {short,"tinh "+short,"thanh pho "+short,"tp "+short}
                for h in parser.headings),"Directory subject not confirmed")
    # Find the root portal from an explicitly displayed website link.
    roots=set()
    for raw,label in parser.anchors:
        parsed=_public_locator(raw)
        if parsed and urlsplit(parsed[0]).path=="/":
            shown=norm(label).strip("/")
            if shown in {"http://"+parsed[1],"https://"+parsed[1],parsed[1]}:
                roots.add(parsed[1])
    # Multiple advertised portals are ambiguous, not a licence to broaden scope.
    require(len(roots)==1,"Directory portal root ambiguous")
    root=next(iter(roots))
    base=root.removeprefix("www.")
    out={}
    for raw,label in parser.anchors:
        parsed=_public_locator(raw)
        if not parsed:
            continue
        locator,host=parsed
        if host not in {base,root} and not host.endswith("."+base):
            continue
        category=LABELS.get(norm(label))
        if urlsplit(locator).path=="/" and host==root:
            category="LOCAL_PORTAL"
        if not category:
            continue
        out[locator]={"locator":locator,"host":host,"category":category,
                      "scope_entity_id":seed["scope_entity_id"],"directory_url":seed["url"],
                      "status":"REFERENCE_ONLY_REVIEW_REQUIRED","read_authorized":False,
                      "automatic_collection":False,"claim_verified":False,
                      "publication_authorized":False}
    require(0<len(out)<=MAX_LINKS_PER_PROVINCE,"No scoped public links or limit")
    return sorted(out.values(),key=lambda r:r["locator"])

def empty():
    return {"schema":1,"publication_authorized":False,"provinces":{}}

def _clock(value):
    t=datetime.fromisoformat(value)
    require(t.tzinfo is not None,"Missing timezone")
    return t

def load(root=ROOT):
    path=Path(root)/REL
    if not path.exists():
        return empty()
    with path.open("rb") as stream:
        raw=stream.read(MAX_STATE+1)
    require(len(raw)<=MAX_STATE,"Discovery state size")
    doc=json.loads(raw)
    catalog=seeds()
    require(doc.get("schema")==1 and doc.get("publication_authorized") is False
            and isinstance(doc.get("provinces"),dict) and set(doc["provinces"])<=set(catalog),"Invalid state")
    for eid,row in doc["provinces"].items():
        require(row.get("directory_url")==catalog[eid]["url"]
                and row.get("status") in {"REFERENCE_REVIEW_REQUIRED","SOURCE_UNAVAILABLE_OR_HELD"}
                and isinstance(row.get("links"),list) and len(row["links"])<=MAX_LINKS_PER_PROVINCE,
                "Invalid province receipt")
        _clock(row["last_attempt_at"])
        seen=set()
        for ref in row["links"]:
            parsed=_public_locator(ref.get("locator"))
            require(parsed is not None and parsed==(ref["locator"],ref.get("host"))
                    and ref["locator"] not in seen and ref.get("scope_entity_id")==eid
                    and ref.get("directory_url")==catalog[eid]["url"]
                    and ref.get("category") in set(LABELS.values())|{"LOCAL_PORTAL"}
                    and all(ref.get(k) is False for k in ("read_authorized","automatic_collection",
                                                         "claim_verified","publication_authorized")),
                    "Invalid retained source")
            seen.add(ref["locator"])
    return doc

def reference_leads(entity_id,domain,root=ROOT):
    if domain not in DOMAINS or not isinstance(entity_id,str) or not entity_id.startswith("adm:"):
        return []
    from copy import deepcopy
    return deepcopy(load(root)["provinces"].get(entity_id,{}).get("links",[]))

# Compatibility for the existing media acquisition entry point.
ALLOWED_DOMAINS = (
    "dt.gov.vn", "vietnamtourism.gov.vn", "nentangso.vietnamtourism.gov.vn",
    "danang.gov.vn", "hoian.gov.vn", "hue.gov.vn", "quangngai.gov.vn",
)


def _allowed(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS)


def _og_image(html: str) -> str:
    for pattern in (
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image',
    ):
        m = re.search(pattern, html, flags=re.I)
        if m:
            return m.group(1).strip()
    return ""



def discover_official_sources(name, limit=5):
    """Return public source candidates without requiring a paid search account.

    Free directory metadata is usable for exact provincial names, not a
    particular landmark's image or a verified claim. The legacy CSE path
    remains opt-in and never runs simply because credentials are present.
    """
    if not isinstance(name,str) or not name.strip() or len(name)>160:
        return []
    if type(limit) is not int or limit<=0:
        return []
    limit=min(limit,10)
    normalized=norm(name)
    matches=[seed for seed in seeds().values()
             if normalized in {norm(seed["province_name"]),
                               "tinh "+norm(seed["province_name"]),
                               "thanh pho "+norm(seed["province_name"])}]
    result=[]
    if len(matches)==1:
        seed=matches[0]
        # Reuse the existing stored discovery state; do not fetch a page
        # again for each image request.
        candidates=reference_leads(seed["scope_entity_id"],"TOURISM")
        for ref in candidates:
            result.append({"source":"official_source","url":ref["locator"],
                           "title":seed["province_name"],"snippet":"",
                           "image_url":"","source_domain":ref["host"],
                           "scope_entity_id":seed["scope_entity_id"],
                           "verified":False,"publication_authorized":False})
        if not result:
            result.append({"source":"official_source","url":seed["url"],
                           "title":seed["province_name"],"snippet":"",
                           "image_url":"","source_domain":"chinhphu.vn",
                           "scope_entity_id":seed["scope_entity_id"],
                           "verified":False,"publication_authorized":False})
    if len(result)>=limit or os.getenv("HDVIA_ENABLE_GOOGLE_CSE","0")!="1":
        return result[:limit]
    if not os.getenv("GOOGLE_CSE_API_KEY") or not os.getenv("GOOGLE_CSE_CX"):
        return result[:limit]
    from data_acquisition import google_cse_search
    # Search metadata only. A discovered page is not a grant to read or
    # reuse its image; leave image_url empty until source access/rights
    # and exact visual identity have been reviewed.
    seen={r["url"] for r in result}
    for row in google_cse_search(f'"{name}" (du lịch OR điểm đến OR di tích)',num=limit-len(result)):
        url=row.get("url","")
        parsed=reference_locator(url)
        if parsed is None or parsed[2] or not _allowed(parsed[0]) or parsed[0] in seen:
            continue
        locator,host,_=parsed
        seen.add(locator)
        result.append({"source":"official_source","url":locator,
                       "title":str(row.get("title",""))[:160],"snippet":"",
                       "image_url":"","source_domain":host,"verified":False,
                       "publication_authorized":False})
        if len(result)>=limit:
            break
    return result[:limit]

def _fetch(url,limit):
    from public_apis import NoRedirectPublicAPI
    req=urllib.request.Request(url,headers={"User-Agent":AGENT,"Accept":"text/html,text/plain"})
    with urllib.request.build_opener(NoRedirectPublicAPI()).open(req,timeout=12) as response:
        require(response.status==200 and response.geturl()==url,"Unexpected response")
        raw=response.read(limit+1)
        require(len(raw)<=limit,"Response limit")
        return raw.decode(response.headers.get_content_charset() or "utf-8")

def cycle(state,*,clock,reader=_fetch):
    catalog=seeds()
    eligible=[]
    for eid,seed in catalog.items():
        prior=state["provinces"].get(eid)
        if prior is None:
            eligible.append((datetime.min.replace(tzinfo=timezone.utc),eid))
            continue
        last=_clock(prior["last_attempt_at"])
        require(last<=clock,"Future checkpoint")
        delay=REFRESH if prior["status"]=="REFERENCE_REVIEW_REQUIRED" else RETRY
        if clock-last>=delay:
            eligible.append((last,eid))
    if not eligible:
        return state,{"state":"NO_DUE_DIRECTORY","external_calls":0}
    eid=min(eligible)[1]
    seed=catalog[eid]
    calls=0
    from copy import deepcopy
    updated=deepcopy(state)
    previous=updated["provinces"].get(eid,{})
    links=previous.get("links",[])
    status="SOURCE_UNAVAILABLE_OR_HELD"
    try:
        calls+=1
        robots=reader(PORTAL+"/robots.txt",100000)
        require(isinstance(robots,str) and "user-agent:" in robots.casefold(),"Robots policy unavailable")
        policy=urllib.robotparser.RobotFileParser()
        policy.parse(robots.splitlines())
        require(policy.can_fetch(AGENT,seed["url"]),"Robots policy disallows directory")
        delay=policy.crawl_delay(AGENT) or policy.crawl_delay("*")
        require(delay is None or delay==0,"Crawl delay requires review")
        calls+=1
        links=parse_directory(reader(seed["url"],MAX_HTML),seed)
        status="REFERENCE_REVIEW_REQUIRED"
    except (OSError,ValueError,TypeError,UnicodeError):
        pass
    updated["provinces"][eid]={"directory_url":seed["url"],"last_attempt_at":clock.isoformat(),
        "status":status,"links":links}
    return updated,{"state":status,"entity_id":eid,"external_calls":calls,
                    "new_reference_count":len({r["locator"] for r in links}-
                                              {r["locator"] for r in previous.get("links",[])})}

def save(doc,root=ROOT):
    path=Path(root)/REL
    raw=(json.dumps(doc,ensure_ascii=False,indent=2)+"\n").encode()
    require(len(raw)<=MAX_STATE,"State too large")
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
    require(os.getenv("GITHUB_ACTIONS")=="true" and os.getenv("GITHUB_REPOSITORY")=="thanhhaitk01/hdvia",
            "Workflow execution required")
    require(os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Automation stopped")
    qa="--qa" in sys.argv
    from tempfile import TemporaryDirectory
    from provider_budget import provider_budget
    if qa:
        require(os.getenv("GITHUB_EVENT_NAME")=="pull_request" and os.getenv("GITHUB_RUN_ATTEMPT")=="1",
                "Isolated PR only")
        root=None
        state=empty()
    else:
        require(os.getenv("GITHUB_REF")=="refs/heads/main"
                and os.getenv("GITHUB_EVENT_NAME") in {"schedule","workflow_dispatch"},
                "Scheduled release workflow only")
        root=ROOT
        state=load(root)
    with provider_budget(30):
        updated,report=cycle(state,clock=datetime.now(timezone.utc))
    report.update(provinces_attempted=len(updated["provinces"]),
        references=sum(len(r["links"]) for r in updated["provinces"].values()),
        verified=0,published=0,paid_calls=0,publication_authorized=False)
    if qa:
        path=Path("qa-results/official-source-discovery.json")
        path.write_text(json.dumps({"report":report,"state":updated},ensure_ascii=False,indent=2),encoding="utf-8")
    elif updated!=state:
        save(updated,root)
    print("OFFICIAL_SOURCE_DISCOVERY "+json.dumps(report,ensure_ascii=False))

if __name__=="__main__":
    main()
