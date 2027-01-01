"""Finite Vietnamese semantic frames and evidence-bound relation edges.

Concept families assist ranking only. A response needs an exact question
frame and an affirmative literal source assertion of that same relation,
plus scope, rights, all competing assertions and current-revision checks.
No neural weights, inferred identity, cross-scope join or causal guessing.
"""
from datetime import datetime, timezone
import re
from functools import lru_cache

from knowledge_recognition import normalize
from knowledge_claims import claim_citations, has_public_evidence, validate_ledger_record
from source_freshness import temporal_status

# Concept families apply to review leads, not proof or identity. Phrases can
# be related without being logically equivalent (e.g. renovation vs rebuilding).
_CONCEPTS={
    "NAME_ORIGIN":("nguồn gốc danh xưng","nguồn gốc tên gọi","ý nghĩa tên gọi","mang tên","có tên là","được gọi là",
                   "tên gọi quen thuộc","được đặt tên theo","được gọi theo","còn gọi là"),
    "PREVIOUS_USE":("trước khi trở thành","từng dùng vào","công dụng","công năng","từng là nơi","từng được sử dụng"),
    "ORIGINALITY":("nguyên gốc","phục dựng","xây lại","tái dựng","ngôi nhà cũ"),
    "ARCHITECTURAL_FORM":("kiến trúc","nhà sàn","nhà rường","nhà gỗ","nhà dài","mái vòm","ba gian"),
    "DESIGN_SUGGESTION":("gợi ý","đề xuất","cảm hứng","thiết kế","hình tượng"),
    "DEDICATION":("thờ ai","thờ cúng","thờ thần","thờ vua","thờ phật","nơi thờ","đối tượng thờ"),
    "MATERIAL":("làm từ","nguyên liệu","chất liệu","vật liệu","chế tác bằng","làm bằng"),
    "CONSTRUCTION":("khởi công","hoàn thành","khánh thành","xây dựng","trùng tu"),
    "PURPOSE":("để làm gì","mục đích","công dụng","để tránh","để giữ","nhằm"),
    "PROCESS":("trình tự","cách làm","chế biến","quy trình","các bước","bằng cách"),
}


def _contains(text, phrase):
    return bool(phrase and (" "+phrase+" ") in (" "+text+" "))


@lru_cache(maxsize=2)
def _normalized_concepts(plain):
    return {k:tuple(normalize(p,fold=plain) for p in phrases) for k,phrases in _CONCEPTS.items()}


def relation_concepts(text, *, plain=False):
    n=normalize(text,fold=plain)
    return frozenset(k for k,phrases in _normalized_concepts(plain).items()
                     if any(_contains(n,p) for p in phrases))


_TITLE=r"(?P<site>[^?;!]+?)"
_ALIAS=r"(?P<alias>[^?;!]+?)"
_ASK=(
    ("NAME_ORIGIN",rf"(?:vì sao|tại sao|do đâu) {_TITLE} (?:lại )?(?:được gọi là|có tên là|mang tên|có tên gọi là) {_ALIAS}"),
    ("PREVIOUS_USE",rf"trước khi trở thành (?P<before>[^?;!]+?) {_TITLE} từng (?:dùng vào việc gì|có công dụng gì|được dùng làm gì)"),
    ("ORIGINALITY",rf"{_TITLE} (?:có )?còn nguyên gốc không"),
    ("ARCHITECTURAL_FORM",rf"{_TITLE} có kiến trúc (?:gì|như thế nào|ra sao)"),
    ("DESIGN_SUGGESTION",rf"(?P<agent>[^?;!]+?) (?:đã )?(?:gợi ý gì|đề xuất gì) cho kiến trúc {_TITLE}"),
    ("DEDICATION",rf"{_TITLE} (?:là nơi )?thờ ai"),
)
_BAD_ARG=re.compile(r"\b(?:hoặc|hay|chưa|không|dự kiến|có thể|này|đó|kia|khác|giá vé|hôm nay|lịch mở cửa)\b")
_BAD_FACT=re.compile(r"\b(?:chưa|không|có lẽ|có thể|dự kiến|tương truyền|hoặc|hay|đính chính|thu hồi|ước tính)\b")
_SCOPE={
    "NAME_ORIGIN":({"topic:10","topic:16","topic:26","topic:27"},{"CULTURE","HERITAGE","FOOD","DESTINATION","ARCHITECTURE"},"CULTURE"),
    "PREVIOUS_USE":({"topic:12"},{"HISTORY"},"HISTORY"),
    "ORIGINALITY":({"topic:12","topic:16","topic:27"},{"HISTORY","HERITAGE","ARCHITECTURE","DESTINATION"},"HISTORY"),
    "ARCHITECTURAL_FORM":({"topic:27"},{"DESTINATION","ARCHITECTURE"},"ARCHITECTURE"),
    "DESIGN_SUGGESTION":({"topic:27"},{"DESTINATION","ARCHITECTURE"},"ARCHITECTURE"),
    "DEDICATION":({"topic:20","topic:21","topic:16"},{"RELIGION","HERITAGE","CULTURE"},"RELIGION"),
}


