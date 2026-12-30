"""HDVIA BETA 2.1 Research Brain.

Turns questions/gaps into auditable research tasks. The brain itself does not
pretend to know answers; it delegates collection to the existing acquisition
stack and records what is still unresolved.
"""
from __future__ import annotations
import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
from source_registry import source_keys_for

VERSION="2.4.2.3"
SOURCE_PLAN_SCHEMA="CURRENT_REFERENCE_PLAN_V1"

TOPIC_DOMAIN = dict(zip(
    [f"topic:{i:02d}" for i in range(1, 41)],
    ("GEOGRAPHY", "GEOGRAPHY", "WEATHER", "GEOGRAPHY", "NATURE", "NATURE",
     "NATURE", "NATURE", "HISTORY", "HISTORY", "HISTORY", "HISTORY", "HISTORY",
     "ADMIN", "HISTORY", "HISTORY", "PEOPLE", "CULTURE", "FESTIVAL",
     "RELIGION", "RELIGION", "CULTURE", "CULTURE", "CULTURE", "CULTURE",
     "FOOD", "ARCHITECTURE", "ECONOMY", "ECONOMY", "ECONOMY", "PEOPLE",
     "CURRENT", "ROUTE", "ADMIN", "ECONOMY", "TOURISM", "TOURISM", "TOURISM",
     "SERVICE", "TOURISM")
))
# These fields are derived from the current registry and reviewed reference
# inventory, not from task authority or durable claim/consumer receipts.
ADVISORY_FIELDS=("sources","reference_leads","open_data_reference_extract",
    "event_reference_leads","service_reference_leads","operational_change_references",
    "local_heritage_reference_leads","national_provincial_reference_leads",
    "historical_province_reference_leads","discovered_official_reference_leads",
    "official_historical_fact_receipts","official_heritage_catalogue_receipts",
    "national_heritage_designation_receipts","national_treasure_custody_receipts",
    "alternative_reference_plan","official_authority_review","knowledge_lifecycle",
    "temporal_refresh_policy","official_hazard_monitoring","historical_hazard_research",
    "source_plan_schema","source_intake_advice")


def refresh_research_advisory(task):
    """Recompute advice for a retained task, without changing its identity or rights.

    The new view is ephemeral; old checkpoints/receipts remain durable.
    Replanning is local and cannot authorize a new network source, bypass
    an explicit allowlist, approve publication or erase a review hold.
    """
    fresh=ResearchBrain().plan([{**task,"status":"OPEN"}],max_tasks=1)
    if len(fresh)!=1:
        raise ValueError("Retained task could not be replanned")
    view={k:v for k,v in task.items() if k not in ADVISORY_FIELDS}
    view.update({k:fresh[0][k] for k in ADVISORY_FIELDS if k in fresh[0]})
    # An explicit supervised source list is still the actual access boundary.
    # Specialized collectors use their original source contracts.
    if task.get("review_lane") or task.get("catalog_reference_review") or task.get("required_claim_scopes") is not None:
        if "sources" in task:
            view["sources"]=task["sources"]
        else:
            view.pop("sources",None)
    # A new stricter review requirement is never lost, but no permission is
    # inferred from the fresh plan. Explicit historical grants remain bounded
    # by the original task and the current access policy.
    if fresh[0].get("publication_policy")=="REVIEW_REQUIRED":
        view["publication_policy"]="REVIEW_REQUIRED"
        view["curator_approved_for_publication"]=False
    return view


# These are claim constraints, not access timestamps or source grants.
CLAIM_QUALIFIER_FIELDS = ("valid_from","valid_to","as_of","time_scope",
                          "event_year","scope","unit","claim_slot")


def claim_qualifiers(task):
    """Retain exact bounded claim constraints without inferring their meaning."""
    result={}
    for field in CLAIM_QUALIFIER_FIELDS:
        value=task.get(field)
        if value is None or value=="":
            continue
        if not ((isinstance(value,str) and value.strip() and len(value)<=500)
                or type(value) is int):
            raise ValueError("Invalid research claim qualifier")
        result[field]=value
    return result


FOLLOWUP_FIELDS = ("parent_task_id", "parent_question_id", "reason", "national_scope_id",
                   "review_only", "execution_authorized", "source_read_authorized",
                   "adaptive_generation", "required_claim_scopes", "adaptive_seen_families", "adaptive_failed_families", "followup_reason", *CLAIM_QUALIFIER_FIELDS)

