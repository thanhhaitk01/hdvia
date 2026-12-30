"""Bounded adaptive routing for stable approved knowledge.

The base answer runs first. Only an empty UNKNOWN result is eligible. Each
alternative is independently planned, read from the existing authority and
checked by normal cognition revision confirmation. No learning, model call,
network, retry loop, or publication is authorized by a retrieval score.
"""
from datetime import date, datetime, timezone
import re
import unicodedata

from knowledge_recognition import normalize
from knowledge_claims import claim_citations, has_public_evidence, validate_ledger_record

_RANK = "di tích quốc gia đặc biệt"
_SUFFIX = re.compile(
    rf"(?P<title>.+?) được xếp hạng {_RANK} (?P<field>(?:vào )?(?:năm nào|năm mấy|khi nào|thời điểm nào)|theo quyết định nào)", re.I)
_PREFIX = re.compile(rf"quyết định nào xếp hạng (?P<title>.+?) là {_RANK}", re.I)
_BATCH = re.compile(rf"(?P<title>.+?) (?:nằm trong|được xếp trong) đợt xếp hạng {_RANK} nào", re.I)
_BAD_TITLE = re.compile(r"\b(?:hoặc|hay|không|chưa|dự kiến|thu hồi|đính chính|khác|này|đó|kia|bất kỳ)\b")
_PASSIVE = re.compile(
    r"(?P<title>[^.;!?\n]+?) được xếp hạng di tích quốc gia đặc biệt"
    r"(?: trong đợt (?P<batch>[1-9][0-9]{0,2}))? theo Quyết định (?P<number>[1-9][0-9]{0,5}/QĐ-TTg)"
    r" ngày (?P<day>[0-9]{2})/(?P<month>[0-9]{2})/(?P<year>[1-9][0-9]{3})\.")
_ACTIVE = re.compile(
    r"Ngày (?P<day>[0-9]{2})/(?P<month>[0-9]{2})/(?P<year>[1-9][0-9]{3}), Thủ tướng Chính phủ xếp hạng "
    r"(?P<title>[^.;!?\n]+?) là di tích quốc gia đặc biệt theo Quyết định (?P<number>[1-9][0-9]{0,5}/QĐ-TTg)\.")


def title_key(value):
    """NFC/case and typography only; retain diacritics, numbers, delimiters."""
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFC", value).casefold().strip()
    value = re.sub(r"\s*[-–—]\s*", " - ", value)
    return " ".join(value.split())


def parse_rank(question):
    if not isinstance(question, str) or not 0 < len(question) <= 280:
        return None
    text = " ".join(unicodedata.normalize("NFC", question).split()).rstrip("?").strip()
    match = _SUFFIX.fullmatch(text)
    field = None
    if match:
        field = "decision" if title_key(match["field"]) == "theo quyết định nào" else "year"
    elif match := _PREFIX.fullmatch(text):
        field = "decision"
    elif match := _BATCH.fullmatch(text):
        field = "batch"
    if not match:
        return None
    title = title_key(match["title"])
    if (not title or len(title) > 200 or _BAD_TITLE.search(title)
            or not re.fullmatch(r"[^\W_]+(?:[\w ,()\-]*[^\W_\)])?\)?", title)
            or not 2 <= len(normalize(title).split()) <= 28):
        return None
    return {"title": title, "field": field}


def _contains(text, word):
    return bool(word and (" " + word + " ") in (" " + text + " "))


def _locality_names(entity):
    names = set()
    for attribute in ("province", "admin_unit", "parent_destination"):
        local = title_key(entity.get(attribute))
        local = re.sub(r"^(?:tỉnh|thành phố) ", "", local)
        if local and local != title_key(entity.get("name")):
            names.add(local)
    return names


def _title_variants(value, entity):
    """Only explicitly registered parent locality suffixes may be elided.

    Never drop an island/classifier, a compound component, a year in a
    designation title, or an unregistered place.
    """
    result = {title_key(value)}
    original = title_key(value)
    for local in _locality_names(entity):
        for form in (" - " + local, " ở " + local, " tại " + local):
            if original.endswith(form):
                result.add(original[:-len(form)])
    return result


def _title_equal(requested, actual, entity):
    return bool(_title_variants(requested, entity) & _title_variants(actual, entity))


