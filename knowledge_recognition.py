"""HDVIA 3.0 recognition foundation. Name identity is NOT fact verification.
Read-only, deterministic local index; no external requests or publication.
"""
from __future__ import annotations
import os
import json, re, unicodedata, hashlib
from pathlib import Path
from functools import lru_cache
from collections import defaultdict
from copy import deepcopy
from coverage_registry import LINH_UNG_NAMES, RECOGNIZED_PLACES
from province_data import PROVINCES_CURRENT

ROOT=Path(__file__).resolve().parent
NON_GEOGRAPHIC={"PERSON","FESTIVAL","BELIEF","FOOD","DYNASTY","HISTORIC_EVENT","ARCHAEOLOGICAL_CULTURE"}
VERSION="3.0-recognition-foundation-1"

def normalize(value, *, fold=False):
    s=unicodedata.normalize("NFC",str(value or "")).casefold()
    if fold:
        s="".join(c for c in unicodedata.normalize("NFD",s) if unicodedata.category(c)!="Mn").replace("đ","d")
    return " ".join(re.findall(r"[^\W_]+",s,flags=re.UNICODE))

def _type(name,kind):
    n=normalize(name)
    if kind!="landmark": return "DESTINATION"
    for prefix,typ in (("chùa","PAGODA"),("đình","COMMUNAL_HOUSE"),("đền","TEMPLE"),("miếu","SHRINE"),("văn miếu","SHRINE"),("nhà thờ","CHURCH"),("sông","RIVER"),("vịnh","BAY"),("đảo","ISLAND"),("bán đảo","PENINSULA"),("hang","CAVE"),("động","CAVE"),("lăng","HISTORIC_SITE"),("dinh","HISTORIC_SITE"),("đại nội","HISTORIC_SITE"),("phố cổ","HERITAGE_SITE")):
        if n==prefix or n.startswith(prefix+" "): return typ
    return "LANDMARK"

@lru_cache(maxsize=1)
def taxonomy():
    return json.loads((ROOT/"data/knowledge_taxonomy_v3.json").read_text(encoding="utf-8"))["topics"]

@lru_cache(maxsize=1)
def deep_facets():
    """Static expanded taxonomy, preserving all parent and legacy facet IDs."""
    path=ROOT/"data/knowledge_deep_facets_v1.json"
    return tuple(json.loads(path.read_text(encoding="utf-8"))["facets"])


@lru_cache(maxsize=512)
def _keyword_forms(keyword):
    return " "+normalize(keyword)+" "," "+normalize(keyword,fold=True)+" "


def _food_chua_positions(text, matches):
    """Mark only adjacent, accented food expressions, never a bare 'chua'."""
    if "chua" not in text:
        return set()
    hits = set()
    for i, word in enumerate(matches):
        if not i or word[0] != "chua" or matches[i - 1][0] not in {"sữa", "đồ"}:
            continue
        if not re.fullmatch(r"[ \t\u00a0]+", text[matches[i - 1].end():word.start()]):
            continue
        # In "bản đồ chua ..." and "tín đồ chua ...", a site may follow.
        if matches[i - 1][0] == "đồ" and i > 1:
            before = matches[i - 2]
            boundary = text[before.end():matches[i - 1].start()]
            if (not re.search(r"[,;:.!?]", boundary)
                    and before[0] not in {"món", "ăn", "kèm", "với", "thêm", "có", "phần", "làm", "khác"}):
                continue
        hits.add(i)
    return hits


def classify_topics(query):
    text = unicodedata.normalize("NFC", str(query or "")).casefold()
    return _classify_topics(query, _food_chua_positions(text, list(_NAME_WORD.finditer(text))))


def _classify_topics(query, food_chua):
    words = normalize(query).split()
    for pos in food_chua:
        words[pos] = "zzfoodboundaryzz"
    q = " " + " ".join(words) + " "
    # An unaccented keyword may match genuinely unaccented input, but
    # never fold an already accented word into a different Vietnamese word.
    topics = [t["id"] for t in taxonomy()
              if any(exact in q or folded in q
                     for exact,folded in map(_keyword_forms,t["keywords"]))]
    if food_chua and "topic:26" not in topics:
        topics.append("topic:26")
    if "topic:03" not in topics and is_seasonal_travel_query(query):
        topics.append("topic:03")
    return topics