def requested_claim_scopes(record):
    """Validate exact same-subject research requirements, not factual approval."""
    from knowledge_claims import explicit_topic_id
    raw = record.get("required_claim_scopes")
    if raw is None:
        return []
    entity = record.get("entity_id")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 16 or not isinstance(entity, str) or not entity:
        raise ValueError("Invalid requested claim scopes")
    topics = []
    for row in raw:
        if (not isinstance(row, dict) or set(row) != {"entity_id", "topic_id"}
                or row["entity_id"] != entity or not explicit_topic_id(row["topic_id"])):
            raise ValueError("Requested claim scope mismatch")
        if row["topic_id"] not in topics:
            topics.append(row["topic_id"])
    return [{"entity_id": entity, "topic_id": topic} for topic in sorted(topics)]


def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def tid(q): return "r:"+hashlib.sha256(str(q).strip().lower().encode()).hexdigest()[:20]

def task_identity(q: Dict[str, Any]) -> str:
    """Preserve explicit question IDs; scope generic follow-ups to their entity."""
    explicit = str(q.get("question_id") or "").strip()
    if explicit:
        return tid(explicit)
    entity_id = str(q.get("entity_id") or "").strip()
    entity = " ".join(str(q.get("entity") or "").split()).casefold()
    question = " ".join(str(q.get("question") or "").split()).casefold()
    domain = str(q.get("domain") or "GENERAL").strip().upper()
    # JSON tuple prevents ambiguous separators and keeps entity IDs case-sensitive.
    import json
    identity = [entity_id or entity, domain, question]
    scope = [str(q.get(key) or "").strip() for key in ("topic_id", "related_entity_id")]
    if any(scope):
        identity.extend(["typed-scope-v1", *scope])
    qualifiers=claim_qualifiers(q)
    if qualifiers:
        identity.extend(["qualified-scope-v1", qualifiers])
    payload = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    return "r:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


