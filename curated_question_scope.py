"""Read-only matching for independently reviewed, complete, stable Q&A.

Only the existing ledger writer can provide a contract. Its digest detects
drift, not authority. No question, URL or verdict comes from client metadata.
"""
from datetime import date
from hashlib import sha256
import json
import re
import unicodedata
from urllib.parse import urlsplit

from knowledge_claims import (claim_citations, has_public_evidence,
                              requires_curator_review, validate_ledger_record)
from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import reviewed_question_key

VERSION = "stable-curator-answer-v1"
RIGHTS = "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
SCOPES = {"HISTORY": "topic:09", "GEOGRAPHY": "topic:01", "CULTURE": "topic:18",
          "FOOD": "topic:26", "TOURISM": "topic:36"}
LIVE = re.compile(r"\b(hom nay|hien tai|an toan|di ung|gia ve|lich trinh|duong di|thoi tiet|"
                  r"mo cua|khoang cach|chi duong|bao gia|dat cho|tu van|canh bao|dong cua|"
                  r"ngay mai|gio hoat dong|suc khoe|thuoc chua|ruou|bia|thuoc la)\b")


def _fold(key):
    return ''.join(ch for ch in unicodedata.normalize("NFD", key.replace("đ", "d"))
                   if not unicodedata.combining(ch))


def binding(row, forms):
    data = [VERSION, forms, *[row.get(k) for k in (
        "knowledge_id", "revision", "origin_candidate_ids", "entity_id", "entity",
        "domain", "topic_id", "scope", "question", "value", "sources", "provenance")]]
    if "answer_scope" in row:
        data.append(row["answer_scope"])
    return sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def valid_contract(row):
    try:
        validate_ledger_record(row)
        if "answer_scope" in row and row["answer_scope"] != "REVIEWED_QUESTION_ONLY":
            return False
        check = row["answer_review"]
        forms = check["equivalent_questions"]
        if (check["version"] != VERSION or check["complete"] is not True
                or check["independently_checked"] is not True or requires_curator_review(check)
                or not isinstance(forms, list) or len(forms) > 8
                or row["domain"] not in SCOPES or row["topic_id"] != SCOPES[row["domain"]]
                or row.get("related_entity_id") or row.get("valid_to")
                or row["publication_authorized"] is not True
                or row["publication_status"] != "APPROVED_FOR_PUBLICATION"
                or row["curator_approved_for_publication"] is not True
                or row["identity_resolution_status"] != "SAME_ENTITY_CONFIRMED"
                or row["rights_status"] != RIGHTS or not row["origin_candidate_ids"]
                or not isinstance(row["scope"], str) or not row["scope"].strip()
                or not row["entity"] or not row["value"] or not has_public_evidence(row)
                or check["binding"] != binding(row, forms)):
            return False
        keys = [reviewed_question_key(q) for q in [row["question"], *forms]]
        name = reviewed_question_key(row["entity"])
        if (not name or len(set(keys)) != len(keys) or any(not key or (name not in key and not (key.isascii() and _fold(name) in key))
                or LIVE.search(_fold(key)) for key in keys) or LIVE.search(_fold(row["value"].casefold()))):
            return False
        citations = claim_citations(row)
        if (not citations or len(citations) != len(row["sources"]) or len(citations) != len(row["provenance"])
                or any(item.get(flag) for item in (row, *citations)
                       for flag in ("reference_only", "synthetic", "fixture_only", "manual_hold"))):
            return False
        for c in citations:
            host = urlsplit(c["url"]).hostname
            if (not (host.endswith(".gov.vn") or host == "whc.unesco.org")
                    or c["review_method"] != "PUBLISHER_PAGE_TEXT"
                    or c["rights_status"] != RIGHTS or type(c["revision"]) is not int
                    or any(c[k] != row[k] for k in ("entity_id", "topic_id", "revision", "status"))
                    or date.fromisoformat(c["accessed_at"]) > date.today()):
                return False
        return True
    except (AttributeError, ValueError, KeyError, TypeError):
        return False


def _construction_dates(query, base, row, answer):
    """Resolve only explicit dates with a single bound subject and a complete interval."""
    from answer_requirements import requested_details, unsupported_details
    if (row["domain"] != "HISTORY" or base.get("data_status") != "UNKNOWN"
            or base.get("intent") not in {"GENERAL_QA", "HISTORY"}
            or base.get("knowledge_evidence") or not base.get("scope_incomplete")):
        return False
    # A year belonging to the city, another building, or a source citation
    # must not count as a year for the requested construction project.
    fact = re.match(r"([^.,?!\d]{3,100}) được khởi công năm ([1-9]\d{3}) và hoàn thành năm ([1-9]\d{3})\.",
                    row["value"])
    if not fact or not int(fact[2]) <= int(fact[3]) <= date.today().year:
        return False
    title = _fold(fact[1].casefold())
    if (not title.endswith(" " + _fold(row["entity"].casefold()))
            or not _fold(reviewed_question_key(query)).startswith(title + " ")):
        return False
    required = requested_details(query)
    return (bool(required) and set(required) <= {"start_date", "completion_date"}
            and base.get("answer_scope_gaps") == unsupported_details(required, [], question=query)
            and not unsupported_details(required, answer["knowledge_evidence"], question=query))


