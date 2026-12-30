"""Evidence-bound content decisions. Never fetch sources or award style points.

An accepted observation is supported by a matching published revision. It is not an
independent certification of the source or authorization to publish anything.
"""
import re
import unicodedata

from knowledge_claims import explicit_topic_id, public_source_url, requires_curator_review
from source_freshness import temporal_status

# The expected question domain, not a keyword in the visible text, constrains
# the primary scope. Linked topics can contribute to a multi-facet answer.
_TOPIC_ROOTS = {
    "GEOGRAPHY": (1, 2, 3, 4, 5, 6, 7, 8, 14, 34),
    "HISTORY": (9, 10, 11, 12, 13, 16),
    "PEOPLE": (15, 17), "CULTURE": (16, 17, 18, 19, 20, 21, 22, 23, 24, 25),
    "RELIGION": (20, 21), "FESTIVAL": (19,), "EVENT": (12, 19),
    "FOOD": (26,), "ARCHITECTURE": (27,), "ECONOMY": (25, 28, 29, 30),
    "TOURISM": (3, 36, 37, 38, 39, 40), "ROUTE": (33, 40),
    "PERSON": (15,), "POPULATION": (31,), "DESTINATION": (36, 37, 38),
    "SERVICE": (39,), "TRANSPORT": (33, 40), "WEATHER": (3,),
}


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _list(value):
    return value if isinstance(value, list) else []


def _revisions(row):
    ids, versions = _list(row.get("claim_ids")), _list(row.get("claim_revisions"))
    if not ids or not all(_text(k) for k in ids) or len(set(ids)) != len(ids):
        return None
    if len(ids) != len(versions):
        return None
    refs = {}
    for item in versions:
        if not isinstance(item, dict):
            return None
        key, version = item.get("knowledge_id"), item.get("revision")
        if not _text(key) or key in refs or type(version) is not int or version < 1:
            return None
        refs[key] = version
    return refs if set(refs) == set(ids) else None


def _bound_text(answer, rows, labels=None):
    """Consume exact visible claims and controlled section headings only.

    Never give a matching quote credit for a contradictory prefix, suffix,
    unrelated figure, or unsupported sentence. Paraphrases need review.
    """
    from knowledge_cognition import BY_ID
    def wording(value):
        value = _text(value)
        return re.sub(r"\b(xây(?: dựng)?|trùng tu|khởi công|hoàn thành) vào năm (\d{1,4})\b",
                      r"\1 năm \2", value)

    text = wording(answer)
    labels = labels or {}
    pending = list(rows)
    active_subject = None
    while text and pending:
        text = text.lstrip(" •*")
        for row in sorted(pending, key=lambda item: len(item["fact"]), reverse=True):
            subject, topic = _text(row["subject"]), row["claim_key"]
            rest = text
            if rest.startswith(subject + ":"):
                rest = rest[len(subject) + 1:].lstrip(" •*")
            elif active_subject and active_subject != subject:
                continue
            display_label = labels.get(topic) or (BY_ID[topic][1] if topic in BY_ID else "")
            if display_label and rest.startswith(label := _text(display_label) + ":"):
                rest = rest[len(label):].lstrip(" •*")
            fact = wording(row["fact"])
            if not rest.startswith(fact) or (fact[-1].isalnum() and rest[len(fact):][:1].isalnum()):
                continue
            active_subject = subject
            pending.remove(row)
            text = rest[len(fact):].lstrip(" .")
            break
        else:
            return False
    return not text and not pending


