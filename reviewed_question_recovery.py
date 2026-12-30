"""A bounded fallback for an *exact* reviewed stable question.

Only the current publication ledger is an authority. A presentation retry is
accepted only if the unchanged answer pipeline produces the exact claim and
revision. The optional active lane may select a uniquely curated question
with unambiguous existing subject identity. No fuzzy restoration, new source,
ledger mutation, or broadening of compound/operational requests.
"""
from __future__ import annotations

import re
import unicodedata
from knowledge_claims import has_public_evidence, validate_ledger_record
from knowledge_recognition import normalize
from learning_recheck import reviewed_answer, traceable

ENVELOPES=frozenset(("mot vi khach dat cau hoi", "khach dang tham quan thac mac",
                     "anh chi trong doan muon biet", "xin giai thich va cho biet nguon tham khao"))
STABLE_DOMAINS=frozenset(("DESTINATION","HERITAGE","HERITAGE_INSCRIPTION","HISTORY",
                          "ARCHITECTURE","CULTURE","RELIGION","GEOGRAPHY","PEOPLE","FOOD"))
# Explicit allowlist, never operational/calendar/incident/route/booking.
STABLE_INTENTS=frozenset(("HISTORY","CULTURE","HERITAGE","PEOPLE","RELIGION",
                          "ARCHITECTURE","TOURISM","DESTINATION","GEOGRAPHY","GENERAL_QA","FOOD"))
# No broad introduction automatically rendered from a single reviewed field.
DIRECT_DOMAINS=STABLE_DOMAINS-{"FOOD","PEOPLE"}


def reviewed_question_key(query):
    if (not isinstance(query,str) or not 0<len(query)<=400 or "\n" in query or "\r" in query
            or any(unicodedata.category(c).startswith("C") for c in query)):
        return ""
    value=" ".join(unicodedata.normalize("NFC",query).casefold().split())
    return value[:-1].rstrip() if value.endswith("?") else value


def _body(query):
    if not isinstance(query,str) or len(query)>260 or "\n" in query or "\r" in query:
        return None
    prefix,sep,body=query.partition(":")
    prefix=unicodedata.normalize("NFC",prefix.strip())
    if (not sep or not body.strip() or not prefix
            or any(not (c.isalpha() or c==" ") for c in prefix)
            or normalize(prefix,fold=True) not in ENVELOPES):
        return None
    return body.strip()


def _match(question, rows):
    key=reviewed_question_key(question)
    if not key:
        return None
    # Include competing/held records in the uniqueness check, not just
    # eligible candidates. The caller supplies the current public view.
    matches=[r for r in rows if isinstance(r,dict) and reviewed_question_key(r.get("question"))==key]
    if len(matches)!=1:
        return None
    row=matches[0]
    try:
        validate_ledger_record(row)
        if (row.get("domain") not in STABLE_DOMAINS or row.get("publication_authorized") is not True
                or row.get("publication_status")!="APPROVED_FOR_PUBLICATION"
                or type(row.get("revision")) is not int or row.get("related_entity_id")
                or not isinstance(row.get("value"),str) or not row["value"].strip()
                or not has_public_evidence(row)):
            return None
    except (TypeError,ValueError,KeyError,AttributeError):
        return None
    return row


def eligible_base(base):
    return (isinstance(base,dict) and base.get("ok") is True and base.get("data_status")=="UNKNOWN"
            and base.get("intent") in STABLE_INTENTS and not base.get("knowledge_evidence")
            and not base.get("operational_evidence") and not base.get("route_alternatives")
            and not (base.get("cognition") or {}).get("synthesis",{}).get("conflicts"))


def recover(query,base,rows,answer,*,recognize,active,confirm):
    if not eligible_base(base):
        return None
    body=_body(query)
    row=_match(body or query,rows)
    if row is None:
        return None
    if body is not None:
        result=answer(body)
        # Never pass a merely definitive but different answer through.
        if isinstance(result,dict) and result.get("ok") is True and traceable(result,row):
            return {**result,"adaptive_route":{"strategy":"REVIEWED_EXACT_QUESTION_RETRY",
                                               "previous_status":"UNKNOWN","jobs":1,
                                               "additional_plans":1,"new_identity_created":False}}
    if (not active or row["domain"] not in DIRECT_DOMAINS or row.get("topic_id")=="overview"
            or row.get("curator_approved_for_publication") is not True
            or row.get("identity_resolution_status")!="SAME_ENTITY_CONFIRMED"
            or row.get("rights_status")!="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            or not row.get("origin_candidate_ids") or not isinstance(row.get("scope"),str)
            or not row["scope"].strip() or base.get("scope_incomplete")
            or base.get("answer_scope_gaps")):
        return None
    recognition=recognize(body or query)
    entities=recognition.get("entities",())
    if (recognition.get("purpose")!="LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_geographic_mentions") or recognition.get("unresolved_specific")
            or len(entities)!=1 or entities[0].get("entity_id")!=row.get("entity_id")
            or entities[0].get("name")!=row.get("entity")):
        return None
    result=reviewed_answer(row)
    if not result or not traceable(result,row):
        return None
    evidence=result["knowledge_evidence"][0]
    if not confirm(row["entity_id"],row["topic_id"],evidence):
        return None
    merged={**base,**result,"scope_incomplete":False,"answer_scope_gaps":[],
            "knowledge_enrichment":None,"self_healing":None,
            "adaptive_route":{"strategy":"REVIEWED_EXACT_QUESTION","previous_status":"UNKNOWN",
                              "jobs":1,"additional_plans":1,"new_identity_created":False},
            "scope_resolution":{"state":"APPROVED_EXACT_REVIEWED_QUESTION_ONLY","new_identity_created":False}}
    merged.pop("cognition",None)
    return merged


def route_reviewed_inscription(query, load_rows, route):
    """Normalize only a unique, approved inscription question before public routing.

    The original web adapter may classify presentation wording before the
    native engine sees a standalone question. The ordinary bare-question
    route must itself return the same current evidence; never manufacture it.
    No context, credentials or publication changes are accepted here.
    """
    body = _body(query)
    if body is None:
        return None
    row = _match(body, load_rows())
    if row is None or row["domain"] != "HERITAGE_INSCRIPTION":
        return None
    result, error = route(body)
    if error or not isinstance(result, dict) or not traceable(result, row):
        return None
    return ({**result, "query": query, "adaptive_route": {
        "strategy": "REVIEWED_INSCRIPTION_WEB_ENVELOPE",
        "previous_status": "UNTESTED", "jobs": 1, "additional_plans": 0,
        "new_identity_created": False}}, None)
