"""HDVIA Beta 3.0 cognition: separate user purpose, requested facets and evidence.
Deterministic, local, conservative. Recognition is not fact verification.
"""
from __future__ import annotations
import re
from collections import defaultdict
from functools import lru_cache
from knowledge_recognition import normalize, taxonomy
from knowledge_layer import load_typed_claims

VERSION="3.0-cognition-1"
# Explicit query facets. Stable topic IDs connect to the approved 40-domain
# taxonomy. Sub-facets prevent a generic paragraph from satisfying a statistic,
# date, origin or other pinpoint request.
FACETS=(
 ("topic:01","Địa lý",("vị trí địa lý","địa lý","ranh giới"),"geography"),
 ("topic:02","Địa hình và địa chất",("địa hình","địa chất"),"geology"),
 ("topic:03","Khí hậu",("khí hậu",),"climate"),
 ("topic:04","Sông ngòi, hồ và đầm phá",("sông ngòi","hệ thống sông","đầm phá"),"hydrology"),
 ("topic:05","Núi, đèo, hang động",("hang động","hệ thống núi","đèo núi"),"mountains_caves"),
 ("topic:06","Biển, đảo và bán đảo",("biển đảo","hệ thống đảo"),"marine_geography"),
 ("topic:07","Tài nguyên thiên nhiên",("tài nguyên thiên nhiên","khoáng sản"),"natural_resources"),
 ("topic:08","Hệ sinh thái",("hệ sinh thái","đa dạng sinh học"),"ecology"),
 ("topic:09","Lịch sử",("lịch sử","lịch sử hình thành","quá trình hình thành"),"history"),
 ("topic:10","Nguồn gốc tên gọi",("nguồn gốc tên","tên gọi","tên gọi bắt nguồn"),"name_origin"),
 ("topic:11","Triều đại",("triều đại","thời kỳ lịch sử"),"dynasties"),
 ("topic:12","Sự kiện lịch sử",("sự kiện lịch sử","mốc lịch sử"),"historical_events"),
 ("topic:13","Lịch sử cách mạng",("lịch sử cách mạng","cách mạng","kháng chiến"),"revolution_history"),
 ("topic:14","Hành chính",("địa giới","hành chính","sáp nhập"),"administration"),
 ("topic:15","Danh nhân",("danh nhân","nhân vật lịch sử","tiểu sử","cuộc đời","sự nghiệp"),"biography"),
 ("topic:16","Di tích và di sản",("di tích","di sản lịch sử"),"heritage"),
 ("topic:17","Con người và đời sống",("con người","đời sống","người dân"),"people"),
 ("topic:18","Văn hóa",("văn hóa",),"culture"),
 ("topic:18/customs","Phong tục, tập quán",("phong tục","tập quán"),"customs"),
 ("topic:19","Lễ hội",("lễ hội","ngày hội","festival"),"festival"),
 ("topic:20","Tôn giáo, tín ngưỡng",("tôn giáo","tín ngưỡng"),"religion"),
 ("topic:21","Công trình tôn giáo",("đình đền","đền chùa","chùa miếu","những chùa","các chùa","nhà thờ"),"religious_sites"),
 ("topic:22","Nghệ thuật",("nghệ thuật","âm nhạc","diễn xướng","nhã nhạc"),"arts"),
 ("topic:23","Văn học",("văn học","thơ ca","tác phẩm"),"literature"),
 ("topic:24","Truyền thuyết và giai thoại",("truyền thuyết","giai thoại","chuyện dân gian"),"legends"),
 ("topic:25","Làng nghề",("làng nghề","nghề truyền thống"),"crafts"),
 ("topic:26","Ẩm thực",("ẩm thực","đặc sản","món ăn"),"food"),
 ("topic:26/origin","Nguồn gốc ẩm thực",("nguồn gốc ẩm thực","nguồn gốc món ăn","nguồn gốc món"),"food_origin"),
 ("topic:27","Kiến trúc",("kiến trúc","phong cách kiến trúc"),"architecture"),
 ("topic:28","Kinh tế",("kinh tế","tăng trưởng kinh tế"),"economy"),
 ("topic:29","Nông, lâm, ngư nghiệp",("nông nghiệp","lâm nghiệp","ngư nghiệp"),"agriculture"),
 ("topic:30","Công nghiệp, thương mại",("công nghiệp","thương mại"),"industry"),
 ("topic:31/population_total","Tổng dân số",("dân số","bao nhiêu người"),"population_total"),
 ("topic:31/population_density","Mật độ dân số",("mật độ dân số",),"population_density"),
 ("topic:31/ethnic_count","Số lượng dân tộc",("bao nhiêu dân tộc","số lượng dân tộc","mấy dân tộc"),"ethnic_count"),
 ("topic:31/ethnic_composition","Thành phần dân tộc",("thành phần dân tộc","những dân tộc nào","tỷ lệ dân tộc"),"ethnic_composition"),
 ("topic:31/distribution","Phân bố dân cư",("phân bố dân cư",),"population_distribution"),
 ("topic:31/urban_rural","Dân số thành thị và nông thôn",("dân số thành thị","dân số nông thôn"),"urban_rural"),
 ("topic:31/age_structure","Cơ cấu độ tuổi",("cơ cấu độ tuổi",),"age_structure"),
 ("topic:31/growth","Tỷ lệ tăng dân số",("tỷ lệ tăng dân số","tăng dân số"),"population_growth"),
 ("topic:31/labor","Nguồn lao động",("nguồn lao động",),"labor"),
 ("topic:31/migration","Di cư",("di cư",),"migration"),
 ("topic:31","Cơ cấu dân cư",("cơ cấu dân cư","dân cư","dân tộc"),"demography"),
 ("topic:32","Giáo dục, khoa học và công nghệ",("giáo dục","khoa học","công nghệ"),"education"),
 ("topic:33","Giao thông, hạ tầng",("giao thông","cơ sở hạ tầng","đô thị hóa"),"infrastructure"),
 ("topic:34","Chủ quyền, biên giới",("chủ quyền","biên giới","quốc phòng","an ninh"),"sovereignty"),
 ("topic:35","Thành tựu và định hướng",("thành tựu","định hướng phát triển"),"development"),
 ("topic:36","Điểm du lịch",("điểm du lịch","thắng cảnh","điểm tham quan"),"highlights"),
 ("topic:37","Vui chơi, giải trí",("check in","vui chơi","giải trí"),"recreation"),
 ("topic:38","Sản phẩm du lịch",("sản phẩm du lịch","loại hình du lịch"),"tourism_products"),
 ("topic:39","Dịch vụ du lịch",("nhà hàng","khách sạn","dịch vụ du lịch"),"services"),
 ("topic:40","Tuyến và trải nghiệm du lịch",("tuyến du lịch","tiềm năng du lịch","trải nghiệm"),"tourism_routes"),
 ("overview","Tổng quan",("tổng quan","giới thiệu chung","du lịch"),"overview"),
)
BY_ID={row[0]:row for row in FACETS}
# Known output requests must not be treated as subject matter.
OPERATIONAL={"WEATHER","CURRENT_STATUS","ITINERARY","ROUTE","RISK","PLAN_B","PRICE","OPENING_HOURS","ACCESSIBILITY","ENTRY","SERVICE","TOURISM_MANAGEMENT","CURRENT_EVENTS","MEDIA","KNOWLEDGE_GAP","TOURIST_PROFILE"}
TYPE_DEFAULT={"PERSON":"topic:15","FESTIVAL":"topic:19","BELIEF":"topic:20","FOOD":"topic:26","DYNASTY":"topic:11"}
NUMERIC_PREFIX="topic:31/"
EXACT_FIELDS={"topic:31","topic:26/origin","topic:10","topic:18/customs","topic:15","topic:12","topic:13","topic:34"}
def _phrase(text,term):
    q=" "+normalize(text)+" "; k=" "+normalize(term)+" "
    if k in q: return True
    # Only accept accent fallback on wholly unaccented input.
    return normalize(text)==normalize(text,fold=True) and " "+normalize(term,fold=True)+" " in q