def _assess_pair(query, result, instant):
    from knowledge_recognition import recognize
    from knowledge_synthesis import direct_relation_assertion, requested_relation_kind, reviewed_pair_links, scoped_excerpt_text
    from qa.frozen_answer_scope import frozen_selection, review_claims

    kind = requested_relation_kind(query)
    identified = recognize(query)
    entities = identified["entities"]
    if (not kind or len(entities) != 2 or identified["ambiguities"] or identified["unresolved_specific"]
            or result.get("data_status") != "VERIFIED" or requires_curator_review(result)
            or result.get("sources") != ["HDVIA Verified Knowledge Warehouse"]):
        return "relationship_scope_unresolved"
    left, right = entities
    a, b = left["entity_id"], right["entity_id"]
    claims = review_claims()
    years = re.findall(r"\bnăm (\d{1,4})\b", _text(query))
    if len(years) > 1:
        return "relationship_time_unresolved"
    links, conflicts = reviewed_pair_links(claims.values(), a, b, years[0] if years else None, now=instant)
    links = [link for link in links if link["entity_id"] == a and link["relation_type"] == kind
             and direct_relation_assertion(link["fact"], kind, left, right)]
    evidence = _list(result.get("knowledge_evidence"))
    if conflicts or len(links) != 1 or len(evidence) != 1:
        return "relationship_edge_missing_or_conflicting"
    link, row = links[0], evidence[0]
    subject = left["name"]
    refs = link["claim_revisions"]
    if (not isinstance(row, dict) or _revisions(row) is None or row.get("status") != "VERIFIED"
            or row.get("subject") != subject or row.get("claim_key") != link["topic_id"]
            or any(row.get(field) != value for field, value in link.items())
            or any(scope["revision"] is None
                   or frozen_selection(scope["entity_id"], scope["topic_id"],
                                       [{"knowledge_id": scope["knowledge_id"], "revision": scope["revision"]}]) is False
                   or claims[scope["knowledge_id"]].get("entity") != subject
                   for scope in link["claim_scopes"])
            or not refs or not link["source_urls"]):
        return "relationship_revision_mismatch"
    if _text(result.get("answer")) != _text(subject + ": " + scoped_excerpt_text(link).rstrip(".") + "."):
        return "answer_not_bound_to_evidence"
    return None


