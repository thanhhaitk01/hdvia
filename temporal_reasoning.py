"""Bounded temporal graph over approved, explicitly stated site events.

No generated dates, open-ended graph traversal, identity invention, or causal
inference from ordering. An edge is permitted only after both event nodes
survive scope, provenance, contradiction and revision checks.
"""
from datetime import date
import os
import re
import unicodedata

from knowledge_recognition import normalize
from knowledge_claims import claim_citations, has_public_evidence, validate_ledger_record
from source_freshness import temporal_status

_TYPES = ("bảo tàng", "nhà thờ", "nhà hát", "cầu", "đền", "chùa", "văn miếu",
          "văn thánh miếu", "công trình", "dinh", "tháp", "nhà cổ")
_SITE = rf"(?P<site>(?:{'|'.join(_TYPES)}) [^.;!?]+?)"
_PLAIN_SITE = rf"(?P<site>(?:{'|'.join(normalize(s, fold=True) for s in _TYPES)}) [a-z ]+?)"
# A shared final year question and a year question on each verb request
# the same two events. Keep the title, conjunction and second verb explicit.
_PAIR = (r" (?:được )?khởi công(?: xây dựng)?(?: (?:vào )?năm nào)?"
         r" và khánh thành (?:vào )?(?:những )?năm nào")
_PLAIN_PAIR = re.compile(_PLAIN_SITE +
                         r" (?:duoc )?khoi cong(?: xay dung)?(?: (?:vao )?nam nao)?"
                         r" va khanh thanh (?:vao )?(?:nhung )?nam nao")
_PAIR_MODIFIER = re.compile(r"\b(?:có thể|sẽ|đã|khởi công|khánh thành|năm nào)$")
_YEAR = r"[1-9][0-9]{3}"
_ROUTES = (
    ("MILESTONES", rf"vì sao lịch sử {_SITE} có cả mốc (?P<y1>{_YEAR}) lẫn (?P<y2>{_YEAR})"),
    ("MILESTONES", _SITE + _PAIR),
    ("DIFFERENCE", rf"từ năm khởi công đến năm khánh thành {_SITE} cách nhau bao nhiêu năm"),
    ("EXPANSION_REASON", rf"vì sao {_SITE} được mở rộng vào giữa thập niên (?P<decade>{_YEAR})"),
)
_BAD_SITE = re.compile(r"\b(?:và|hoặc|hay|không|chưa|này|đó|kia|khác|dự kiến)\b")
_UNCERTAIN = re.compile(r"\b(?:chưa|không|có thể|tương truyền|dự kiến|ước tính|khoảng|có lẽ|hoặc|hay|đính chính)\b")


def _key(s):
    return " ".join(unicodedata.normalize("NFC", s).casefold().split()) if isinstance(s,str) else ""


def _contains(text, term):
    return bool(term and (" "+term+" ") in (" "+text+" "))


def _site_variants(site, entity):
    """Only the recognized locality itself can acquire or lose ở/tại."""
    local=_key(entity["name"])
    normalized=_key(site)
    for suffix in (" ở "+local," tại "+local," "+local):
        if normalized.endswith(suffix) and len(normalized)>len(suffix):
            stem=normalized[:-len(suffix)]
            return {stem+" "+local, stem+" ở "+local,stem+" tại "+local}
    return {normalized}


def temporal_plan(query, recognize):
    if not isinstance(query,str) or len(query)>280:
        return None
    q=_key(query).rstrip("?").strip()
    plain = query.isascii()
    routes = (("MILESTONES", _PLAIN_PAIR),) if plain else _ROUTES
    for kind,pattern in routes:
        if match:=re.fullmatch(pattern,q):
            break
    else:
        return None
    site=match["site"]
    if kind == "MILESTONES" and not match.groupdict().get("y1") and _PAIR_MODIFIER.search(site):
        return None
    recognition=recognize(query)
    if (_BAD_SITE.search(site) or not re.fullmatch(r"[^\W\d_]+(?: [^\W\d_]+){1,17}",site)
            or recognition.get("purpose")!="LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_geographic_mentions")
            or len(recognition.get("entities",[]))!=1 or len(recognition.get("mention_spans",[]))!=1):
        return None
    entity=recognition["entities"][0]
    if (entity.get("is_geographic") is not True
            or entity.get("recognition_status") not in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}
            or not _contains(normalize(site),normalize(entity["name"], fold=plain))
            or any(not _contains(normalize(site),normalize(m, fold=plain)) for m in recognition.get("unresolved_specific",[]))):
        return None
    if plain and not site.endswith(" " + normalize(entity["name"], fold=True)):
        return None
    values=match.groupdict()
    requested=[int(values[key]) for key in ("y1","y2") if values.get(key)]
    decade=int(values["decade"]) if values.get("decade") else None
    if (requested and (requested[0]>=requested[1] or requested[1]>date.today().year)
            or decade is not None and (decade%10 or decade+9>=date.today().year)):
        return None
    return {"strategy":"TEMPORAL_EVENT_GRAPH","kind":kind,"site":site,"entity":entity,
            "variants":_site_variants(site,entity),"years":requested,"decade":decade,"plain":plain}