def semantic_frame(question):
    if not isinstance(question,str) or not 0<len(question)<=300 or re.search(r"[;!\n]",question):
        return None
    # Terminal '?' is optional. An internal question mark is an extra request.
    if "?" in question.strip().rstrip("?"):
        return None
    text=normalize(question)
    for relation,pattern in _ASK:
        if m:=re.fullmatch(pattern,text):
            parts=m.groupdict()
            if any(_BAD_ARG.search(v) or not 1<=len(v.split())<=24 for v in parts.values()):
                continue
            if len(parts["site"].split())<2:
                continue
            # Before-stage and subject are explicitly delimited in Vietnamese.
            # We only support a known nominal stage, never an arbitrary clause.
            if relation=="PREVIOUS_USE":
                before=re.match(r"trước khi trở thành (bảo tàng|nhà trưng bày|di tích|thư viện|nhà văn hóa) (.+?) từng ",text)
                if not before:
                    continue
                parts={"before":before[1],"site":before[2]}
            if relation=="DESIGN_SUGGESTION" and not 2<=len(parts["agent"].split())<=7:
                continue
            return {"predicate":relation,**parts}
    return None


def semantic_plan(query, recognize):
    frame=semantic_frame(query)
    if not frame:
        return None
    rec=recognize(query)
    if (rec.get("purpose")!="LOOKUP" or rec.get("ambiguities") or rec.get("unresolved_geographic_mentions")
            or len(rec.get("entities",[]))!=1 or len(rec.get("mention_spans",[]))!=1):
        return None
    entity=rec["entities"][0]
    if entity.get("is_geographic") is not True or entity.get("recognition_status") not in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}:
        return None
    span=rec["mention_spans"][0]
    words=normalize(query).split()
    local=" ".join(words[span["start"]:span["end"]])
    if not local or not _contains(frame["site"],local):
        return None
    if any(not any(_contains(v,normalize(m)) for k,v in frame.items() if k!="predicate")
           for m in rec.get("unresolved_specific",[])):
        return None
    topics,domains,intent=_SCOPE[frame["predicate"]]
    return {"frame":frame,"entity":entity,"local":local,"query":query,"topics":topics,"domains":domains,"intent":intent}


def _site_forms(site, local):
    result={site}
    for suffix in (" ở "+local," tại "+local," "+local):
        if site.endswith(suffix) and len(site)>len(suffix):
            stem=site[:-len(suffix)]
            result.update({stem+" "+local,stem+" ở "+local,stem+" tại "+local})
    if site.startswith("nhà "):
        result.update("ngôi "+x for x in tuple(result))
    elif site.startswith("ngôi nhà "):
        result.update(x.removeprefix("ngôi ") for x in tuple(result))
    return result


def _pattern(forms):
    return "(?:"+"|".join(re.escape(s) for s in sorted(forms,key=lambda x:(-len(x),x)))+")"


def _generic_named_forms(frame, local):
    """Bind an explicit alias to the same class and full stated locality."""
    site,alias=frame["site"],frame["alias"]
    for prefix,alias_prefix in (("món kẹo","kẹo"),("món bánh","bánh"),("bến cảng","bến")):
        if not site.startswith(prefix+" ") or not alias.startswith(alias_prefix+" "):
            continue
        desc=site[len(prefix)+1:]
        m=re.fullmatch(r"(?:ở|tại|bên sông) (.+)",desc)
        if m and _contains(m[1],local):
            return {alias+" ở "+m[1],alias+" tại "+m[1],alias+" "+m[1]}
    return set()


