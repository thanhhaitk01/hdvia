"""Bounded content triage of the exact Phase 2 discovery leads.

This is a follow-on to hdvia_automation_coordinator, not a new research brain.
It reads public Wikimedia introductions, records revision/hash and official
reference links, and labels lexical relevance. No original claim is verified,
no page prose is stored, no arbitrary link is fetched, no publication occurs.
The master claim matrix is separate from the discovery artifact.
"""
from __future__ import annotations
import argparse, collections, datetime, hashlib, json, pathlib, re, time, unicodedata
from urllib.parse import urlsplit
from hdvia_automation_coordinator import build_review_queue
from public_apis import PublicProvider
from source_registry import allowed_for_auto
from source_independence_engine import SourceIndependenceEngine

PROVINCES = dict(zip("01 04 08 11 12 14 15 19 20 22 24 25 31 33 37 38 40 42 44 46 48 51 52 56 66 68 75 79 80 82 86 91 92 96".split(), "Hà Nội|Cao Bằng|Tuyên Quang|Điện Biên|Lai Châu|Sơn La|Lào Cai|Thái Nguyên|Lạng Sơn|Quảng Ninh|Bắc Ninh|Phú Thọ|Hải Phòng|Hưng Yên|Ninh Bình|Thanh Hóa|Nghệ An|Hà Tĩnh|Quảng Trị|Huế|Đà Nẵng|Quảng Ngãi|Gia Lai|Khánh Hòa|Đắk Lắk|Lâm Đồng|Đồng Nai|Hồ Chí Minh|Tây Ninh|Đồng Tháp|Vĩnh Long|An Giang|Cần Thơ|Cà Mau".split("|")))
TOPICS = dict(zip([f"{i:02}" for i in range(1,41)],"Vị trí địa lý, ranh giới|Địa hình, địa chất|Khí hậu, thời tiết|Sông ngòi, hồ, đầm phá|Núi, đèo, hang động|Biển, đảo, bán đảo|Tài nguyên thiên nhiên|Hệ sinh thái, đa dạng sinh học|Lịch sử hình thành và phát triển|Nguồn gốc tên gọi|Thời kỳ lịch sử, triều đại|Sự kiện lịch sử|Lịch sử cách mạng|Địa giới và hành chính|Danh nhân, nhân vật lịch sử|Di tích, di sản lịch sử|Con người và đời sống|Phong tục, tập quán|Lễ hội|Tôn giáo, tín ngưỡng|Đình, đền, chùa, miếu, phủ, nhà thờ|Nghệ thuật, âm nhạc, diễn xướng|Văn học, thơ ca|Truyền thuyết, giai thoại, chuyện dân gian|Làng nghề, nghề truyền thống|Ẩm thực, đặc sản|Kiến trúc, công trình|Kinh tế và phát triển|Nông nghiệp, lâm nghiệp, ngư nghiệp|Công nghiệp, thương mại, dịch vụ|Dân số và cơ cấu dân cư|Giáo dục, khoa học, công nghệ|Giao thông và cơ sở hạ tầng|Quốc phòng, an ninh, chủ quyền và biên giới|Thành tựu, định hướng phát triển|Điểm du lịch, thắng cảnh|Check-in, vui chơi, giải trí|Sản phẩm và loại hình du lịch|Nhà hàng, khách sạn, dịch vụ du lịch|Tuyến du lịch, trải nghiệm, tiềm năng".split("|")))
ANCHORS = dict(zip(TOPICS, "địa lý;giáp;ranh giới|địa hình;địa chất|khí hậu;thời tiết|sông;hồ;đầm phá|núi;đèo;hang động|biển;đảo;bán đảo|tài nguyên|hệ sinh thái;đa dạng sinh học|lịch sử;thành lập|tên gọi;địa danh|triều đại;thời kỳ|sự kiện lịch sử|lịch sử cách mạng|hành chính;địa giới;sáp nhập|danh nhân;nhân vật lịch sử|di tích;di sản|đời sống;cư dân|phong tục;tập quán|lễ hội|tôn giáo;tín ngưỡng|đình;đền;chùa;miếu;nhà thờ|nghệ thuật;âm nhạc;diễn xướng|văn học;thơ ca|truyền thuyết;giai thoại|làng nghề;nghề truyền thống|ẩm thực;đặc sản|kiến trúc;công trình|kinh tế;phát triển|nông nghiệp;lâm nghiệp;ngư nghiệp|công nghiệp;thương mại;dịch vụ|dân số;dân cư|giáo dục;khoa học;công nghệ|giao thông;hạ tầng|an toàn du lịch;an toàn du khách|thành tựu;định hướng|du lịch;thắng cảnh|vui chơi;giải trí;check-in|loại hình du lịch;sản phẩm du lịch|nhà hàng;khách sạn;dịch vụ du lịch|tuyến du lịch;trải nghiệm du lịch".split("|")))
MAX_PAGES = 1914
BATCH_SIZE = 10
MAX_SECONDS = 600