def assess_evidence(query, domain, result, layer, instant):
    """Return a specific blocking reason or None. No fallback to keyword grading."""
    from qa.frozen_answer_scope import matches_review_evidence
    if layer == "DYNAMIC_OR_OPERATIONAL":
        from qa.operational_evidence import assess_operation
        return assess_operation(query, domain, result, instant)
    if layer == "MEDIA_REVIEW":
        from qa.media_assessment import assess_media
        return assess_media(query, result, instant)
    if domain == "RELATIONSHIPS" and (result.get("cognition") or {}).get("action") == "RELATION":
        return _assess_pair(query, result, instant)
    rows = _list(result.get("knowledge_evidence"))
    if not rows:
        return "evidence_missing"
    if result.get("data_status") not in ("VERIFIED", "LIVE") or requires_curator_review(result):
        return "evidence_unconfirmed"
    if result.get("conflicts") or result.get("conflict_count"):
        return "evidence_conflict"
    sources = _list(result.get("sources"))
    warehouse = "HDVIA Verified Knowledge Warehouse"
    if not sources or not all(url == warehouse or public_source_url(url) for url in sources):
        return "evidence_source_missing"
    if result.get("cognition"):
        from cognitive_evidence_bridge import typed_review
        review = typed_review(result)
        if (review["status"] != "TRACEABLE_SCOPE" or review.get("time_scope_unresolved")
                or result["cognition"].get("causal_scope_unresolved")):
            return "evidence_coverage_incomplete"
    subjects = _list(result.get("subjects")) or _list(result.get("places"))
    expected = {(s.get("entity_id"), _text(s.get("name"))) for s in subjects
                if isinstance(s, dict) and _text(s.get("entity_id")) and _text(s.get("name"))}
    if not expected or len(expected) != len(subjects):
        return "evidence_subject_missing"
    distinct, topics, seen, linked = set(), set(), {}, set()
    for row in rows:
        if not isinstance(row, dict) or row.get("status") != "VERIFIED":
            return "evidence_unconfirmed"
        if (requires_curator_review(row) or row.get("background_only") or row.get("regional_context_only")
                or row.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION")
                or row.get("conflict_count") or row.get("conflicts")
                or temporal_status(row, now=instant) != "CURRENT_OR_UNDATED"):
            return "evidence_ineligible"
        if layer == "STABLE_KNOWLEDGE" and row.get("valid_to"):
            return "evidence_ineligible"
        subject, eid = _text(row.get("subject")), row.get("entity_id")
        topic, fact = row.get("claim_key"), _text(row.get("fact"))
        if not _text(eid) or (eid, subject) not in expected or not explicit_topic_id(topic) or not fact:
            return "evidence_scope_mismatch"
        distinct.add((eid, subject))
        topics.add(topic.split("/")[0])
        urls = _list(row.get("source_urls"))
        if not urls or not all(public_source_url(u) for u in urls):
            return "evidence_source_missing"
        if warehouse in sources and row.get("source") != warehouse:
            return "evidence_source_missing"
        linked.update(urls)
        versions = _revisions(row)
        if not versions:
            return "evidence_revision_missing"
        for key, rev in versions.items():
            signature = (eid, topic, rev, fact)
            if seen.setdefault(key, signature) != signature:
                return "evidence_conflict"
        if not matches_review_evidence(row, instant=instant):
            return "evidence_snapshot_mismatch"
    direct = set(sources) - {warehouse}
    if distinct != expected or (direct and linked != direct):
        return "evidence_scope_mismatch"
    from answer_focus import request_phrase
    if not all(request_phrase(query, name) for _, name in expected):
        return "evidence_subject_unresolved"
    from knowledge_recognition import recognize
    identified = recognize(query)
    resolved = {s["entity_id"] for s in identified["entities"]}
    if (identified["ambiguities"] or identified["unresolved_specific"]
            or (resolved and resolved != {eid for eid, _ in expected})):
        return "evidence_subject_unresolved"
    if resolved:
        from knowledge_cognition import plan_query

        plan = plan_query(query, identified, result.get("intent"), typed_view=(set(), {})) or {}
        jobs = {(job["entity"]["entity_id"], job["facet"]) for job in plan.get("jobs", [])
                if explicit_topic_id(job["facet"])}
        covered = {(row["entity_id"], row["claim_key"]) for row in rows}
        if len(jobs) > 1 and not jobs.issubset(covered):
            return "evidence_coverage_incomplete"
    roots = _TOPIC_ROOTS.get(domain)
    labels = {}
    if domain == "RELATIONSHIPS":
        from knowledge_cognition import local_relationship_plan
        local = local_relationship_plan(query, identified, domain)
        if not local or topics != {job["facet"] for job in local["jobs"]}:
            return "relationship_coverage_incomplete"
        labels = {job["facet"]: job["label"] for job in local["jobs"]}
        if any(not re.search(r"\b(gắn (?:với|liền)|thuộc|nằm (?:ở|tại|trong)|sống (?:ở|tại)|"
                             r"diễn ra|tổ chức|sinh (?:ở|tại)|liên quan|kết nối)\b", _text(row["fact"]))
               for row in rows):
            return "relationship_content_missing"
    if roots and not topics.issubset({f"topic:{n:02d}" for n in roots}):
        return "evidence_topic_mismatch"
    if not roots and domain not in ("GENERAL_QA", "GUIDE", "GUIDE_SCRIPT", "RELATIONSHIPS"):
        return "evidence_topic_unresolved"
    if domain == "GENERAL_QA" and topics != {"overview"}:
        return "evidence_topic_mismatch"
    if not _bound_text(result.get("answer"), rows, labels):
        return "answer_not_bound_to_evidence"
    from answer_requirements import requested_details, unsupported_details

    if unsupported_details(requested_details(query), rows):
        return "evidence_coverage_incomplete"
    return None