def _facets(text):
    rows=[row[0] for row in FACETS if any(_phrase(text,k) for k in row[2])]
    if any(x.startswith(NUMERIC_PREFIX) for x in rows):
        rows=[x for x in rows if x!="topic:31"]
    if any(x in rows for x in ("topic:31/population_density","topic:31/urban_rural","topic:31/growth")):
        # "mật độ dân số" alone is not also a request for the total.
        remaining=normalize(text)
        for key in ("mật độ dân số","dân số thành thị","dân số nông thôn","tỷ lệ tăng dân số","tăng dân số"):
            remaining=remaining.replace(key," ")
        if not _phrase(remaining,"dân số") and not _phrase(remaining,"bao nhiêu người"):
            rows=[x for x in rows if x!="topic:31/population_total"]
    # Generic audience wording is not a tourism overview request when a
    # specific subject is already asked. Explicit "tổng quan" stays.
    if len(rows)>1 and not any(_phrase(text,k) for k in ("tổng quan","giới thiệu chung","và du lịch","kinh tế và du lịch")):
        rows=[x for x in rows if x!="overview"]
    return rows

def _without_names(query, recognition):
    words=normalize(query).split()
    for span in recognition.get("mention_spans",[]):
        for i in range(span["start"],min(span["end"],len(words))): words[i]=""
    return " ".join(w for w in words if w)