def _matches_assertion_title(requested, title, entity):
    if _title_equal(requested, title, entity):
        return True
    # A reviewed publisher's descriptive classification may wrap an exact
    # canonical site and its registered parent; no arbitrary extra subsite.
    name = title_key(entity.get("name"))
    if requested != name:
        return False
    for prefix in ("danh lam thắng cảnh ", "di tích lịch sử ", "di tích kiến trúc nghệ thuật "):
        for local in _locality_names(entity):
            if title_key(title) in {prefix + name + " ở " + local, prefix + name + " tại " + local}:
                return True
    return False


def official_title_plan(query, recognition):
    detail = parse_rank(query)
    subjects = recognition.get("entities", [])
    if (not detail or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_geographic_mentions")
            or len(subjects) != 1 or len(recognition.get("mention_spans", [])) != 1):
        return None
    entity = subjects[0]
    if (entity.get("is_geographic") is not True
            or entity.get("recognition_status") not in {"CATALOG", "NAME_REFERENCE", "ADMIN_REFERENCE"}
            or not _contains(normalize(detail["title"]), normalize(entity.get("name")))):
        return None
    # Every unresolved category marker must occur in the full title. The
    # assertion can be about this title without inventing a separate POI.
    if any(not isinstance(marker, str) or not _contains(normalize(detail["title"]), normalize(marker))
           for marker in recognition.get("unresolved_specific", [])):
        return None
    labels = {"year":"năm xếp hạng di tích quốc gia đặc biệt",
              "decision":"số quyết định xếp hạng", "batch":"đợt xếp hạng"}
    job = {"entity":entity, "facet":"topic:16", "strict":True,
           "label":labels[detail["field"]], "year":None,
           "adaptive_rank":{**detail, "query":query}}
    return {"action":"LOOKUP", "scope_mode":"EXACT_DETAIL", "duration_minutes":None,
            "topics":["topic:16"], "excluded_topics":[], "jobs":[job], "year":None,
            "strategy":"OFFICIAL_TITLE", "output_intent":"HISTORY"}


def _decision_shape(row):
    value = row.get("value")
    if not isinstance(value, str) or len(value)>600:
        return None
    value = unicodedata.normalize("NFC", value)
    return _PASSIVE.fullmatch(value) or _ACTIVE.fullmatch(value)


def _reviewed_question_matches(row, job):
    prior = parse_rank(row.get("question"))
    return bool(prior and _title_equal(job["adaptive_rank"]["title"], prior["title"], job["entity"]))


def _competing(row, job):
    match = _decision_shape(row)
    return _reviewed_question_matches(row,job) or bool(
        match and _matches_assertion_title(job["adaptive_rank"]["title"], match["title"], job["entity"]))