def normalize(s):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", str(s)).casefold()))

def contains(text, phrase):
    return " " + normalize(phrase) + " " in " " + normalize(text) + " "

def canonical_scope(row):
    parts = row["cell_id"].split(":")
    if len(parts)!=4 or parts[0]!="adm" or parts[2]!="topic":
        raise ValueError("bad cell identity")
    province, topic = PROVINCES.get(parts[1]), TOPICS.get(parts[3])
    if not province or not topic or row.get("province")!=province or row.get("topic")!=topic:
        raise ValueError("scope disagrees with canonical 34 x 40 matrix")
    return parts[3]

def official_links(page):
    links=set()
    for link in page.get("extlinks", []) if isinstance(page.get("extlinks"),list) else []:
        url=link.get("url",link.get("*","")) if isinstance(link,dict) else ""
        if not isinstance(url,str) or len(url)>1000:
            continue
        try:
            parsed=urlsplit(url)
            host=parsed.hostname or ""
        except ValueError:
            continue
        # These are official-looking domain leads, not authenticated evidence.
        if parsed.scheme=="https" and not parsed.username and not parsed.password and (host=="gov.vn" or host.endswith(".gov.vn")):
            links.add(url)
    return sorted(links)[:12]

def classify_page(row, topic_id, page, expected_id):
    if not isinstance(page,dict) or page.get("pageid")!=expected_id:
        return "PAGE_ID_UNRESOLVED"
    if page.get("missing") is True or page.get("invalid") is True:
        return "PAGE_MISSING"
    if page.get("ns")!=0 or "disambiguation" in (page.get("pageprops") or {}):
        return "NOT_UNAMBIGUOUS_ARTICLE"
    body=page.get("extract")
    if not isinstance(body,str) or len(body.strip())<80:
        return "INSUFFICIENT_INTRO"
    text=str(page.get("title",""))+" "+body
    if not contains(text,row["province"]):
        return "LOCALITY_NOT_IN_INTRO"
    if not any(contains(text,t) for t in ANCHORS[topic_id].split(";")):
        return "TOPIC_NOT_IN_INTRO"
    return "INTRO_SCOPE_MATCH_NEEDS_FACT_REVIEW"

