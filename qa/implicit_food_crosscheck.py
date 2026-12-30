"""Optional, read-only cross-check for one implicit food follow-up.

Compare an already observed rubric result with separately supplied current rows.
Never open a ledger, alter a score, approve a source or produce a release decision.
"""
from datetime import datetime
import re
import unicodedata

from knowledge_claims import claim_source_urls, has_public_evidence
from qa.release_reference_cases import CASES, reference_followup

CASE_ID = "implicit-followup"
ENTITY = "dst:ninh-binh"
TOPIC = "topic:26"
DISPUTED = re.compile(r"[?？]|\b(?:không|chưa|chẳng|phủ nhận|có lẽ|nhầm|sai|đồn rằng)\b")


def _text(value):
    return " ".join(unicodedata.normalize("NFC",value).casefold().split()) if isinstance(value,str) else ""


def _supports(row, eligible, answer, instant):
    from qa.reference_diagnostics_v2 import _eligible
    case = CASES[CASE_ID]
    if not isinstance(row,dict) or row.get("entity_id") != ENTITY:
        return False
    if not _eligible(row, case.names[0], instant) or row.get("claim_key",TOPIC) != TOPIC:
        return False
    ids = row.get("claim_ids")
    if (not isinstance(ids,list) or not ids or not all(_text(k) for k in ids)
            or len(ids) != len(set(ids))):
        return False
    fact = _text(row.get("fact"))
    if (not fact or fact not in answer or DISPUTED.search(fact)
            or not all(re.search(r"\b" + re.escape(term) + r"\b", fact) for term in case.terms)):
        return False
    urls=set()
    for key in ids:
        found=[r for r in eligible if r.get("knowledge_id")==key]
        if len(found)!=1:
            return False
        source=found[0]
        if (source.get("entity_id")!=ENTITY or source.get("entity")!=case.names[0]
                or source.get("topic_id")!=TOPIC or source.get("domain")!="FOOD"
                or source.get("related_entity_id") or _text(source.get("value"))!=fact
                or type(source.get("revision")) is not int or source["revision"]<1
                or ("revision" in row and row["revision"] != source["revision"])
                or not has_public_evidence(source,now=instant)):
            return False
        urls.update(claim_source_urls(source))
    return bool(urls) and set(row["source_urls"])==urls


def compare(reference, current_rows, *, instant):
    """Accept only a supplied snapshot. A match does not verify rights or freshness."""
    case=CASES[CASE_ID]
    if (not isinstance(reference,dict) or reference.get("case_id")!=CASE_ID
            or not isinstance(instant,datetime) or instant.utcoffset() is None):
        raise ValueError("Expected a timed implicit food follow-up observation")
    result = dict(score_effect=False, release_authorized=False, publication_authorized=False,
                  rubric_status=reference.get("status"), review_only=True)
    if reference.get("status")!="PASS":
        return dict(result, finding="NO_PASS_TO_CHECK")
    prior=reference.get("context_observed") or {}
    observed=reference.get("observed") or {}
    if (not isinstance(prior,dict) or prior.get("names")!=list(case.names)
            or prior.get("ok") is not True or not _text(prior.get("intent"))
            or reference.get("context_question")!=case.context_question
            or reference.get("question")!=case.question
            or reference.get("effective_question")!=reference_followup(case.question,prior)):
        return dict(result, finding="CONTEXT_REVIEW")
    if not isinstance(observed,dict):
        return dict(result, finding="OBSERVATION_REVIEW")
    answer=_text(observed.get("answer"))
    if (observed.get("ok") is not True or observed.get("data_status")!="VERIFIED"
            or observed.get("intent")!=case.intent or observed.get("names")!=list(case.names)
            or not answer or len(observed["answer"])>=1200 or DISPUTED.search(answer)):
        return dict(result, finding="ANSWER_REVIEW")
    rows=observed.get("evidence")
    if not isinstance(rows,list) or not rows:
        return dict(result, finding="EVIDENCE_REVIEW")
    if not isinstance(current_rows,(list,tuple)) or not all(isinstance(r,dict) for r in current_rows):
        return dict(result, finding="NO_SUPPLIED_SNAPSHOT")
    try:
        matched=all(_supports(row,current_rows,answer,instant) for row in rows)
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
        matched=False
    return dict(result, finding="CURRENT_TEXT_LINKED" if matched else "EVIDENCE_REVIEW")