def _resolve_plain_pair(plan, rows):
    """Require one exact accented title, including across held homographs.

    Look only in the scoped topic bucket. Folding never supplies events,
    and the ordinary eligibility and revision checks still run afterwards.
    """
    entity = plan["entity"]
    local = _key(entity["name"])
    flat_local = normalize(local, fold=True)
    stem = plan["site"][:-len(flat_local)].strip()
    stem = re.sub(r" (?:o|tai)$", "", stem)
    if len(stem.split()) < 2:
        return None
    forms = {stem + s + flat_local for s in (" ", " o ", " tai ")}
    widths = {len(form.split()) for form in forms}
    first = stem.split()[0]
    titles = set()
    if len(rows) > 256:
        return None
    for row in rows:
        if not isinstance(row, dict):
            return None
        for key in ("question", "value"):
            raw = row.get(key)
            if not isinstance(raw, str) or len(raw) > 1000:
                return None
            words = normalize(raw).split()
            folded = normalize(raw, fold=True).split()
            if len(words) != len(folded):
                return None
            for i, word in enumerate(folded):
                if word != first:
                    continue
                for width in widths:
                    if i + width > len(words) or " ".join(folded[i:i+width]) not in forms:
                        continue
                    title = " ".join(words[i:i+width])
                    if not title.endswith(" " + local):
                        return None
                    variants = _site_variants(title, entity)
                    if {normalize(v, fold=True) for v in variants} != forms:
                        return None
                    titles.add(frozenset(variants))
                    if len(titles) > 1:
                        return None
    if not titles:
        return None
    variants = next(iter(titles))
    site = next(v for v in variants if normalize(v, fold=True) == plan["site"])
    if _BAD_SITE.search(site) or not any(site.startswith(t+" ") for t in _TYPES):
        return None
    return {**plan, "site":site, "variants":variants}


def _eligible(row, plan):
    entity=plan["entity"]
    try:
        validate_ledger_record(row)
        citations=claim_citations(row)
        return (row.get("entity_id")==entity["entity_id"] and row.get("entity")==entity["name"]
            and row.get("topic_id")=="topic:12" and row.get("domain")=="HISTORY"
            and not row.get("related_entity_id") and not row.get("conflicts") and not row.get("conflict_count")
            and row.get("publication_authorized") is True
            and row.get("publication_status")=="APPROVED_FOR_PUBLICATION"
            and row.get("curator_approved_for_publication") is True
            and row.get("identity_resolution_status")=="SAME_ENTITY_CONFIRMED"
            and row.get("rights_status")=="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            and isinstance(row.get("scope"),str) and bool(row["scope"].strip())
            and isinstance(row.get("origin_candidate_ids"),list) and bool(row["origin_candidate_ids"])
            and all(type(i) is int and i>0 for i in row["origin_candidate_ids"])
            and type(row.get("revision")) is int and has_public_evidence(row)
            and bool(citations) and len(row["sources"])==len(set(row["sources"]))
            and set(row["sources"])=={x.get("url") or x.get("source_url") for x in citations}
            # Check every provenance item at the current revision, rather
            # than allowing URL deduplication to hide a competing record.
            and all(not c.get("conflicts") and not c.get("conflict_count")
                    and c.get("status")=="VERIFIED"
                    and c.get("publication_authorized",True) is True
                    and temporal_status(c)=="CURRENT_OR_UNDATED"
                    and c.get("entity_id")==row["entity_id"] and c.get("topic_id")==row["topic_id"]
                    and not c.get("related_entity_id")
                    for c in row["provenance"] if c.get("revision")==row["revision"])
            and all(c.get("revision")==row["revision"] and c.get("entity_id")==row["entity_id"]
                    and c.get("topic_id")==row["topic_id"] and c.get("locator")
                    and c.get("review_method") in {"PUBLISHER_PAGE_TEXT","PUBLISHER_PDF_VISUAL"}
                    for c in citations)
            and any(_contains(normalize(row.get("question")),v) for v in plan["variants"]))
    except (TypeError,ValueError,KeyError,AttributeError):
        return False


