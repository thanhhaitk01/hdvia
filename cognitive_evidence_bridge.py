"""Bounded bridge between typed knowledge synthesis and cognitive review.
No network, raw query retention, model calls or knowledge publication.
"""
import re
import unicodedata
from collections import defaultdict
from knowledge_claims import RELATION_TYPES, public_source_url

def normalized(text):
    s = unicodedata.normalize("NFD", str(text or "").casefold()).replace("đ", "d")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[a-z0-9]+", s))

def explanation_alias_candidates(text):
    """Explicit Vietnamese question frames; preserve all target tokens.

    This is not semantic similarity, topic inference or evidence approval.
    """
    q = normalized(text)
    candidates = []
    for prefix in ("vi sao ", "tai sao ", "nguyen nhan nao khien "):
        if q.startswith(prefix):
            candidates.append("phan tich nguyen nhan " + q[len(prefix):])
    for aspect in ("y nghia", "gia tri", "qua trinh"):
        prefix = "giai thich " + aspect + " "
        if q.startswith(prefix):
            candidates.append("phan tich " + aspect + " " + q[len(prefix):])
        prefix = aspect + " "
        if q.startswith(prefix):
            suffixes = (" la gi",) if aspect != "qua trinh" else (" dien ra nhu the nao", " nhu the nao")
            for suffix in suffixes:
                if q.endswith(suffix):
                    target = q[len(prefix):-len(suffix)].strip()
                    if target:
                        candidates.append("phan tich " + aspect + " " + target)
                    break
    return tuple(dict.fromkeys(candidates))


def reviewed_explanation_key(text, approved_keys):
    q = normalized(text)
    approved = {k for k in approved_keys if isinstance(k, str) and k == normalized(k)}
    if q in approved:
        return q
    matches = [key for key in explanation_alias_candidates(q) if key in approved]
    return matches[0] if len(matches) == 1 else None

def rows(v):
    return v if isinstance(v, list) else []

def mapping(v):
    return v if isinstance(v, dict) else {}

def exact_claim_revisions(fact):
    """Require a one-to-one mapping. Never coerce bool, floats or numeric strings."""
    ids = rows(fact.get("claim_ids"))
    refs = rows(fact.get("claim_revisions"))
    if (not ids or len(ids) != len(refs)
            or not all(isinstance(k, str) and k.strip() and len(k) <= 160 for k in ids)
            or len(set(ids)) != len(ids)):
        return None
    versions = {}
    for ref in refs:
        kid, rev = mapping(ref).get("knowledge_id"), mapping(ref).get("revision")
        if (not isinstance(kid, str) or kid in versions or type(rev) is not int
                or not 1 <= rev <= 2147483647):
            return None
        versions[kid] = rev
    return versions if versions.keys() == set(ids) else None


def _inconsistent_scopes(evidence, year):
    """Index conflicts once. Preserve different excerpts from one revision."""
    if year is not None:
        from knowledge_cognition import HISTORICAL_EVENT_TOPICS
    invalid, prior, conflicts = set(), {}, set()
    for key, facts in evidence.items():
        dated = year is not None and key[1].split("/", 1)[0] in HISTORICAL_EVENT_TOPICS
        seen = set()
        for fact in facts:
            ids = fact["claim_ids"]
            event = fact.get("event_year")
            if dated and (type(event) is not int or str(event) != year):
                invalid.add(key)
            # A repeated fact is still one fact, even with reordered sources.
            signature = (" ".join(fact["fact"].split()), str(event), frozenset(ids))
            if signature in seen or len(set(ids)) != len(ids):
                invalid.add(key)
            seen.add(signature)
            # Older response envelopes omit revisions. Never infer a version
            # from them or treat a malformed explicit list as an omission.
            if "claim_revisions" not in fact:
                continue
            versions = exact_claim_revisions(fact)
            if versions is None:
                invalid.add(key)
                continue
            for kid, rev in versions.items():
                if prior.setdefault(kid, rev) != rev:
                    conflicts.add(kid)
    if conflicts:
        invalid.update(key for key, facts in evidence.items()
                       if any(conflicts.intersection(f["claim_ids"]) for f in facts))
    return invalid