def scan(report, provider, *, max_seconds=MAX_SECONDS):
    # Reuse existing validated task identity and candidate-only planner.
    queue=build_review_queue(report)
    by_id={t["cell_id"]:t for t in queue["tasks"]}
    wanted={}
    row_ids={}
    for row in report["rows"]:
        canonical_scope(row)
        ids=[]
        for lead in row["leads"]:
            pid=lead.get("pageid")
            if type(pid)!=int or pid<=0:
                raise ValueError("invalid page id")
            ids.append(pid)
            wanted.setdefault(pid, set()).add(lead["url"])
        row_ids[row["cell_id"]]=list(dict.fromkeys(ids))
    if len(wanted)>MAX_PAGES:
        raise ValueError("page cap exceeded")
    pages={}; failures=[]; calls=0; error_streak=0; stop="QUEUE_COMPLETE"
    start=time.monotonic()
    all_ids=sorted(wanted)
    for i in range(0,len(all_ids),BATCH_SIZE):
        if time.monotonic()-start>=max_seconds:
            stop="TIME_BUDGET";break
        ids=all_ids[i:i+BATCH_SIZE]
        resp=provider.get("/w/api.php",{"action":"query","format":"json","formatversion":2,"pageids":"|".join(map(str,ids)),"prop":"extracts|info|pageprops|extlinks","exintro":1,"explaintext":1,"exlimit":10,"exchars":1800,"ellimit":100,"maxlag":5,"inprop":"url"},timeout=15)
        calls+=1
        payload=resp.get("data") if isinstance(resp,dict) else None
        query=payload.get("query") if isinstance(payload,dict) else None
        returned=query.get("pages") if isinstance(query,dict) else None
        if not resp.get("ok") or not isinstance(returned,list) or payload.get("error"):
            failures.append({"pageids":ids,"reason":"PROVIDER_FAILURE"})
            error_streak+=1
            # Respect provider limits; do not attempt to bypass 403/429/maxlag.
            err=str(resp.get("error",""))+" "+str(payload.get("error","") if isinstance(payload,dict) else "")
            if error_streak>=3 or any(x in err.lower() for x in ("429","403","maxlag")):
                stop="PROVIDER_LIMIT_OR_FAILURE";break
            continue
        error_streak=0
        for page in returned:
            if isinstance(page,dict) and type(page.get("pageid")) is int and page["pageid"] in ids:
                pages[page["pageid"]]=page
    summaries={}
    for pid,page in pages.items():
        body=page.get("extract")
        body=body if isinstance(body,str) else ""
        revision=page.get("lastrevid")
        summaries[pid]={"pageid":pid,"requested_urls":sorted(wanted[pid]),"title":str(page.get("title",""))[:240],
            "revision_id":revision if type(revision) is int else None,
            "intro_chars":len(body),"intro_sha256":hashlib.sha256(body.encode("utf8")).hexdigest() if body else None,
            "official_domain_leads":official_links(page),"links_complete":False,
            "checked_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),"source_family":"wikimedia",
            "verified":False,"publication_authorized":False}
    result=[]
    for row in report["rows"]:
        cid=row["cell_id"]; topic=canonical_scope(row)
        # For the national security topic, only civil tourism safety relevance
        # may be screened. No operational/security data is extracted or saved.
        statuses=[{"pageid":pid,"status":classify_page(row,topic,pages.get(pid),pid)} for pid in row_ids[cid]]
        matches=[s["pageid"] for s in statuses if s["status"]=="INTRO_SCOPE_MATCH_NEEDS_FACT_REVIEW"]
        independence=SourceIndependenceEngine().assess([{"source":"wikipedia","source_family":"wikimedia"} for _ in matches])
        refs=sorted({u for pid in matches for u in summaries[pid]["official_domain_leads"]})
        result.append({"cell_id":cid,"task_id":by_id[cid]["task_id"],"province":row["province"],"topic":row["topic"],
            "pages":statuses,"matched_intro_pages":matches,"official_reference_leads":refs,
            "state":"INTRO_RELEVANCE_REVIEWED" if matches else "NEEDS_ALTERNATIVE_OR_FULLTEXT",
            "independent_source_families":independence["independent_source_families"],
            "original_claim_supplied":False,"verified":False,"publication_authorized":False})
    return {"mode":"SOURCE_CONTENT_TRIAGE_ONLY","planned_cells":len(result),"unique_pageids":len(wanted),
        "retrieved_pageids":len(pages),"unresolved_pageids":len(wanted)-len(pages),"api_calls":calls,"stop_reason":stop,
        "counts":dict(collections.Counter(r["state"] for r in result)),
        "official_reference_leads":len({u for r in result for u in r["official_reference_leads"]}),
        "verified_facts":0,"formal_acceptance":"LOCKED","publication_authorized":False,
        "original_claim_review_required":True,"failed_batches":failures,"rows":result,
        "page_metadata":list(summaries.values())}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--discovery-report",required=True,type=pathlib.Path)
    parser.add_argument("--output",required=True,type=pathlib.Path)
    args=parser.parse_args()
    if not allowed_for_auto("wikipedia"):
        raise SystemExit("source policy prohibits automated collection")
    report=json.loads(args.discovery_report.read_text(encoding="utf8"))
    provider=PublicProvider("wikipedia","https://vi.wikipedia.org","Wikipedia / Wikimedia Foundation")
    result=scan(report,provider)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({k:v for k,v in result.items() if k not in {"rows","page_metadata","failed_batches"}},ensure_ascii=False))
    if result["stop_reason"]!="QUEUE_COMPLETE" or result["unresolved_pageids"]:
        raise SystemExit(2)

if __name__=="__main__":
    main()