def _extract(row, plan):
    """Recognize only complete affirmative sentences; preserve literal spans."""
    value=row.get("value")
    variants=plan["variants"]
    if not isinstance(value,str):
        return [],False
    if len(value)>1000 or any(c in value for c in "!?;\n"):
        # A relevant but unparseable assertion must not disappear merely
        # because it exceeds the bounded grammar.
        normalized=normalize(value)
        relevant=("mở rộng",) if plan["kind"]=="EXPANSION_REASON" else ("khởi công","khánh thành")
        return [], any(_contains(normalized,s) for s in variants) and any(_contains(normalized,r) for r in relevant)
    site="(?:"+"|".join(re.escape(x) for x in sorted(variants,key=len,reverse=True))+")"
    relevant={"START","OPEN"} if plan["kind"]!="EXPANSION_REASON" else {"EXPANSION"}
    events=[]
    for original in re.split(r"(?<=\.)\s+",value.strip()):
        n=_key(original)
        if not any(_contains(normalize(n),s) for s in variants):
            continue
        matches=[]
        if m:=re.fullmatch(rf"{site} khởi công(?: xây dựng)? năm (?P<a>{_YEAR}) và khánh thành năm (?P<b>{_YEAR})\.",n):
            matches=[("START",int(m["a"]),None),("OPEN",int(m["b"]),None)]
        elif m:=re.fullmatch(rf"{site} (?P<role>khởi công(?: xây dựng)?|khánh thành) năm (?P<y>{_YEAR})\.",n):
            matches=[("START" if m["role"].startswith("khởi công") else "OPEN",int(m["y"]),None)]
        elif m:=re.fullmatch(rf"giữa thập niên (?P<y>{_YEAR}), {site} mở rộng để (?P<reason>[^.;!?]+)\.",n):
            matches=[("EXPANSION",int(m["y"]),m["reason"])]
        if not matches:
            # An unparsed assertion involving the same site and a required
            # role could contradict a selected date or cause. Hold the graph.
            if ((relevant=={"START","OPEN"} and re.search(r"\b(?:khởi công|khánh thành)\b",n))
                    or ("EXPANSION" in relevant and "mở rộng" in n)):
                return [],True
            continue
        for role,year,reason in matches:
            if role not in relevant:
                continue
            if (_UNCERTAIN.search(n) or year>date.today().year
                    or role=="EXPANSION" and (year%10 or year+9>=date.today().year)):
                return [],True
            events.append({"role":role,"year":year,"reason":reason,"text":original,"record":row})
    # A legacy single event_year cannot establish a multi-event chronology.
    if events and row.get("event_year") is not None:
        if type(row["event_year"]) is not int or any(e["year"]!=row["event_year"] for e in events):
            return [],True
    if events and row.get("event_date") is not None:
        try:
            if any(date.fromisoformat(row["event_date"]).year!=e["year"] for e in events):
                return [],True
        except (TypeError,ValueError):
            return [],True
    return events,False


def _historical_context(plan, rows, evidence):
    """An exact history FAQ may retain its own subsequent, explicit building phase.

    A date lookup, elapsed-time request, or inferred cause cannot acquire a
    new event this way. The two requested dates remain the sole graph nodes.
    """
    if (os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or plan["kind"] != "MILESTONES" or len(plan["years"]) != 2
            or len(rows) != 1 or len(evidence) != 1):
        return None
    row, item = rows[0], evidence[0]
    history = re.fullmatch(_ROUTES[0][1], _key(row.get("question")).removesuffix("?"))
    ids = row["origin_candidate_ids"]
    if (not history or history["site"] not in plan["variants"]
            or [int(history["y1"]), int(history["y2"])] != plan["years"]
            or len(ids) != 2 or len(set(ids)) != 2 or len(row["sources"]) < 2
            or not all(word in _key(row["scope"]) for word in ("khởi công", "mở rộng"))
            or not any("mở rộng" in _key(c.get("locator")) for c in claim_citations(row))
            or len(row["value"]) > 500):
        return None
    # Reuse the dedicated reason parser. Do not invent a year for a decade.
    events, unresolved = _extract(row, {**plan, "kind": "EXPANSION_REASON"})
    if unresolved or len(events) != 1:
        return None
    event, = events
    if (event["year"] <= plan["years"][1] or row["value"] != item["fact"] + " " + event["text"]
            or not re.fullmatch(r"(?:có thêm|bổ sung|tăng|bố trí|đáp ứng)(?: [^\W\d_]+){2,14}", event["reason"])
            or re.search(r"\b(?:nhưng|sẽ|và|giá|vé|hôm nay|hiện nay|chính là|sắp|năm|lịch|theo|này|khác)\b",
                         event["reason"])):
        return None
    return {"mode":"SAME_REVISION_HISTORY", "scope":row["scope"], "context":event["text"],
            "source_urls":item["source_urls"], "claim_revisions":item["claim_revisions"]}