def plan_query(query, recognition, primary):
    """Return bounded local work units or None for existing operational routes."""
    if primary in OPERATIONAL or recognition.get("ambiguities") or recognition.get("unresolved_specific"):
        return None
    subjects=list(recognition.get("entities",[]))
    if not subjects or any(e.get("recognition_status")=="PENDING_OFFICIAL_RECONCILIATION" for e in subjects):
        return None
    masked=_without_names(query,recognition)
    # Explicit trailing exclusions are constraints, not requested topics.
    exclusion=re.search(r"\b(?:không cần|không đề cập|đừng nói|bỏ qua)\b(.+)$",masked)
    excluded=_facets(exclusion.group(1)) if exclusion else []
    if excluded: masked=masked[:exclusion.start()].strip()
    facets=[f for f in _facets(masked) if f not in excluded]
    nongeo=[e for e in subjects if not e.get("is_geographic")]
    action=recognition.get("purpose","LOOKUP")
    script=action=="GUIDE_SCRIPT" or primary=="GUIDE_SCRIPT" and _phrase(masked,"thuyết minh")
    if script: action="GUIDE_SCRIPT"
    if nongeo and action!="COMPARE":
        # A named person/food/belief may be discussed in a place; the place is
        # not a substitute for the subject itself.
        subjects=nongeo
    if nongeo and not facets:
        for e in nongeo:
            default=TYPE_DEFAULT.get(e["entity_type"])
            if default and default not in facets: facets.append(default)
    if script and not facets:
        facets=["overview","topic:09","topic:18"]
    if action=="COMPARE" and not facets:
        facets=["overview"]
    # Typed evidence is preferred even for one-domain requests. This is the
    # bridge from a published source-reviewed claim to the actual answer path.
    subject_ids={e["entity_id"] for e in subjects}
    typed_subjects={r.get("entity_id") for r in load_typed_claims()} & subject_ids
    if not facets and typed_subjects:
        facets=["overview"]
    exact=any(_phrase(masked,p) for p in ("bao nhiêu","số liệu","chính xác","năm nào","ngày nào","ai là","ai đã","nguồn gốc","thành lập năm"))
    # Specific origin and numerical subtopics need their own evidence.
    if "topic:26" in facets and _phrase(masked,"nguồn gốc") and "topic:26/origin" not in facets:
        facets.append("topic:26/origin")
    duration=re.search(r"\b(\d{1,2})\s*phút\b",normalize(query))
    # Leave ordinary one-domain legacy responses unchanged in this first
    # cognition rollout, except quantitative/precise requests and typed entities.
    if not (len(facets)>1 or script or action=="COMPARE" or nongeo or exact or excluded or typed_subjects or any(f.startswith(NUMERIC_PREFIX) for f in facets)):
        return None
    if not facets: return None
    # Distinguish separate requests ("lịch sử Huế và ẩm thực Hội An")
    # from shared requests ("lịch sử và ẩm thực Huế và Hội An").
    # Use original clauses only if every clause has an explicit subject and facet.
    from knowledge_recognition import recognize
    clauses=re.split(r"(?i)\s+và\s+|[;\n]+",str(query))
    scoped=[]
    if len(clauses)>1 and not excluded and not nongeo and action!="COMPARE":
        for clause in clauses:
            cr=recognize(clause)
            cf=_facets(_without_names(clause,cr))
            ce=[e for e in cr["entities"] if e["entity_id"] in {s["entity_id"] for s in subjects}]
            if not ce or not cf or cr["ambiguities"] or cr["unresolved_specific"]:
                scoped=[];break
            scoped.extend((e,f) for e in ce for f in cf)
    pairs=scoped or [(e,f) for e in subjects for f in facets]
    seen=set();jobs=[]
    for e,f in pairs:
        if (e["entity_id"],f) in seen: continue
        seen.add((e["entity_id"],f))
        # Do not suppress independent broad facets merely because another
        # requested facet needs a precise count or origin.
        specific=any(x.startswith(NUMERIC_PREFIX) or x.endswith("/origin") for x in facets)
        strict=(exact and not specific) or f in EXACT_FIELDS or f.startswith(NUMERIC_PREFIX)
        jobs.append({"entity":e,"facet":f,"label":BY_ID[f][1],"strict":strict})
    return {"version":VERSION,"action":action,"topics":list(dict.fromkeys(facets)),"excluded_topics":excluded,"duration_minutes":int(duration.group(1)) if duration and script else None,"jobs":jobs,"scope_mode":"CLAUSE" if scoped else "SHARED","year":next(iter(re.findall(r"\b(?:19|20)\d{2}\b",normalize(query))),None)}