def is_seasonal_travel_query(query):
    # Recommendation timing is a seasonal-travel topic, not a live forecast.
    # Match explicit travel intent, allow a bounded destination span and do
    # not interpret opening hours or a specific day as a climate season.
    # Preserve the existing accent distinction rather than folding every query.
    folded = normalize(query, fold=True)
    accented = normalize(query)
    plain = accented == folded
    if plain:
        seasonal = r"\b(?:nen tham quan(?: \w+){0,10} vao thoi diem nao|thang nao nen di du lich|mua nao nen di du lich)\b"
        excluded = r"\b(?:trong ngay|gio nao|may gio|mo cua|dong cua|hom nay|ngay mai|ngay kia|tuan nay|tuan toi|hien tai|du bao)\b"
    else:
        seasonal = r"\b(?:nên tham quan(?: \w+){0,10} vào thời điểm nào|tháng nào nên đi du lịch|mùa nào nên đi du lịch)\b"
        excluded = r"\b(?:trong ngày|giờ nào|mấy giờ|mở cửa|đóng cửa|hôm nay|ngày mai|ngày kia|tuần này|tuần tới|hiện tại|dự báo)\b"
    return bool(re.search(seasonal, accented) and not re.search(excluded, accented))


def _id(prefix,*parts):
    return prefix+":"+hashlib.sha256("|".join(normalize(p) for p in parts).encode()).hexdigest()[:20]

def _add(index,alias,row):
    for folded in (False,True):
        key=normalize(alias,fold=folded)
        if key:
            index[folded][key].setdefault(row["entity_id"],row)

def _commune_reference_rows():
    """Name-only reference, never a publication or inferred parent fact.

    An empty clean catalog is a valid startup state. Malformed or duplicate
    rows cannot become recognition candidates. No fallback to Git history.
    """
    path=ROOT/"data/warehouse/commune_catalog_2026.json"
    if not path.exists():
        return []
    payload=json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(payload,dict) or not isinstance(payload.get("units"),list)
            or type(payload.get("count")) is not int
            or payload["count"]!=len(payload["units"])):
        raise ValueError("Invalid commune reference inventory")
    parents={str(p["code"]):p["name"] for p in PROVINCES_CURRENT}
    seen=set()
    rows=[]
    for row in payload["units"]:
        if (not isinstance(row,dict)
                or set(row)!={"code","name","type","province_code","province_name"}
                or not all(isinstance(row[key],str) and row[key].strip() for key in row)
                or not re.fullmatch(r"[0-9]{5}",row["code"])
                or row["code"] in seen
                or row["type"].casefold() not in {"xã","phường","đặc khu"}
                or parents.get(row["province_code"])!=row["province_name"]):
            raise ValueError("Invalid commune reference identity")
        seen.add(row["code"])
        rows.append(row)
    return rows


def _recognition_seed_rows():
    """Accept only explicit, uniquely identified recognition-only rows.

    Missing input means empty recognition inventory, not permission to
    resurrect a historical seed. Bad input must not become a search alias.
    """
    path=ROOT/"data/recognition_seed_v3.json"
    if not path.exists():
        return []
    payload=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload,dict) or not isinstance(payload.get("entities"),list):
        raise ValueError("Invalid recognition seed inventory")
    def nonempty(value):
        return isinstance(value,str) and bool(value.strip())
    def string_list(value):
        return isinstance(value,list) and all(nonempty(x) for x in value)
    seen=set()
    bindings=set()
    rows=[]
    for row in payload["entities"]:
        if (not isinstance(row,dict)
                or not all(nonempty(row.get(k)) for k in ("id","name","type"))
                or row.get("status")!="RECOGNITION_ONLY"
                or not string_list(row.get("aliases"))
                or not string_list(row.get("topics"))
                or row["id"] in seen
                or not normalize(row["name"])
                or any(not normalize(a) for a in row["aliases"])):
            raise ValueError("Invalid recognition seed identity")
        seen.add(row["id"])
        if "context_binding" in row:
            binding=row["context_binding"]
            if (not isinstance(binding,dict)
                    or set(binding)!={"legacy_name","legacy_province"}
                    or not all(nonempty(v) and normalize(v) for v in binding.values())):
                raise ValueError("Invalid recognition context binding")
            key=(normalize(binding["legacy_name"]),normalize(binding["legacy_province"]))
            if key in bindings:
                raise ValueError("Duplicate recognition context binding")
            bindings.add(key)
        rows.append(row)
    return rows