def _project(row, plan):
    frame=plan["frame"]; kind=frame["predicate"]
    raw=row.get("value")
    if not isinstance(raw,str) or not 0<len(raw)<=1000 or re.search(r"[!?;\n]",raw):
        return []
    site=_pattern(_site_forms(frame["site"],plan["local"]))
    alias=re.escape(frame.get("alias",""))
    result=[]
    for sentence in re.split(r"(?<=\.)\s+",raw.strip()):
        if not sentence.endswith("."):
            continue
        n=normalize(sentence)
        if _BAD_FACT.search(n):
            continue
        if kind=="NAME_ORIGIN":
            m=re.fullmatch(rf"{site} (?:có tên gọi quen thuộc là|có tên gọi là|được gọi là|mang tên|có tên là) {alias} (?:vì|do|bởi vì) (?P<obj>.+)",n)
            if not m:
                forms=_generic_named_forms(frame,plan["local"])
                if forms:
                    m=re.fullmatch(rf"{_pattern(forms)} (?:được đặt tên theo|được gọi theo) (?P<obj>.+)",n)
        elif kind=="PREVIOUS_USE":
            m=re.fullmatch(rf"trước khi trở thành {re.escape(frame['before'])} {site} từng (?:là nơi|được dùng làm|dùng làm) (?P<obj>.+)",n)
        elif kind=="ORIGINALITY":
            m=re.fullmatch(rf"{site} là (?P<obj>công trình phục dựng|công trình nguyên gốc|công trình được phục dựng)",n)
        elif kind=="ARCHITECTURAL_FORM":
            m=re.fullmatch(rf"{site} là (?P<obj>nhà (?:sàn|gỗ|rường|dài|vườn|ngói|ba gian)(?: .+)?)",n)
        elif kind=="DESIGN_SUGGESTION":
            m=re.fullmatch(rf"{re.escape(frame['agent'])} đề xuất sử dụng (?P<obj>.+) trong thiết kế {site}",n)
        elif kind=="DEDICATION":
            m=re.fullmatch(rf"{site} (?:là nơi )?thờ (?P<obj>.+)",n)
        else:
            m=None
        if m and 1<=len(m["obj"].split())<=40 and not re.search(r"\b(?:nào|gì|ai|đâu)\b",m["obj"]):
            result.append((m["obj"],sentence))
    return result


def _eligible(row, plan):
    try:
        validate_ledger_record(row)
        cites=claim_citations(row)
        entity=plan["entity"]
        return (row["entity_id"]==entity["entity_id"] and row.get("entity")==entity["name"]
            and row["topic_id"] in plan["topics"] and row.get("domain") in plan["domains"]
            and not row.get("related_entity_id") and not row.get("conflicts") and not row.get("conflict_count")
            and row.get("publication_authorized") is True and row.get("publication_status")=="APPROVED_FOR_PUBLICATION"
            and row.get("curator_approved_for_publication") is True
            and row.get("identity_resolution_status")=="SAME_ENTITY_CONFIRMED"
            and row.get("rights_status")=="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            and type(row.get("revision")) is int and isinstance(row.get("scope"),str) and bool(row["scope"].strip())
            and isinstance(row.get("origin_candidate_ids"),list) and bool(row["origin_candidate_ids"])
            and all(type(i) is int and i>0 for i in row["origin_candidate_ids"])
            and has_public_evidence(row) and bool(cites)
            and len(row["sources"])==len(set(row["sources"]))
            and set(row["sources"])=={c.get("url") or c.get("source_url") for c in cites}
            and all(c.get("revision")==row["revision"] and c.get("entity_id")==row["entity_id"]
                    and c.get("topic_id")==row["topic_id"] and c.get("source") and c.get("locator")
                    and c.get("review_method") in {"PUBLISHER_PAGE_TEXT","PUBLISHER_PDF_VISUAL"} for c in cites)
            and all(not c.get("conflicts") and not c.get("conflict_count") and c.get("status")=="VERIFIED"
                    and c.get("publication_authorized",True) is True and temporal_status(c)=="CURRENT_OR_UNDATED"
                    and c.get("entity_id")==row["entity_id"] and c.get("topic_id")==row["topic_id"]
                    and not c.get("related_entity_id") for c in row["provenance"] if c.get("revision")==row["revision"]))
    except (TypeError,ValueError,KeyError,AttributeError):
        return False


def _potential_competitor(row,plan):
    """Conservatively hold a same-site explicit but unparsed assertion."""
    frame=plan["frame"];kind=frame["predicate"]
    n=normalize(row.get("value"))
    forms=_site_forms(frame["site"],plan["local"])
    if kind=="NAME_ORIGIN":
        forms |= _generic_named_forms(frame,plan["local"])
    if not any(_contains(n,f) for f in forms):
        return False
    if kind=="NAME_ORIGIN":
        return _contains(n,frame["alias"]) and kind in relation_concepts(n)
    if kind=="PREVIOUS_USE":
        return _contains(n,frame["before"]) and kind in relation_concepts(n)
    if kind=="DESIGN_SUGGESTION":
        return _contains(n,frame["agent"]) and kind in relation_concepts(n)
    if kind=="DEDICATION":
        return _contains(n,"thờ")
    return kind in relation_concepts(n)