def select(query, base, rows, confirm):
    """Only answer a full, reviewed wording. Never concatenate adjacent facts."""
    key = reviewed_question_key(query)
    if (not key or len(key.split()) < 4 or base.get("ok") is not True
            or base.get("data_status") not in {"UNKNOWN", "PARTIAL"}
            or base.get("intent") not in {*SCOPES, "GUIDE_SCRIPT", "GENERAL_QA", "DESTINATION", "NATURE", "RELIGION"}
            or base.get("operational_evidence") or base.get("route_alternatives")
            or (base.get("cognition") or {}).get("synthesis", {}).get("conflicts")):
        return None
    matches = []
    folded = set()
    for row in rows:
        forms = (row.get("answer_review") or {}).get("equivalent_questions", [])
        questions = [row.get("question"), *forms]
        if key.isascii() and any(key == _fold(reviewed_question_key(q)) for q in questions):
            folded.add(row["knowledge_id"])
        if any(key == reviewed_question_key(q) for q in questions):
            matches.append(row)
    if len(folded) > 1 or len(matches) != 1 or not valid_contract(matches[0]):
        return None
    row = matches[0]
    # A place name containing a temple marker can be classified as a faith
    # question. Only an exact, attested historical naming question belongs here.
    if base.get("intent") == "RELIGION" and (
            row["domain"] != "HISTORY" or base["data_status"] != "UNKNOWN"
            or not re.search(r"\bdat ten\b|^ten .{1,120}\bdo ai dat\b", _fold(key))):
        return None
    allowed = (row["value"], row["value"] + " (phạm vi: " + row["scope"] + ").")
    if any(e.get("claim_ids") != [row["knowledge_id"]] or e.get("fact") not in allowed
           or e.get("claim_revisions") != [{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
           or e.get("entity_id") != row["entity_id"] or e.get("claim_key") != row["topic_id"]
           or e.get("status") != "VERIFIED" or e.get("source_urls") != row["sources"]
           for e in base.get("knowledge_evidence") or ()):
        return None
    result = reviewed_answer(row)
    if not traceable(result, row):
        return None
    if (base.get("answer_scope_gaps") or base.get("scope_incomplete")) and not _construction_dates(
            query, base, row, result):
        return None
    if not confirm(row["entity_id"], row["topic_id"], result["knowledge_evidence"][0]):
        return None
    keep = ("ok", "query", "intent", "intents", "places", "routing", "query_contract",
            "knowledge_input_diagnostics", "subjects")
    return {**{k: base[k] for k in keep if k in base}, **result,
            "scope_resolution": {"state": "CURATOR_CHECKED_COMPLETE_QUESTION",
                                 "new_identity_created": False},
            "predicted_questions": [], "knowledge_enrichment": None, "self_healing": None}


def reviewed_dish(query, engine):
    """A stable, exact dish request can precede a generic travel reference."""
    import os
    from knowledge_layer import load_typed_claims, shared_knowledge_authority
    from knowledge_ledger import LedgerUnavailable
    from conversation_engine import _published_cognition_enabled
    if (os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or not _published_cognition_enabled() or not shared_knowledge_authority()
            or not (key := reviewed_question_key(query)) or LIVE.search(_fold(key))):
        return None
    try:
        rec = engine.recognition(query)
        if (rec.get("ambiguities") or rec.get("unresolved_specific")
                or rec.get("unresolved_geographic_mentions") or rec.get("purpose") != "LOOKUP"
                or len(rec["entities"]) != 1 or rec["entities"][0].get("entity_type") != "FOOD"):
            return None
        entity = rec["entities"][0]
        if entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
            return None
        candidates = [row for row in load_typed_claims()
                      if row.get("entity_id") == entity.get("entity_id") and row.get("domain") == "FOOD"
                      and row.get("answer_scope") == "REVIEWED_QUESTION_ONLY" and valid_contract(row)
                      and any(key == reviewed_question_key(q) for q in
                              [row["question"], *row["answer_review"]["equivalent_questions"]])]
        if len(candidates) == 1:
            result = engine.answer(query, allow_inline_research=False)
            if (result.get("intent") == "FOOD" and traceable(result, candidates[0])
                    and not result.get("answer_scope_gaps") and not result.get("scope_incomplete")):
                return result
    except (LedgerUnavailable, AttributeError, TypeError, ValueError, KeyError, OSError, RuntimeError):
        return None
    return None


def prefer_scoped_answer(query, base, rows, confirm):
    """Use the precise reviewed answer instead of a linked, broader profile.

    A curator may link a compatible profile to one exact contract. Every
    displayed fact must carry the same link at the current revision. No
    fuzzy matching, generic override, conflict resolution or gap removal.
    """
    evidence = base.get("knowledge_evidence")
    if (base.get("ok") is not True or base.get("data_status") not in {"VERIFIED", "PARTIAL"}
            or not evidence or base.get("answer_scope_gaps") or base.get("scope_incomplete")
            or base.get("operational_evidence") or base.get("route_alternatives")
            or base.get("conflicts") or base.get("conflict_count")
            or (base.get("cognition") or {}).get("synthesis", {}).get("conflicts")
            or base.get("intent") not in {"FOOD", "HISTORY", "CULTURE", "GENERAL_QA"}):
        return None
    refs = [ref for e in evidence for ref in e.get("claim_revisions", ())]
    if not refs or len(refs) != len(evidence):
        return None
    ids = {ref["knowledge_id"] for ref in refs}
    profiles = {p["knowledge_id"]: p for p in rows if p.get("knowledge_id") in ids}
    if any(not p.get("narrow_answer_binding") for p in profiles.values()) or profiles.keys() != ids:
        return None
    key = reviewed_question_key(query)
    if not key or LIVE.search(_fold(key)):
        return None
    matches = []
    for row in rows:
        forms = [row.get("question"), *(row.get("answer_review") or {}).get("equivalent_questions", ())]
        keys = {reviewed_question_key(q) for q in forms}
        if key in keys or (key.isascii() and key in {_fold(k) for k in keys}):
            matches.append(row)
    if len(matches) != 1:
        return None
    row, = matches
    if (not valid_contract(row) or row.get("answer_scope") != "REVIEWED_QUESTION_ONLY"
            or key not in {reviewed_question_key(q) for q in
                           [row["question"], *row["answer_review"]["equivalent_questions"]]}):
        return None
    for e in evidence:
        if len(e.get("claim_revisions", ())) != 1:
            return None
        ref = e["claim_revisions"][0]
        p = profiles[ref["knowledge_id"]]
        if (p["narrow_answer_binding"] != row["answer_review"]["binding"]
                or p.get("publication_authorized") is not True or p.get("related_entity_id")
                or p.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or p.get("entity_id") != row["entity_id"] or p.get("entity") != row["entity"]
                or e.get("entity_id") != p["entity_id"] or e.get("claim_key") != p["topic_id"]
                or e.get("claim_ids") != [p["knowledge_id"]] or e.get("status") != "VERIFIED"
                or e.get("fact") != p["value"] or ref.get("revision") != p["revision"]
                or not has_public_evidence(p) or e.get("source_urls") != p["sources"]
                or not confirm(p["entity_id"], p["topic_id"], e)):
            return None
    answer = reviewed_answer(row)
    if not traceable(answer, row) or not confirm(row["entity_id"], row["topic_id"], answer["knowledge_evidence"][0]):
        return None
    keep = ("ok", "query", "intent", "intents", "places", "routing", "query_contract",
            "knowledge_input_diagnostics", "subjects")
    return {**{k: base[k] for k in keep if k in base}, **answer,
            "scope_resolution": {"state": "CURATOR_CHECKED_COMPLETE_QUESTION", "new_identity_created": False},
            "predicted_questions": [], "knowledge_enrichment": None, "self_healing": None}


def prefer_active_profile(query, base):
    """Apply the same selection to both the web fast path and core lookup."""
    import os
    from knowledge_layer import load_typed_claims, shared_knowledge_authority
    from knowledge_sync_engine import confirm_cognition_selection
    from conversation_engine import _published_cognition_enabled
    try:
        if (not base.get("knowledge_evidence") or os.getenv("HDVIA_AUTOMATION_STOP") != "0"
                or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
                or not _published_cognition_enabled() or not shared_knowledge_authority()
                or not all(len(e.get("claim_ids", [])) == 1 and e["claim_ids"][0].startswith("typed-v3:")
                           for e in base["knowledge_evidence"])):
            return None
        return prefer_scoped_answer(query, base, load_typed_claims(), confirm_cognition_selection)
    except (AttributeError, ValueError, TypeError, KeyError, OSError, RuntimeError):
        return None