def _search_identity_decisions():
    """Search-only alias decisions are optional, never publishing authority."""
    path=ROOT/"data/warehouse/poi_identity_review_2026-12-06.json"
    if not path.exists():
        return []
    payload=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload,dict) or not isinstance(payload.get("decisions"),list):
        raise ValueError("Invalid search identity inventory")
    rows=[]
    for decision in payload["decisions"]:
        if not isinstance(decision,dict) or not isinstance(decision.get("relation"),str):
            raise ValueError("Invalid search identity decision")
        if decision["relation"]!="SAME_ENTITY_CONFIRMED_FOR_SEARCH":
            continue
        name=decision.get("canonical_name")
        aliases=decision.get("aliases",[])
        if (not isinstance(name,str) or not normalize(name)
                or not isinstance(aliases,list)
                or any(not isinstance(a,str) or not normalize(a) for a in aliases)):
            raise ValueError("Invalid search identity decision")
        rows.append(decision)
    return rows


def _reference_revision():
    """Track the actual local recognition inputs, including absent files.

    A replaced or withdrawn reference must not remain visible through a
    process-local warm index. Stat metadata is a cache invalidation token,
    not evidence of source validity.
    """
    inputs=("data/recognition_seed_v3.json",
            "data/warehouse/commune_catalog_2026.json",
            "data/warehouse/poi_identity_review_2026-12-06.json")
    revision=[]
    for relative in inputs:
        path=os.path.join(os.fspath(ROOT),relative)
        try:
            st=os.stat(path)
            token=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        except FileNotFoundError:
            token=None
        revision.append((path,token))
    return tuple(revision)


def build_index():
    # Recheck the file revisions after construction and never return a
    # cache entry for an observed superseded reference snapshot.
    for _ in range(2):
        revision=_reference_revision()
        result=_build_index_revision(revision)
        if revision==_reference_revision():
            return result
    raise RuntimeError("Recognition references changed during index construction")


@lru_cache(maxsize=1)
def _build_index_revision(revision):
    index={False:defaultdict(dict),True:defaultdict(dict)}
    # Preserve existing catalog/coverage IDs and parent references, not name-only
    # merges across different administrative contexts.
    seeds=_recognition_seed_rows()
    province_names={normalize(p["name"]) for p in PROVINCES_CURRENT}
    bindings={(normalize(e["context_binding"]["legacy_name"]),normalize(e["context_binding"]["legacy_province"])):e for e in seeds if e.get("context_binding")}
    bound=set()
    for alias,old in RECOGNIZED_PLACES.items():
        name=old["name"]
        # Full official administrative names must map to admin IDs only.
        if normalize(alias) in province_names: continue
        typ=_type(name,old.get("kind"))
        binding=bindings.get((normalize(name),normalize(old.get("admin_unit") or old.get("province"))))
        if binding: typ=binding["type"]
        catalog=old.get("catalog") or {}
        eid=("dst:"+catalog["slug"]) if catalog.get("slug") else _id("rec",typ,name,old.get("admin_unit") or old.get("province"),old.get("parent_destination"))
        row={**old,"entity_id":eid,"entity_type":typ,"recognition_status":"CATALOG" if catalog else "NAME_REFERENCE","is_geographic":True}
        if binding:
            row.update(entity_id=binding["id"],topics=binding["topics"])
            bound.add(binding["id"])
            for a in [binding["name"],*binding["aliases"]]: _add(index,a,row)
        _add(index,alias,row)
        # Explicit contextual alias for named landmarks, e.g. Đại Nội Huế.
        if typ!="DESTINATION" and old.get("parent_destination"):
            parent=old["parent_destination"]
            if normalize(parent) not in normalize(name):
                _add(index,name+" "+parent,row)
    # Distinct administrative entity IDs. Full administrative names are indexed;
    # bare province names retain legacy destination semantics.
    for p in PROVINCES_CURRENT:
        row={"entity_id":"adm:"+str(p["code"]),"name":p["name"],"entity_type":"PROVINCE","kind":"administrative","province":p["name"],"admin_unit":p["name"],"admin_type":p["type"],"region":p.get("region"),"recognition_status":"ADMIN_REFERENCE","is_geographic":True}
        # A catalog can explicitly register a full official name as its own
        # alias. Preserve that tourism profile without assigning its ID to the
        # administrative unit or borrowing a catalog from a subordinate city.
        catalog_alias = RECOGNIZED_PLACES.get(normalize(p["name"])) or {}
        if catalog_alias.get("catalog") and catalog_alias.get("admin_unit") == p["name"]:
            row["catalog"] = catalog_alias["catalog"]
        _add(index,p["name"],row)
    units=_commune_reference_rows()
    for u in units:
        row={"entity_id":"adm-commune:"+str(u["code"]),"name":u["name"],"entity_type":"COMMUNE","kind":"administrative","province":u["province_name"],"admin_unit":u["province_name"],"province_code":str(u["province_code"]),"recognition_status":"PENDING_OFFICIAL_RECONCILIATION","is_geographic":True}
        _add(index,u["name"],row)
    for item in seeds:
        if item["id"] in bound: continue
        typ=item["type"]; geo=typ not in NON_GEOGRAPHIC
        row={"entity_id":item["id"],"name":item["name"],"entity_type":typ,"kind":"landmark" if geo else "non_geographic","is_geographic":geo,"recognition_status":"NAME_REFERENCE","topics":item["topics"],"province":"","region":""}
        for alias in [item["name"],*item["aliases"]]:
            _add(index,alias,row)
    # Apply existing explicit search-only identity decisions, without publishing
    # candidates or treating their evidence as verified knowledge.
    for decision in _search_identity_decisions():
        matches=list(index[False].get(normalize(decision["canonical_name"]),{}).values())
        if len(matches)!=1: continue
        row=matches[0]
        for alias in decision.get("aliases",[]):
            # This name also refers to the managing organization; the site alone
            # must not win without context.
            if alias=="Hội trường Thống Nhất": continue
            _add(index,alias,row)
    # The reviewed Sơn Trà administrative/geographic distinction must be visible
    # to search even when the user omits the qualifying noun.
    for full in ("Phường Sơn Trà","Bán đảo Sơn Trà"):
        for row in index[False].get(normalize(full),{}).values():
            _add(index,"Sơn Trà",row)
    for full in LINH_UNG_NAMES:
        for row in index[False].get(normalize(full),{}).values():
            for alias in ("Linh Ứng", "Chùa Linh Ứng"):
                _add(index,alias,row)
    # First-token index; bounded span walk, exact matches before accent folding.
    starts={}
    for folded,rows in index.items():
        groups=defaultdict(list)
        for key in rows:
            parts=tuple(key.split());groups[parts[0]].append(parts)
        starts[folded]={k:sorted(v,key=len,reverse=True) for k,v in groups.items()}
    return index,starts