def rank_projection(row, job):
    """Require affirmative exact title, designation, field and dated authority."""
    from heritage_scope import _dated_decision_provenance

    entity = job["entity"]
    detail = job["adaptive_rank"]
    if (row.get("entity_id") != entity["entity_id"] or row.get("entity") != entity["name"]
            or row.get("topic_id") != "topic:16" or row.get("domain") != "HERITAGE"
            or row.get("related_entity_id") or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("curator_approved_for_publication") is not True
            or row.get("identity_resolution_status") != "SAME_ENTITY_CONFIRMED"
            or row.get("rights_status") != "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            or not isinstance(row.get("scope"), str) or not row["scope"].strip()
            or not isinstance(row.get("origin_candidate_ids"), list) or not row["origin_candidate_ids"]
            or not all(type(i) is int and i>0 for i in row["origin_candidate_ids"])
            or type(row.get("revision")) is not int
            or not _reviewed_question_matches(row,job)):
        return None
    try:
        validate_ledger_record(row)
        if not has_public_evidence(row):
            return None
        match = _decision_shape(row)
        if not match or not _matches_assertion_title(detail["title"], match["title"], entity):
            return None
        if _BAD_TITLE.search(title_key(match["title"])):
            return None
        if detail["field"] == "batch" and not match.groupdict().get("batch"):
            return None
        for key in ("claim_subject","heritage_subject"):
            if key in row and not _title_equal(row[key], match["title"], entity):
                return None
        issued = date(int(match["year"]),int(match["month"]),int(match["day"]))
        citations = claim_citations(row)
        if (not citations or len(row["sources"]) != len(set(row["sources"]))
                or any(item.get("review_method") not in {"PUBLISHER_PAGE_TEXT","PUBLISHER_PDF_VISUAL"}
                       or item.get("source") not in {"Thủ tướng Chính phủ", "Cục Di sản văn hóa",
                                                     "Cổng Thông tin điện tử Chính phủ"}
                       or not item.get("locator") for item in citations)
                or not any(item.get("source") == "Thủ tướng Chính phủ"
                           and item.get("date_issued") == issued.isoformat() for item in citations)
                or not _dated_decision_provenance(row,issued,match["number"])):
            return None
        return row["value"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def ranked_official_rows(rows, job):
    """A lower-ranked competing assertion must never be concealed by top-k."""
    from qa.hybrid_review_search import ReviewIndex

    if len(rows)>2000 or sum(_competing(row,job) for row in rows) != 1:
        return ()
    try:
        index = ReviewIndex(rows,now=datetime.now(timezone.utc),max_rows=2000)
        query=job["adaptive_rank"]["query"]
        ids={job["entity"]["entity_id"]}
        ranked = index.search(query,entity_ids=ids,method="bm25",limit=5)
        ranked += index.search(query,entity_ids=ids,method="hybrid",limit=5)
        keys={(hit.knowledge_id,hit.revision) for hit in ranked}
        return tuple(row for row in rows if (row.get("knowledge_id"),row.get("revision")) in keys)
    except (TypeError, ValueError, KeyError, RuntimeError):
        return ()


def select_plan(query, recognize):
    """Choose a bounded specialist alternative using the full question."""
    from site_event_detail import site_detail_plan

    if not isinstance(query,str) or len(query)>600:
        return None
    if ";" not in query:
        if not parse_rank(query):
            return None
        return official_title_plan(query,recognize(query))
    clauses=[part.strip() for part in query.split(";")]
    if not 2 <= len(clauses) <= 3 or any(not part or len(part)>280 for part in clauses):
        return None
    plans=[]
    for clause in clauses:
        identity=recognize(clause)
        plan=site_detail_plan(clause,identity) or official_title_plan(clause,identity)
        if not plan or len(plan.get("jobs",[]))!=1:
            return None
        plans.append(plan)
    jobs=[plan["jobs"][0] for plan in plans]
    if len({(job["entity"]["entity_id"],job["facet"]) for job in jobs})!=len(jobs):
        # Explicit conjunction of independently scoped subject/facet jobs.
        # Repeated pairs and implicit comparisons need a separate contract.
        return None
    return {"action":"LOOKUP","scope_mode":"CLAUSE","duration_minutes":None,
            "topics":list(dict.fromkeys(job["facet"] for job in jobs)),"excluded_topics":[],"jobs":jobs,
            "year":None,"strategy":"INDEPENDENT_CLAUSES","output_intent":"GENERAL_QA",
            "specialist_detail_scope":True}


def recover_empty(query, base, recognize):
    """Exactly one additional deterministic plan, not recursive answering."""
    if (base.get("data_status")!="UNKNOWN" or base.get("knowledge_evidence")
            or base.get("operational_evidence")
            or (base.get("cognition") or {}).get("synthesis",{}).get("conflicts")):
        return None
    from temporal_reasoning import temporal_plan, synthesize_temporal
    from knowledge_cognition import _typed_index, VERSION, SYNTHESIS_VERSION
    from knowledge_ledger import LedgerUnavailable
    from knowledge_sync_engine import confirm_cognition_selection
    if temporal := temporal_plan(query,recognize):
        try:
            _,index=_typed_index()
            rows=index.get((temporal["entity"]["entity_id"],"topic:12"),())
            result=synthesize_temporal(temporal, rows, confirm_cognition_selection)
        except (LedgerUnavailable,ValueError,OSError,RuntimeError,TypeError):
            return None
        if not result:
            return None
        entity=temporal["entity"]
        result["subjects"]=[{k:entity[k] for k in ("entity_id","entity_type","name")}]
        result["intent"]="HISTORY"
        result["adaptive_route"]={"strategy":"TEMPORAL_EVENT_GRAPH","previous_status":"UNKNOWN",
            "jobs":result["cognition"]["total"],"additional_plans":1,"new_identity_created":False}
        result["scope_resolution"]={"state":"REVIEWED_TEMPORAL_EVENTS_ONLY","new_identity_created":False}
        result["cognition"]["version"]=VERSION
        result["cognition"]["synthesis"]["version"]=SYNTHESIS_VERSION
        return result
    from semantic_relation_graph import semantic_plan, synthesize_semantic
    from knowledge_cognition import _typed_subject_rows
    if semantic := semantic_plan(query,recognize):
        try:
            _,index=_typed_index()
            rows=_typed_subject_rows(index,(semantic["entity"]["entity_id"],))
            result=synthesize_semantic(semantic, rows, confirm_cognition_selection)
        except (LedgerUnavailable,ValueError,OSError,RuntimeError,TypeError,KeyError):
            return None
        if not result:
            return None
        entity=semantic["entity"]
        result["subjects"]=[{k:entity[k] for k in ("entity_id","entity_type","name")}]
        result["intent"]=semantic["intent"]
        result["adaptive_route"]={"strategy":"SEMANTIC_RELATION_GRAPH","previous_status":"UNKNOWN",
            "jobs":result["cognition"]["total"],"additional_plans":1,"new_identity_created":False}
        result["scope_resolution"]={"state":"REVIEWED_SEMANTIC_RELATION_ONLY","new_identity_created":False}
        result["cognition"]["version"]=VERSION
        result["cognition"]["synthesis"]["version"]=SYNTHESIS_VERSION
        return result
    from reviewed_locality_bridge import plan as locality_plan, recover as recover_locality
    if locality := locality_plan(query,recognize):
        try:
            _,index=_typed_index()
            result=recover_locality(locality,index,recognize,confirm_cognition_selection)
        except (LedgerUnavailable,ValueError,OSError,RuntimeError,TypeError,KeyError):
            return None
        if not result:
            return None
        result["adaptive_route"]={"strategy":"REVIEWED_LOCALITY_BRIDGE","previous_status":"UNKNOWN",
            "jobs":1,"additional_plans":1,"new_identity_created":False}
        result["scope_resolution"]={"state":"EXPLICIT_REVIEWED_LOCALITY_ONLY","new_identity_created":False}
        result["cognition"]["version"]=VERSION
        result["cognition"]["synthesis"]["version"]=SYNTHESIS_VERSION
        return result
    if not (plan:=select_plan(query,recognize)):
        if base.get("intent") in {"ARCHITECTURE", "PEOPLE"} and not base.get("scope_incomplete"):
            from answer_recovery import reviewed_feature_example, reviewed_community_example
            from knowledge_layer import load_typed_claims
            intent = base["intent"]
            selector = reviewed_feature_example if intent == "ARCHITECTURE" else reviewed_community_example
            try:
                selected = selector(query, recognize(query), load_typed_claims(), confirm_cognition_selection)
            except (LedgerUnavailable, ValueError, OSError, RuntimeError, TypeError):
                return None
            if selected:
                selected["intent"] = intent
                return selected
        return None
    # An unresolved title marker or embedded title year is not permission
    # to answer a different scope. Only the exact full-title route may
    # re-evaluate the failed base scope, with a separately approved assertion.
    if base.get("scope_incomplete") and plan["strategy"] != "OFFICIAL_TITLE":
        return None
    from knowledge_cognition import synthesize
    plan["version"]=VERSION
    try:
        result=synthesize(plan)
    except (LedgerUnavailable,ValueError,OSError,RuntimeError):
        return None
    if result.get("data_status") not in {"PARTIAL","VERIFIED"} or not result.get("knowledge_evidence"):
        return None
    entities={job["entity"]["entity_id"]:job["entity"] for job in plan["jobs"]}
    result["subjects"]=[{k:entity[k] for k in ("entity_id","entity_type","name")} for entity in entities.values()]
    result["intent"]=plan["output_intent"]
    result["adaptive_route"]={"strategy":plan["strategy"],"previous_status":"UNKNOWN",
                              "jobs":len(plan["jobs"]),"additional_plans":1,
                              "new_identity_created":False}
    result["answer_scope_gaps"] = result.get("answer_scope_gaps", [])
    result["scope_incomplete"] = result["data_status"] != "VERIFIED"
    result["scope_resolution"]={"state":"REVIEWED_OFFICIAL_TITLE_ONLY" if plan["strategy"]=="OFFICIAL_TITLE"
                               else "INDEPENDENT_REVIEWED_CLAUSES","new_identity_created":False}
    return result