_STRUCTURE = re.compile(r"\b(?:(?:căn|ngôi|tòa) )?(nhà|đình|đền|chùa|tháp|miếu)\b")
_OLD_CONDITION = re.compile(
    r"(?:(?:căn|ngôi|tòa) )?(nhà|đình|đền|chùa|tháp|miếu) (?:cũ|ban đầu) "
    r"(?:(?:đã|từng) )?(?:(?:bị )?(?:phá hủy|thiêu rụi|sụp đổ)|"
    r"(?:bị )?hư (?:hại|hỏng)(?: nặng)?(?: đến mức chỉ còn (?:nền|móng|nền móng))?|"
    r"chỉ còn (?:nền|móng|nền móng))\.")


def _restoration_context(site, value, first):
    """Keep one explicit physical observation, never infer a cause or a date."""
    structure = _STRUCTURE.match(site)
    if not structure or not value.startswith(first + " "):
        return first
    # Exactly one antecedent and one following sentence in the same claim.
    # Do not carry a description across buildings, a list or a compound title.
    if re.search(r"\b(?:và|cùng|bên cạnh|gần|đối diện)\b", site) or len(_STRUCTURE.findall(site)) != 1:
        return first
    detail = _OLD_CONDITION.fullmatch(value[len(first)+1:].casefold())
    return value if detail and detail[1] == structure[1] else first