# Preserve the existing cache-control interface for callers and QA.
build_index.cache_clear=_build_index_revision.cache_clear
build_index.cache_info=_build_index_revision.cache_info
build_index.cache_parameters=_build_index_revision.cache_parameters

def facet_terms(row):
    """Also recognize an explicit multiword catalog title on an enabled route."""
    terms = tuple(row["keywords"])
    label = row["label"]
    if row["routing"] == "EXACT_NEW" and len(label.split()) >= 3 and label not in terms:
        return terms + (label,)
    return terms


@lru_cache(maxsize=1)
def _enabled_facet_terms():
    return tuple((row["parent_topic_id"], tuple(map(_keyword_forms, facet_terms(row))))
                 for row in deep_facets() if row["routing"] == "EXACT_NEW")


_NAME_WORD = re.compile(r"[^\W_]+")
_PROVINCE_SCOPE = r"(?:ph[ạa]m\s+vi(?:\s+(?:to[àa]n|c[ấa]p))?|to[àa]n|c[ấa]p)\s+t[ỉi]nh"
_PROVINCE_SCOPE_FRAME = rf"(?:(?:ch[ỉi]\s+)?x[ée]t\s+)?(?:(?:[ởo]|tr[êe]n)\s+)?{_PROVINCE_SCOPE}"
_PROVINCE_SCOPE_SUFFIX = re.compile(
    rf"\s*(?:\(\s*{_PROVINCE_SCOPE_FRAME}\s*\)|"
    rf",\s*{_PROVINCE_SCOPE_FRAME}(?=\s*(?:l[àa]\b|[,.;!?]|$)))")
_LOCAL_LEVEL_PREFIXES = ("diem den", "thanh pho", "thi xa", "thi tran", "huyen", "phuong", "xa")