def typed_review(result):
    """Review actual entity/facet matrix. Traceability is not verified truth."""
    result = mapping(result)
    cognition = mapping(result.get("cognition"))
    unresolved = mapping(result.get("scope_resolution")).get("state") == "UNRESOLVED_IDENTITY"
    if not cognition:
        return {"status": "NOT_APPLICABLE", "learning_candidates": [],
                **({"identity_scope_unresolved": True} if unresolved else {})}
    action = cognition.get("action")
    evidence = defaultdict(list)
    for e in rows(result.get("knowledge_evidence")):
        if not isinstance(e, dict):
            continue
        eid, topic = e.get("entity_id"), e.get("claim_key")
        if not isinstance(eid, str) or not isinstance(topic, str):
            continue
        ids, urls = rows(e.get("claim_ids")), rows(e.get("source_urls"))
        if (e.get("background_only") or e.get("regional_context_only")
                or e.get("status") != "VERIFIED"
                or not isinstance(e.get("fact"), str) or not e["fact"].strip()
                or e.get("source") != "HDVIA Verified Knowledge Warehouse"
                or not ids or not all(isinstance(x, str) and x.strip() for x in ids)
                or not urls or not all(public_source_url(x) for x in urls)):
            continue
        evidence[eid, topic].append(e)
    invalid = _inconsistent_scopes(evidence, cognition.get("requested_year"))
    matrix, gaps = [], []
    seen = set()
    raw_matrix = rows(cognition.get("coverage"))
    for item in raw_matrix[:256]:
        if not isinstance(item, dict):
            continue
        eid, topic = item.get("entity_id"), item.get("topic_id")
        if not isinstance(eid, str) or not isinstance(topic, str) or not eid or not topic:
            continue
        key = eid, topic
        if key in seen:
            matrix.append({"entity_id": eid, "topic_id": topic, "state": "DUPLICATE_SCOPE"})
            continue
        seen.add(key)
        state = item.get("status")
        conflict = item.get("conflict_count", 0)
        linked = evidence.get(key, [])
        if topic == "explanation" and action == "EXPLAIN":
            linked = [e for (subject, _), es in evidence.items() if subject == eid for e in es
                      if e.get("claim_slot") in ("CAUSE","PROCESS","SIGNIFICANCE") and e.get("target_key")]
        elif topic == "relation" and action == "RELATION":
            other = item.get("related_entity_id")
            pair = {eid, other} if isinstance(other, str) and other != eid else set()
            linked = [e for es in evidence.values() for e in es
                      if pair and isinstance(e.get("related_entity_id"), str)
                      and {e.get("entity_id"), e.get("related_entity_id")} == pair
                      and isinstance(e.get("relation_type"), str)
                      and e.get("relation_type") in RELATION_TYPES]
        if state in ("CONFLICT", "PARTIAL_CONFLICT") or (type(conflict) is int and conflict > 0):
            status = "CONFLICT"
        elif any((e["entity_id"], e["claim_key"]) in invalid for e in linked):
            status = "SOURCE_UNCONFIRMED"
        elif (item.get("unconfirmed_fact_count", 0) != 0
              or type(conflict) is not int or conflict < 0):
            status = "PARTIAL_TRACEABLE" if linked else "SOURCE_UNCONFIRMED"
        elif linked and state == "AVAILABLE":
            # Check explicit counts when the producer supplies them. Legacy
            # matrices may omit a count, but cannot inflate one.
            count = item.get("fact_count", len(linked))
            status = ("TRACEABLE" if type(count) is int and count == len(linked)
                      else "SOURCE_UNCONFIRMED")
        elif linked and state == "PARTIAL":
            status = "PARTIAL_TRACEABLE"
        elif state in ("AVAILABLE", "PARTIAL"):
            status = "SOURCE_UNCONFIRMED"
        else:
            status = "MISSING"
        matrix.append({"entity_id": eid, "topic_id": topic, "state": status})
        if status != "TRACEABLE" and re.fullmatch(r"[A-Za-z0-9_:/.-]{1,160}", eid) and re.fullmatch(r"[A-Za-z0-9_:/.-]{1,160}", topic):
            gaps.append({"entity_id": eid, "topic_id": topic, "reason": status,
                         "publication_policy": "REVIEW_REQUIRED",
                         "publication_authorized": False})
    total = cognition.get("total")
    complete = (not unresolved and not cognition.get("time_scope_unresolved")
                and type(total) is int and total > 0 and total == len(matrix) == len(raw_matrix)
                and all(row["state"] == "TRACEABLE" for row in matrix)
                and cognition.get("complete") is True
                and result.get("data_status") == "VERIFIED"
                and type(cognition.get("fulfilled", total)) is int
                and cognition.get("fulfilled", total) == total)
    temporal_scope = {}
    if cognition.get("time_scope_unresolved"):
        temporal_scope["time_scope_unresolved"] = True
    if cognition.get("requested_year") is not None:
        temporal_scope["requested_year"] = cognition["requested_year"]
    return {"status": "TRACEABLE_SCOPE" if complete else "NEEDS_REVIEW",
            **temporal_scope,
            "action": action if action in ("LOOKUP","COMPARE","GUIDE_SCRIPT","RELATION","EXPLAIN") else "OTHER",
            **({"identity_scope_unresolved": True} if unresolved else {}),
            "matrix": matrix, "learning_candidates": [] if unresolved else gaps,
            "verified_truth": False, "provider_calls": 0}



def guide_evidence_scope_traceable(result, typed=None):
    """Shared evidence-only boundary for an explicitly incomplete guide draft.

    This does not certify rendered text, subject recognition, semantic quality,
    delivery, publication or the completion of any research task.
    """
    result=mapping(result)
    cognition=mapping(result.get("cognition"))
    if (cognition.get("action")!="GUIDE_SCRIPT"
            or str(result.get("data_status") or "").upper()!="PARTIAL"
            or cognition.get("complete") is not False
            or result.get("ok") is False
            or result.get("scope_incomplete") is True
            or result.get("answer_scope_gaps")):
        return False
    typed=typed_review(result) if typed is None else typed
    if typed.get("identity_scope_unresolved") or typed.get("time_scope_unresolved"):
        return False
    matrix=rows(typed.get("matrix"))
    total=cognition.get("total")
    coverage=cognition.get("coverage")
    return (type(total) is int and total>0
            and isinstance(coverage,list) and len(coverage)==len(matrix)==total
            and type(cognition.get("fulfilled")) is int and cognition["fulfilled"]==total
            and all(row["state"]=="TRACEABLE" for row in matrix)
            and not typed.get("learning_candidates"))