def _direct_semantic(plan, rows, confirm):
    if len(rows)>2000:
        return None
    frame=plan["frame"]; matches=[]; competing=set()
    scoped=[row for row in rows if row.get("topic_id") in plan["topics"]]
    for row in scoped:
        if not has_public_evidence(row):
            continue
        projections=_project(row,plan)
        same_frame=semantic_frame(row.get("question"))==frame
        # A competing explicit source assertion counts even if its original
        # question used another wording. Similarity alone never licenses it.
        if same_frame and (len(projections)!=1 or not _eligible(row,plan)):
            return None
        if not projections and _potential_competitor(row,plan):
            return None
        for obj,sentence in projections:
            competing.add(obj)
            if same_frame:
                matches.append((row,obj,sentence))
    if len(competing)!=1 or len(matches)!=1:
        return None
    row,obj,sentence=matches[0]
    # Ranking is a bounded proposal only; the full contradiction scan above
    # cannot be replaced by top-k, and the exact proof is still mandatory.
    from qa.hybrid_review_search import ReviewIndex
    index=ReviewIndex(scoped,now=datetime.now(timezone.utc),max_rows=2000)
    ids={plan["entity"]["entity_id"]}
    leads=index.search(plan["query"],entity_ids=ids,method="conceptual",limit=8)
    leads+=index.search(plan["query"],entity_ids=ids,method="bm25",limit=8)
    leads+=index.search(plan["query"],entity_ids=ids,method="hybrid",limit=8)
    if (row["knowledge_id"],row["revision"]) not in {(h.knowledge_id,h.revision) for h in leads}:
        return None
    refs=[{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
    if not confirm(row["entity_id"],row["topic_id"],{"claim_ids":[row["knowledge_id"]],"claim_revisions":refs}):
        return None
    if frame["predicate"] == "ORIGINALITY" and obj.endswith("phục dựng"):
        sentence = _restoration_context(frame["site"], row["value"], sentence)
    e={"entity_id":row["entity_id"],"subject":frame["site"],"claim_key":row["topic_id"],
       "claim_slot":"semantic:"+frame["predicate"],"fact":sentence,"source":"HDVIA Verified Knowledge Warehouse",
       "confidence":"MEDIUM","status":"VERIFIED","claim_ids":[row["knowledge_id"]],
       "claim_revisions":refs,"source_urls":row["sources"],"event_year":row.get("event_year")}
    return {"answer":sentence,"confidence":"MEDIUM","data_status":"VERIFIED","knowledge_evidence":[e],
            "sources":[e["source"]],"answer_scope_gaps":[],"scope_incomplete":False,
            "semantic_relation":{"predicate":frame["predicate"],"subject":frame["site"],"object":obj,
             "qualifiers":{k:v for k,v in frame.items() if k not in {"predicate","site"}},
             "identity_invented":False,"source_relation":"EXPLICIT_REVIEWED_ASSERTION","neural_model":False},
            "cognition":{"action":"LOOKUP","topics":[row["topic_id"]],"scope_mode":"SEMANTIC_RELATION",
              "fulfilled":1,"total":1,"complete":True,
              "coverage":[{"entity_id":row["entity_id"],"subject":frame["site"],"topic_id":row["topic_id"],
               "label":frame["predicate"],"status":"AVAILABLE","fact_count":1,"conflict_count":0}],
              "synthesis":{"facts":1,"conflicts":0,"layout":"SEMANTIC_RELATION"}}}


_ALIAS_SITE_CLASSES=("nhà thờ","bảo tàng","văn miếu","đền","chùa","cầu","dinh","tháp","nhà cổ")


def _typed_site_class(text):
    return next((kind for kind in _ALIAS_SITE_CLASSES if text.startswith(kind+" ")),None)


def _alias_recovery(plan, rows, confirm):
    """One explicit alias edge followed by one explicit attribute edge.

    No global identity creation, transitive matching, approximate place name,
    or alternate route after an observed direct conflict.
    """
    frame=plan["frame"];kind=frame["predicate"];local=plan["local"]
    if kind not in {"ARCHITECTURAL_FORM","DEDICATION","ORIGINALITY"} or len(rows)>2000:
        return None
    for row in rows:
        if (has_public_evidence(row) and row.get("topic_id") in plan["topics"]
                and (semantic_frame(row.get("question"))==frame or _project(row,plan)
                     or _potential_competitor(row,plan))):
            return None
    site_class=_typed_site_class(frame["site"])
    if not site_class:
        return None
    # A full, locality-qualified alias is mandatory. Never borrow one from a
    # different city or strip additional modifiers from the requested name.
    candidates=[]
    for row in rows:
        if not has_public_evidence(row):
            continue
        prior=semantic_frame(row.get("question"))
        if not prior or prior["predicate"]!="NAME_ORIGIN":
            continue
        alias=prior["alias"]
        qualified={alias+" ở "+local,alias+" tại "+local,alias+" "+local}
        if _contains(alias,local):
            qualified |= _site_forms(alias,local)
        if frame["site"] not in qualified:
            continue
        if (_typed_site_class(alias)!=site_class or _typed_site_class(prior["site"])!=site_class
                or not _contains(prior["site"],local)):
            return None
        t,d,intent=_SCOPE["NAME_ORIGIN"]
        naming={**plan,"frame":prior,"topics":t,"domains":d,"intent":intent,"query":row["question"]}
        if _generic_named_forms(prior,local) or len(_project(row,naming))!=1 or not _eligible(row,naming):
            return None
        candidates.append(naming)
    if len(candidates)!=1:
        return None
    naming=candidates[0];canonical=naming["frame"]["site"]
    # An additional explicit name assertion about this alias and locality,
    # even without an interpretable reviewed question, prevents a join.
    for row in rows:
        if not has_public_evidence(row):
            continue
        raw=normalize(row.get("value"))
        alias=naming["frame"]["alias"]
        if (_contains(raw,alias) and _contains(raw,local)
                and "NAME_ORIGIN" in relation_concepts(raw)
                and semantic_frame(row.get("question"))!=naming["frame"]):
            return None
    alias_result=_direct_semantic(naming,rows,confirm)
    if not alias_result:
        return None
    canonical_frame={**frame,"site":canonical}
    suffix={"ARCHITECTURAL_FORM":" có kiến trúc gì?","DEDICATION":" thờ ai?",
            "ORIGINALITY":" còn nguyên gốc không?"}[kind]
    canonical_plan={**plan,"frame":canonical_frame,"query":canonical+suffix}
    target=_direct_semantic(canonical_plan,rows,confirm)
    if not target:
        return None
    edge=alias_result["knowledge_evidence"][0]
    target["knowledge_evidence"].insert(0,edge)
    target["answer"]=alias_result["answer"]+"\n"+target["answer"]
    target["semantic_relation"].update({"path_length":2,"requested_alias":frame["site"],
        "canonical_site":canonical,"path_predicates":["NAME_ORIGIN",kind],
        "source_relation":"TWO_EXPLICIT_REVIEWED_ASSERTIONS"})
    target["cognition"]["topics"]=list(dict.fromkeys(alias_result["cognition"]["topics"]+target["cognition"]["topics"]))
    target["cognition"]["fulfilled"]=2
    target["cognition"]["total"]=2
    target["cognition"]["coverage"]=alias_result["cognition"]["coverage"]+target["cognition"]["coverage"]
    target["cognition"]["synthesis"]["facts"]=len(target["knowledge_evidence"])
    return target


def synthesize_semantic(plan,rows,confirm):
    result=_direct_semantic(plan,rows,confirm)
    if result is not None:
        return result
    return _alias_recovery(plan,rows,confirm)