def _same_name_province(index, rows, prior_words):
    if len(rows) != 1 or rows[0].get("entity_type") != "DESTINATION":
        return None
    if any(prior_words == prefix or prior_words.endswith(" " + prefix) for prefix in _LOCAL_LEVEL_PREFIXES):
        return None
    destination = rows[0]
    unit = normalize(destination.get("admin_unit"))
    name = normalize(destination.get("name"))
    # Centrally governed cities are province-level units as well. Only an
    # exact same-name administrative reference can replace a tourism identity;
    # a subordinate destination such as Hội An cannot borrow its parent ID.
    city_unit = "thành phố " + (name[3:] if name.startswith("tp ") else name)
    if unit not in ("tỉnh " + name, city_unit):
        return None
    provinces = [row for row in index[False].get(unit, {}).values() if row["entity_type"] == "PROVINCE"]
    return provinces[0] if len(provinces) == 1 else None


_VILLAGE_DESCRIPTION = (
    r"(?:nổi (?:tiếng|bật)|tiêu biểu|được yêu thích|đẹp|lâu đời|truyền thống|"
    r"(?:đáng|nên) (?:ghé(?: thăm)?|thăm|đi|đến|tham quan))"
)
_VILLAGE_DESCRIPTION_PLAIN = "".join(
    c for c in unicodedata.normalize("NFD", _VILLAGE_DESCRIPTION.replace("đ", "d"))
    if unicodedata.category(c) != "Mn"
)


def fishing_village_request(question, place):
    """A closed category question. Preserve its own qualifiers for evidence lookup."""
    if not place or len(question) > 180:
        return None
    text = normalize(question)
    plain = text == normalize(text, fold=True)
    locality = re.escape(normalize(place, fold=plain))
    description = _VILLAGE_DESCRIPTION_PLAIN if plain else _VILLAGE_DESCRIPTION
    prefix = r"(?:(?:xin |nho )?goi y )?" if plain else r"(?:(?:xin |nhờ )?gợi ý )?"
    noun = (r"(?:(?:cac|nhung|mot so) )?lang chai(?: nao)?" if plain else
            r"(?:(?:các|những|một số) )?làng chài(?: nào)?")
    category = rf"{noun}(?: {description})?"
    where = rf"(?:o|tai) {locality}" if plain else rf"(?:ở|tại) {locality}"
    has = "co" if plain else "có"
    if re.fullmatch(rf"(?:{prefix}{category} {where}|{where} {has} {category})", text):
        return text
    return None


def _fishing_village_name_missing(words, end, spans):
    """Do not fold Cửa into của or Thọ into thờ in a possible site name."""
    if end >= len(words) or any(a == end for a, _ in spans):
        return False
    if words[end] == "cua":
        return not any(a == end + 1 for a, _ in spans)
    suffix = " ".join(words[end:end+5])
    if re.match(rf"(?:{_VILLAGE_DESCRIPTION}|{_VILLAGE_DESCRIPTION_PLAIN})(?:$| (?:ở|o|tại|tai|của|cua)\b)", suffix):
        return False
    if words[end] in {"nào","nao","gì","gi","có","co","và","va","hay","ở","o","tại","tai",
                      "trong","của","ven","gần","gan","trên","tren","là","la","thuộc","thuoc",
                      "dưới","duoi","quanh","đẹp","dep","cổ","gắn"}:
        return False
    return " ".join(words[end:end+2]) not in {
        "truyền thống","truyen thong","địa phương","dia phuong","du lịch","du lich",
        "tiêu biểu","tieu bieu","lâu đời","lau doi","nổi tiếng","noi tieng","việt nam","viet nam",
    }


_PAINT_SURFACE = re.compile(
    r"(?:hai|ba|bon|nhung|cac|lop|gam|tong|[2-9])[ \t\u00a0]+mau[ \t\u00a0]+son"
    r"[ \t\u00a0]+tren[ \t\u00a0]+(?:cau(?!\s+truyen\s+hinh\b)|tuong|mai|cua|cot|cong|thap|thuyen|tau)\b")