class ResearchBrain:
    VERSION=VERSION

    def answer_gap_questions(self, typed, audit, entities, *, guide_full_scope=False):
        """Convert exact public catalog gaps into bounded held research work.

        Use the validated catalog identity and typed scope, with no user text.
        Relation, explanation, ambiguous and live scopes require separate
        review. No provider access.
        """
        from knowledge_recognition import build_index, normalize
        from knowledge_cognition import BY_ID, HISTORICAL_EVENT_TOPICS
        if (typed.get("action") not in {"LOOKUP","COMPARE","GUIDE_SCRIPT"}
                or typed.get("identity_scope_unresolved") or audit.get("identity_scope_unresolved")
                or typed.get("time_scope_unresolved")
                or audit.get("missing_subject_count") or audit.get("unmapped_intent_count")
                or audit.get("focus_mismatch") or audit.get("answer_empty")):
            return []
        year = typed.get("requested_year")
        if year is not None and (not isinstance(year, str)
                or not re.fullmatch(r"[1-9][0-9]{2,3}", year)):
            return []
        matrix = typed.get("matrix") or []
        if not matrix or len(matrix)>256:
            return []
        # Exclude repeated or conflicting scope rows as a whole.
        from collections import Counter
        counts = Counter((row["entity_id"], row["topic_id"]) for row in matrix)
        index,_ = build_index()
        catalog = {}
        for entity in list(entities or [])[:32]:
            if not isinstance(entity,dict):
                continue
            eid,name=entity.get("entity_id"),entity.get("name")
            if not isinstance(eid,str) or not isinstance(name,str):
                continue
            row=index[False].get(normalize(name),{}).get(eid)
            if row and row.get("recognition_status") in {"CATALOG","NAME_REFERENCE","ADMIN_REFERENCE"}:
                catalog[eid]=row
        # Reuse the final bounded review order before applying the six-task
        # limit. The model cannot introduce identities, topics or grants.
        from deep_intelligence_review import PARENT_DIMENSION
        structure=audit.get("problem_structure") or {}
        order=structure.get("review_order") or []
        if (structure.get("planning_mode")=="BOUNDED_HYBRID_REVIEW"
                and isinstance(order,list) and all(isinstance(d,str) for d in order)):
            rank={dim:i for i,dim in enumerate(order)}
            matrix=sorted(matrix,key=lambda gap:rank.get(
                PARENT_DIMENSION.get(gap["topic_id"].split("/",1)[0]),len(rank)))
        full_guide = guide_full_scope and typed.get("action") == "GUIDE_SCRIPT" and not year
        questions=[]
        for gap in matrix:
            eid,topic=gap["entity_id"],gap["topic_id"]
            entity=catalog.get(eid)
            domain="DESTINATION" if full_guide and topic=="overview" else TOPIC_DOMAIN.get(topic.split("/",1)[0])
            if (not entity or counts[eid,topic]!=1
                    or gap["state"] not in {"MISSING","PARTIAL_TRACEABLE","SOURCE_UNCONFIRMED"}
                    or topic not in BY_ID or not (topic.startswith("topic:") or (full_guide and topic=="overview"))
                    or domain not in {"GEOGRAPHY","NATURE","HISTORY","CULTURE","PEOPLE","RELIGION","FOOD","ARCHITECTURE","ECONOMY","TOURISM","DESTINATION"}):
                continue
            # The existing research contract can bind an event year. An
            # as-of year alone cannot represent a dated measurement or notice.
            if year and topic.split("/",1)[0] not in HISTORICAL_EVENT_TOPICS:
                continue
            label=BY_ID[topic][1]
            period=f" vào năm {year}" if year else ""
            question=f"Đối chiếu nguồn công khai về {label} của {entity['name']}{period}."
            questions.append({"entity_id":eid,"entity":entity["name"],
                "entity_type":entity.get("entity_type"),"topic_id":topic,"domain":domain,
                "required_claim_scopes":[{"entity_id":eid,"topic_id":topic}],
                "question":question,"status":"OPEN","reason":"ANSWER_EVIDENCE_REVIEW",
                **({"event_year":int(year)} if year else {}),
                "review_only":True,"execution_authorized":False,
                "source_read_authorized":False,"publication_authorized":False,
                "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False})
            if len(questions)>=(16 if full_guide else 6):
                break
        return questions

    def plan(self, questions: Iterable[Dict[str,Any]], *, max_tasks: int=100, skip_task=None) -> List[Dict[str,Any]]:
        tasks=[]
        cap=max(1,int(max_tasks))
        references_by_domain={}
        sources_by_domain={}
        from source_reference_catalog import reference_candidates
        from open_data_reference_extract import reference_extract_for_task
        from event_reference_leads import event_leads_for_task
        from tourism_temporal_policy import policy_for
        from knowledge_lifecycle_policy import classify
        for q in questions:
            if str(q.get("status","OPEN")).upper() not in {"OPEN","RESEARCH"}: continue
            domain=str(q.get("domain","GENERAL")).upper()
            if domain not in sources_by_domain:
                sources_by_domain[domain]=self.source_plan(domain)
            sources=list(sources_by_domain[domain])
            if domain not in references_by_domain:
                references_by_domain[domain]=reference_candidates(domains=[domain])
            task = {"task_id":task_identity(q),"question_id":q.get("question_id"),"entity_id":q.get("entity_id"),"entity":q.get("entity"),"domain":domain,"question":q.get("question"),**{key:q[key] for key in (*FOLLOWUP_FIELDS,"topic_id","related_entity_id","depth_level","lat","lon","latitude","longitude","province","entity_type","description","candidate_id","identity_resolution_status","candidate_status","source_catalog_category","primary_place_type_id","curator_approved_for_publication","publication_policy","publication_status") if q.get(key) is not None},"sources":sources,"reference_leads":[r["reference_id"] for r in references_by_domain[domain]],"open_data_reference_extract":reference_extract_for_task(q),"event_reference_leads":event_leads_for_task(q),"status":"QUEUED","created_at":now(),"validation_required":True,"answer_policy":"SOURCE_BACKED_ONLY"}
            # Preserve restrictions across the old planner/new collector boundary.
            # An invalid or missing supervised allowlist must not become ordinary
            # research. Copy negative grants only; a plan is not authorization.
            if q.get("review_lane") is True or "review_source_allowlist" in q:
                task["review_lane"]=True
                allowed=q.get("review_source_allowlist")
                task["review_source_allowlist"]=list(dict.fromkeys(allowed)) if (
                    isinstance(allowed,list) and all(isinstance(s,str) and s for s in allowed)) else []
                task["publication_policy"]="REVIEW_REQUIRED"
                task["curator_approved_for_publication"]=False
            if q.get("publication_authorized") is False:
                task["publication_authorized"]=False
                task["publication_policy"]="REVIEW_REQUIRED"
                task["curator_approved_for_publication"]=False
            qualifiers=claim_qualifiers(q)
            if qualifiers:
                task.update(qualifiers)
                task["publication_policy"]="REVIEW_REQUIRED"
                task["curator_approved_for_publication"]=False
            scopes = requested_claim_scopes(q)
            if scopes:
                task["required_claim_scopes"] = scopes
                task["scope_incomplete"] = True
                task["publication_policy"] = "REVIEW_REQUIRED"
                task["curator_approved_for_publication"] = False
            if domain in {"SERVICE","ACCOMMODATION"}:
                from source_registry import service_reference_leads
                task["service_reference_leads"]=service_reference_leads(task.get("entity_id"),domain)
            if domain in {"CURRENT","SERVICE","PRICE"}:
                from reviewed_operational_changes import research_references
                task["operational_change_references"]=research_references(task.get("entity_id"),domain)
            if domain in {"HISTORY","CULTURE","PEOPLE","RELIGION","FESTIVAL","ARCHITECTURE","GUIDE","TOURISM","ENTITY_DISCOVERY"}:
                from source_registry import local_heritage_reference_leads
                task["local_heritage_reference_leads"]=local_heritage_reference_leads(task.get("entity_id"),domain)
            from source_registry import national_provincial_reference_leads
            provincial_leads=national_provincial_reference_leads(task.get("entity_id"),domain)
            if provincial_leads:
                task["national_provincial_reference_leads"]=provincial_leads
            from historical_province_references import reference_leads as historical_province_leads
            historical_leads=historical_province_leads(task.get("entity_id"),domain)
            if historical_leads:
                task["historical_province_reference_leads"]=historical_leads
            from official_source_discovery import reference_leads as discovered_official_leads
            official_leads=discovered_official_leads(task.get("entity_id"),domain)
            if official_leads:
                task["discovered_official_reference_leads"]=official_leads
            from historical_province_references import factual_research_leads
            historical_facts=factual_research_leads(task.get("entity_id"),domain)
            if historical_facts:
                task["official_historical_fact_receipts"]=historical_facts
            from official_heritage_catalogue import reference_leads as catalogue_leads
            catalogue_rows=catalogue_leads(task.get("entity_id"),domain)
            if catalogue_rows:
                task["official_heritage_catalogue_receipts"]=catalogue_rows
            from national_heritage_designations import reference_leads as designation_leads
            designation_rows=designation_leads(task.get("entity_id"),domain)
            if designation_rows:
                task["national_heritage_designation_receipts"]=designation_rows
            from national_treasure_references import reference_leads as treasure_leads
            treasure_rows=treasure_leads(task.get("entity_id"),domain)
            if treasure_rows:
                task["national_treasure_custody_receipts"]=treasure_rows
            from source_registry import alternative_reference_plan
            task["alternative_reference_plan"]=alternative_reference_plan(
                task, blocked_families=task.get("adaptive_failed_families") or ())
            from official_authority_review import review_task
            authority_review=review_task(task)
            task["official_authority_review"]={k:v for k,v in authority_review.items() if k!="receipts"}
            task["knowledge_lifecycle"]=classify(task["domain"],task.get("question"))
            policy=policy_for(task["domain"],task.get("question"))
            if task["domain"]=="SAFETY":
                from official_hazard_alerts import research_policy
                task["official_hazard_monitoring"]=research_policy()
                task["historical_hazard_research"]={
                    "required_fields":["exact_hazard_area_entity_id","incident_date","hazard_type",
                      "official_incident_evidence","observed_rainfall_window_start","observed_rainfall_window_end",
                      "observed_rainfall_total_mm","measurement_location","rainfall_source",
                      "current_authority_notice_and_validity"],
                    "publication_authorized":False,
                    "rule":"Historical rainfall comparison is a contextual signal, never an official warning or proof of safety."}
            if policy:
                task["temporal_refresh_policy"]=policy
                if policy.get("refresh_interval_hours"):
                    task["publication_policy"]="REVIEW_REQUIRED"
                    task["curator_approved_for_publication"]=False
            task["source_plan_schema"]=SOURCE_PLAN_SCHEMA
            from source_intake_contract import intake_advice
            task["source_intake_advice"]=intake_advice(task)
            # Apply the scheduling filter after all identity and lifecycle
            # fields are finalized; completed rows must not consume the cap.
            if skip_task is not None and skip_task(task):
                continue
            tasks.append(task)
            if len(tasks) >= cap:
                break
        return tasks
    def source_plan(self, domain: str) -> List[str]:
        # Source Registry is the single source of truth for connector selection.
        # Keep domain-specific priorities centralized so adding a source later
        # does not require rewriting Research Brain.
        return source_keys_for(domain)