def _typed_value(row, job, year):
    if row.get("entity_id")!=job["entity"]["entity_id"] or row.get("topic_id")!=job["facet"]: return ""
    if row.get("status")!="VERIFIED" or not row.get("sources"): return ""
    if not any(isinstance(p,dict) and p.get("source") for p in row.get("provenance") or []): return ""
    if row.get("valid_to"): return ""  # expired or bounded claims need temporal policy before use
    if year and str(row.get("as_of") or "")[:4]!=year: return ""
    value=row.get("value")
    if job["facet"].startswith(NUMERIC_PREFIX):
        as_of=str(row.get("as_of") or "")
        scope=str(row.get("scope") or "").strip()
        if not re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?",as_of) or not scope: return ""
        # Counts must be numbers, not prose that happens to mention a number.
        if job["facet"] in {"topic:31/population_total","topic:31/ethnic_count"}:
            if isinstance(value,bool) or not isinstance(value,int) or value<0: return ""
            unit="người" if job["facet"].endswith("population_total") else "dân tộc"
            return f"{value:,}".replace(",",".")+f" {unit} (mốc {as_of}; phạm vi: {scope})."
        return ""  # no unsupported numeric schema conversion
    return value.strip() if isinstance(value,str) and value.strip() else ""

def synthesize(plan):
    """Use explicit catalog fields or exact-ID verified claims only. Never fan out
    to unrelated place facts or claim that an incomplete response is complete."""
    claims=load_typed_claims()
    claim_index=defaultdict(list)
    for row in claims:
        claim_index[(row.get("entity_id"),row.get("topic_id"))].append(row)
    by_entity=defaultdict(list)
    evidence=[]; coverage=[]; missing=[]; fulfilled=0
    for job in plan["jobs"]:
        entity=job["entity"]; facet=job["facet"]; label=job["label"]; value=""; source=""
        eligible=claim_index[(entity["entity_id"],facet)]
        values=list(dict.fromkeys(v for row in eligible if (v:=_typed_value(row,job,plan.get("year")))))
        conflict=len(values)>1
        if len(values)==1:
            value=values[0];source="HDVIA Verified Knowledge Warehouse"
        if not value and not conflict and not job["strict"] and not plan.get("year"):
            cat=entity.get("catalog") or {}
            field=BY_ID[facet][3]
            raw=cat.get(field)
            # Only exact catalog field; no title or text-similarity fallback.
            if isinstance(raw,str) and raw.strip(): value=raw.strip()
            elif field=="highlights" and isinstance(raw,list):
                value="; ".join(x.strip() for x in raw if isinstance(x,str) and x.strip())
            if value: source="HDVIA Destination Catalog"
        state="AVAILABLE" if value else "CONFLICT" if conflict else "MISSING"
        coverage.append({"entity_id":entity["entity_id"],"subject":entity["name"],"topic_id":facet,"label":label,"status":state})
        if value:
            by_entity[entity["name"]].append((label,value))
            fulfilled+=1
            evidence.append({"entity_id":entity["entity_id"],"subject":entity["name"],"claim_key":facet,"source":source,"fact":value[:1200],"confidence":"MEDIUM"})
        else:
            missing.append((entity["name"],label+(" (dữ liệu chưa thống nhất)" if conflict else "")))
    lines=[]
    script=plan["action"]=="GUIDE_SCRIPT"
    if script:
        lines.append("Dàn ý thuyết minh theo thông tin hiện có:")
    elif plan["action"]=="COMPARE":
        lines.append("Đối chiếu theo cùng các chủ đề:")
    for name,items in by_entity.items():
        lines.append(name+":")
        lines.extend(f"• {label}: {value}" for label,value in items)
    if missing:
        if not fulfilled: lines.append("Hiện chưa có đủ thông tin đã kiểm chứng để trả lời chi tiết về đúng đối tượng.")
        for name in dict.fromkeys(n for n,_ in missing):
            labels=[label for n,label in missing if n==name]
            lines.append(f"{name} — chưa đủ thông tin về: "+", ".join(labels)+".")
    if script:
        minutes=plan.get("duration_minutes")
        # Do not pretend that an outline is a completed script.
        if minutes: lines.append(f"Đây là dàn ý, chưa phải bài thuyết minh đầy đủ {minutes} phút.")
        else: lines.append("Đây là dàn ý theo dữ kiện hiện có, chưa phải bài thuyết minh hoàn chỉnh.")
    total=len(plan["jobs"])
    return {"answer":"\n".join(lines),"confidence":"MEDIUM" if fulfilled else "LOW",
            "data_status":"VERIFIED" if fulfilled==total and total and not script else "PARTIAL" if fulfilled else "UNKNOWN",
            "knowledge_evidence":evidence,"sources":list(dict.fromkeys(x["source"] for x in evidence)),
            "cognition":{"version":VERSION,"action":plan["action"],"topics":plan["topics"],"excluded_topics":plan.get("excluded_topics",[]),"scope_mode":plan["scope_mode"],"duration_minutes":plan["duration_minutes"],"fulfilled":fulfilled,"total":total,"coverage":coverage,"complete":fulfilled==total and total>0 and not script}}