def recognize(query):
    index,starts=build_index()
    text = unicodedata.normalize("NFC", str(query or "")).casefold()
    word_matches = list(_NAME_WORD.finditer(text))
    words = [match[0] for match in word_matches]
    folded_words=normalize(query,fold=True).split()
    mentions=[]; ambiguous=[]; spans=[]; mention_spans=[]; seen=set(); i=0
    unresolved_geographic = []
    archipelago_qualifiers = (["quần", "đảo"], ["quan", "dao"], ["cụm", "đảo"], ["cum", "dao"])
    while i<len(words):
        # In "địa lý Sơn La" the topic and the province overlap with
        # the island name Lý Sơn. Preserve "địa lý Lý Sơn" and "đảo Lý Sơn".
        if i and folded_words[i-1:i+3] in (["dia","ly","son","la"], ["dia","li","son","la"]) and words[i+1:i+3] in (["sơn","la"], ["son","la"]):
            i += 1
            continue
        candidates=[]
        for folded,seq in ((False,words),(True,folded_words)):
            if i>=len(seq): continue
            for parts in starts[folded].get(seq[i],()):
                n=len(parts)
                if tuple(seq[i:i+n])==parts:
                    # Accent fallback is only for an unaccented mention. Do not
                    # silently equate two distinct fully accented names.
                    if folded and " ".join(words[i:i+n])!=" ".join(folded_words[i:i+n]): continue
                    # A quantified paint colour on a surface is not a
                    # destination. Only suppress the two-word folded alias,
                    # never a full place name or a separate occurrence.
                    if (folded and i and parts == ("mau", "son")
                            and _PAINT_SURFACE.match(text, word_matches[i-1].start())):
                        continue
                    candidates.append((n,not folded,list(index[folded][" ".join(parts)].values())))
                    break
        if not candidates:
            i+=1;continue
        n,_,rows=max(candidates,key=lambda x:(x[0],x[1]))
        # A qualified geographic name must not inherit an ID from a shorter
        # alias. A reviewed archipelago identity can still match its full name.
        unclaimed = spans[-1][1] if spans else 0
        archipelago_start = next((start for start in range(max(i-2, unclaimed), i)
                                  if words[start:start+2] in archipelago_qualifiers), i)
        if archipelago_start < i:
            rows = []
        elif n > 2 and words[i:i+2] in archipelago_qualifiers:
            rows = [row for row in rows if row["is_geographic"] and (
                row["entity_type"] == "ARCHIPELAGO" or normalize(row["name"]).split()[:2] in archipelago_qualifiers)]
        # An adjacent, explicit scope selects the registered province before
        # retrieval. Bare or expressly local mentions keep their own identity.
        suffix = _PROVINCE_SCOPE_SUFFIX.match(text, word_matches[i+n-1].end())
        if suffix and (province := _same_name_province(index, rows, " ".join(folded_words[max(0, i-2):i]))):
            rows = [province]
            n += len(_NAME_WORD.findall(suffix[0]))
        spans.append((archipelago_start,i+n))
        if not rows:
            unresolved_geographic.append((archipelago_start, i+n))
            i += n
            continue
        # Exact same alias may refer to multiple real entities. A province mention
        # in the remaining words can disambiguate same-name communes; otherwise
        # never select a candidate arbitrarily.
        if len(rows)>1:
            remaining=" "+" ".join(words[:i]+words[i+n:])+" "
            mention=" "+" ".join(words[i:i+n])+" "
            def matches_scope(row):
                province=re.sub(r"(?i)^(?:tỉnh|thành phố)\s+", "", row.get("province") or "")
                qualifier=normalize(row.get("name")).replace(mention.strip(), "", 1).strip()
                if not qualifier or qualifier==normalize(row.get("name")):
                    qualifier=""
                return ((province and " "+normalize(province)+" " in remaining)
                        or (qualifier and " "+qualifier+" " in remaining))
            scoped=[r for r in rows if matches_scope(r)]
            if len(scoped)==1: rows=scoped
        if len(rows)>1:
            ambiguous.append({"mention":" ".join(words[i:i+n]),"candidates":[{"entity_id":r["entity_id"],"name":r["name"],"type":r["entity_type"],"province":r.get("province","")} for r in rows]})
        else:
            row=rows[0]
            mention_spans.append({"entity_id":row["entity_id"],"start":i,"end":i+n})
            if row["entity_id"] not in seen:
                mentions.append(deepcopy(row));seen.add(row["entity_id"])
        i+=n
    # Bare category names may be catalogued as landmarks in a different
    # province. Preserve longer named sites, and explicit individual lookups.
    if len(mentions) == len(mention_spans) == 2 and not ambiguous:
        for k, entity in enumerate(mentions):
            span = mention_spans[k]
            other = mentions[1-k]
            phrase = " ".join(words[span["start"]:span["end"]])
            before = " ".join(words[:span["start"]])
            category = (phrase in ("vườn hoa", "vườn quốc gia")
                        and entity["entity_type"] == "LANDMARK"
                        and (" ".join(words[span["end"]:span["end"]+1]) in {"ở","tại","của"}
                             or "có" in words[:span["start"]]))
            peace = (phrase == "hòa bình" and
                     before.endswith(("gìn giữ", "tác động xã hội và di sản")))
            if ((category or peace)
                    and other["entity_type"] in ("PROVINCE", "DESTINATION")
                    and other.get("is_geographic") and other.get("province")
                    and not set(words).intersection({"đường","từ","giữa","sánh","đến","cách"})):
                mentions.pop(k)
                mention_spans.pop(k)
                break
    # Administrative proper names describe the subject, not requested facets.
    # Keep geographic/site name cues elsewhere for backwards compatibility.
    admin_ids={m["entity_id"] for m in mentions if m["entity_type"] in {"PROVINCE","COMMUNE"}}
    topic_words=words[:]
    for span in mention_spans:
        if span["entity_id"] in admin_ids or span["entity_id"] == "dst:ho-chi-minh-city":
            for pos in range(span["start"],span["end"]):
                topic_words[pos]="__subject__"
    food_chua = _food_chua_positions(text, word_matches)
    topics = _classify_topics(" ".join(topic_words), food_chua)
    # Deep terms classify to their stable parents; use name-masked words.
    deep_words=words[:]
    for span in mention_spans:
        for pos in range(span["start"],span["end"]): deep_words[pos]="zzsubjectboundaryzz"
    for start, end in unresolved_geographic:
        for pos in range(start, end):
            deep_words[pos] = "zzsubjectboundaryzz"
    deep_query=" "+" ".join(w for w in deep_words if w)+" "
    unaccented=deep_query==(" "+normalize(deep_query,fold=True)+" ")
    for parent, forms in _enabled_facet_terms():
        if any(exact in deep_query or (unaccented and folded in deep_query)
               for exact, folded in forms):
            topics.append(parent)
    if admin_ids and not topics:
        topics=["topic:14"]
    for m in mentions:
        topics.extend(m.get("topics",[]))
    q=normalize(query,fold=True)
    purpose="LOOKUP"
    if re.search(r"\b(thuyet minh|kich ban)\b",q): purpose="GUIDE_SCRIPT"
    elif re.search(r"\b(lap hanh trinh|lap lich trinh|phan tich hanh trinh)\b",q): purpose="ITINERARY"
    elif re.search(r"\b(so sanh)\b",q): purpose="COMPARE"
    elif (len(mentions) == len(mention_spans) in (2, 3) and not ambiguous
          and all(m.get("is_geographic") for m in mentions)
          and re.fullmatch(
              r"(?:zzsubjectboundaryzz )+khac (?:voi )?(?:zzsubjectboundaryzz )+"
              r"(?:(?:o|tai) (?:zzsubjectboundaryzz )+)?(?:(?:nhu )?the nao|ra sao|o diem nao)",
              normalize(deep_query, fold=True))):
        # A registered parent after the second site qualifies that site,
        # rather than introducing a third comparison subject.
        if (len(mentions) == 3 and mentions[1].get("parent_destination") == mentions[2]["name"]
                and folded_words[mention_spans[1]["end"]:mention_spans[2]["start"]] in (["o"], ["tai"])):
            mentions.pop()
            parent = mention_spans.pop()
            mention_spans[-1]["end"] = parent["end"]
        if len(mentions) == 2:
            purpose = "COMPARE"
    elif len(mentions)==2 and not ambiguous and re.search(r"\b(?:khac nhau nhu the nao|giong va khac nhau|khac nhau ve|diem giong va khac)\b",q):
        purpose="COMPARE"
    elif (len(mentions) + len(unresolved_geographic) == 2 and not ambiguous
          and all(m.get("is_geographic") for m in mentions)
          and (re.search(r"\b(?:co phai la mot khong|khac (?:zzsubjectboundaryzz )+o diem nao)\b",
                         normalize(deep_query, fold=True))
               or (unresolved_geographic and re.search(
                   r"\b(?:khac voi (?:zzsubjectboundaryzz )+(?:o diem nao|nhu the nao|ra sao)|khac nhau)\b",
                   normalize(deep_query, fold=True))))):
        purpose = "COMPARE"
    # A named religious/historical site that is not in the local index may be
    # accompanied by a known province. A parent city is not evidence of the site.
    # Ignore generic plural/category questions; only gate an unmatched site noun
    # followed by a potential name.
    unresolved_geographic_mentions = [" ".join(words[start:end]) for start, end in unresolved_geographic]
    unresolved_specific = list(unresolved_geographic_mentions)
    prefixes=(("chua",),("dinh",),("den",),("mieu",),("nha","tho"),("bao","tang"),("dia","dao"),("lang",))
    generic={"nao","gi","co","va","hay","o","tai","trong","noi","thanh","cua","viet","tho","chua","dinh","den","mieu","cac","nhung"}
    # The full religious-site category list is a topic, not an unknown
    # proper name. Ignore its internal nouns only; a later actual site
    # mention must still be evaluated by the unresolved-name guard.
    category_words=normalize("đình, đền, chùa, miếu, phủ, nhà thờ",fold=True).split()
    category_spans=[(j,j+len(category_words)) for j in range(len(folded_words))
                    if folded_words[j:j+len(category_words)]==category_words]
    for pos in range(len(folded_words)):
        if pos in food_chua:
            continue
        if any(a<=pos<b for a,b in spans) or any(a<=pos<b for a,b in category_spans): continue
        # A matched village already has a span. A generic fishing village is
        # a category, but do not answer for the city when a site is unknown.
        if (pos + 1 < len(words) and words[pos] in ("làng", "lang") and words[pos+1] in ("chài", "chai")):
            end = pos + 2
            if _fishing_village_name_missing(words, end, spans):
                unresolved_specific.append(" ".join(words[pos:end]))
            continue
        for prefix in prefixes:
            end=pos+len(prefix)
            if tuple(folded_words[pos:end])!=prefix or end>=len(folded_words): continue
            if pos and folded_words[pos-1] in {"cac","nhung","nhieu"}: continue
            if folded_words[end] in generic: continue
            # In a year range "đến" is a preposition. A numbered set of
            # cast vessels can end in "đỉnh" just before a dynasty name.
            if (words[pos] == "den" and folded_words[end] == "nam"
                    and folded_words[max(0, pos - 3):pos] in (["tu", "nam", "nao"], ["tu", "nam", "may"])):
                continue
            if (prefix == ("dinh",) and pos and words[pos] == "dinh"
                    and folded_words[pos-1] in {"cuu", "tam", "ngu"}
                    and any(m["entity_type"] == "DYNASTY" for m in mentions)
                    and "duc" in folded_words):
                continue
            # "gia đình" is a common travel audience, not a named communal
            # house; "làng nghề ở..." is a category, not a missing named site.
            if prefix==("dinh",) and pos>0 and words[pos-1:pos+1]==["gia","đình"]:
                continue
            if prefix==("lang",) and words[pos:end+1]==["làng","nghề"] and (end+1==len(folded_words) or folded_words[end+1] in generic):
                continue
            # Use actual accented nouns (or unaccented input), not unrelated
            # homographs such as "đến" that fold to "den".
            exact=" ".join(words[pos:end])
            accepted={"chùa","đình","đền","miếu","nhà thờ","bảo tàng","địa đạo","lăng","chua","dinh","den","mieu","nha tho","bao tang","dia dao","lang"}
            if exact in accepted: unresolved_specific.append(exact)
    if (purpose == "LOOKUP" and not ambiguous and not unresolved_specific
            and len(mentions) == 2 and all(m.get("is_geographic") for m in mentions)):
        from comparison_intent import comparison
        if comparison(normalize(deep_query, fold=True)):
            purpose = "COMPARE"
    language_topic = None
    if (not topics and purpose == "LOOKUP" and not ambiguous and not unresolved_specific
            and len(mentions) == 1 and mentions[0].get("is_geographic") and len(query) <= 160):
        try:
            from national_practice import fallback
            extra = fallback(deep_query)
            if not extra:
                from guide_language import extra_topic
                extra = extra_topic(deep_query)
                language_topic = extra
            if extra:
                topics.append(extra)
        except Exception:
            pass
    return {**({"language_topic":language_topic} if language_topic else {}),
            **({"unresolved_geographic_mentions": unresolved_geographic_mentions} if unresolved_geographic_mentions else {}),
            "version":VERSION,"status":"AMBIGUOUS" if ambiguous else "UNRESOLVED_SPECIFIC" if unresolved_specific else "RECOGNIZED" if mentions else "UNRESOLVED","entities":mentions,"mention_spans":mention_spans,"ambiguities":ambiguous,"unresolved_specific":unresolved_specific,"topics":list(dict.fromkeys(topics)),"purpose":purpose}
