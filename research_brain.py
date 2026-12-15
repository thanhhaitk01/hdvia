"""HDVIA BETA 2.1 Research Brain.

Turns questions/gaps into auditable research tasks. The brain itself does not
pretend to know answers; it delegates collection to the existing acquisition
stack and records what is still unresolved.
"""
from __future__ import annotations
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
from source_registry import source_keys_for

VERSION="2.4.2.3"

FOLLOWUP_FIELDS = ("parent_task_id", "parent_question_id", "reason", "national_scope_id",
                   "review_only", "execution_authorized", "source_read_authorized",
                   "adaptive_generation", "required_claim_scopes", "adaptive_seen_families", "adaptive_failed_families", "followup_reason")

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
    payload = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    return "r:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


class ResearchBrain:
    VERSION=VERSION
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