def synthesize_temporal(plan, rows, confirm):
    """An acyclic two-event graph, with a separate direct-explanation edge."""
    if len(rows)>2000:
        return None
    if plan.get("plain"):
        plan = _resolve_plain_pair(plan, rows)
        if not plan:
            return None
    grouped={}
    for row in rows:
        if not has_public_evidence(row):
            continue
        events,unresolved=_extract(row,plan)
        if unresolved or events and not _eligible(row,plan):
            return None
        for node in events:
            grouped.setdefault(node["role"],[]).append(node)
    if not grouped:
        return None
    # Compare *all* competing certified assertions before choosing a path.
    if any(len({(n["year"],n["reason"]) for n in nodes})!=1 for nodes in grouped.values()):
        return None
    roles=("EXPANSION",) if plan["kind"]=="EXPANSION_REASON" else ("START","OPEN")
    nodes=[n for role in roles for n in grouped.get(role,())]
    by_role={n["role"]:n["year"] for n in nodes}
    if plan["years"] and (any(by_role.get(role,year)!=year for role,year in zip(roles,plan["years"]))):
        return None
    if "EXPANSION" in by_role and by_role["EXPANSION"]!=plan["decade"]:
        return None
    if "START" in by_role and "OPEN" in by_role and by_role["START"]>by_role["OPEN"]:
        return None
    by_record={}
    for n in nodes:
        key=n["record"]["knowledge_id"]
        by_record.setdefault(key,[]).append(n)
    evidence=[]
    for key,items in by_record.items():
        row=items[0]["record"]
        refs=[{"knowledge_id":key,"revision":row["revision"]}]
        if not confirm(row["entity_id"],row["topic_id"],{"claim_ids":[key],"claim_revisions":refs}):
            return None
        evidence.append({"entity_id":row["entity_id"],"subject":plan["site"],"claim_key":row["topic_id"],
             "claim_slot":"temporal:"+",".join(dict.fromkeys(n["role"] for n in items)),
             "fact":" ".join(dict.fromkeys(n["text"] for n in items)),
             "source":"HDVIA Verified Knowledge Warehouse","confidence":"MEDIUM",
             "status":"VERIFIED","claim_ids":[key],"claim_revisions":refs,"source_urls":row["sources"],
             "event_year":items[0]["year"] if len({n["year"] for n in items})==1 else None})
    labels={"START":"năm khởi công","OPEN":"năm khánh thành","EXPANSION":"lý do mở rộng"}
    missing=[labels[role] for role in roles if role not in by_role]
    delta=by_role["OPEN"]-by_role["START"] if not missing and len(roles)==2 else None
    lines=list(dict.fromkeys(e["fact"] for e in evidence))
    if delta is not None and plan["kind"]=="DIFFERENCE":
        lines.append(f"Hai mốc năm cách nhau {delta} năm (chênh lệch năm dương lịch, không phải thời lượng chính xác đến ngày).")
    if missing:
        lines.append("Chưa đủ chứng cứ về "+", ".join(missing)+".")
    verified=not missing
    context = _historical_context(plan, rows, evidence) if verified else None
    if context:
        lines[0] += " " + context["context"]
    return {**({"reviewed_presentation":context} if context else {}), "answer":"\n".join(lines),"confidence":"MEDIUM","data_status":"VERIFIED" if verified else "PARTIAL",
            "knowledge_evidence":evidence,"sources":list(dict.fromkeys(e["source"] for e in evidence)),
            "answer_scope_gaps":missing,"scope_incomplete":not verified,
            "temporal_reasoning":{"events":[{"role":role,"year":by_role[role]} for role in roles if role in by_role],
                "calendar_year_difference":delta,"inferred_cause":False,"explicit_expansion_reason":plan["kind"]=="EXPANSION_REASON",
                "edge":"CALENDAR_ORDER" if delta is not None else "EXPLICIT_SOURCE" if verified else "INCOMPLETE"},
            "cognition":{"action":"LOOKUP","topics":["topic:12"],"scope_mode":"TEMPORAL_GRAPH",
                "fulfilled":len(by_role),"total":len(roles),"complete":verified,
                "coverage":[{"entity_id":plan["entity"]["entity_id"],"subject":plan["site"],
                 "topic_id":"topic:12","label":labels[role],"status":"AVAILABLE" if role in by_role else "MISSING",
                 "fact_count":len(grouped.get(role,[])),"conflict_count":0} for role in roles],
                "synthesis":{"facts":len(evidence),"conflicts":0,"layout":"TEMPORAL_GRAPH"}}}
