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
    # Generic followups on different typed facets can have identical wording.
    # Keep untyped task identities and existing explicit question IDs stable.
    if q.get("typed_research_review_required") is True and q.get("topic_id"):
        identity.extend(["typed", str(q["topic_id"])])
    payload = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    return "r:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


class ResearchBrain:
    VERSION=VERSION
    def plan(self, questions: Iterable[Dict[str,Any]], *, max_tasks: int=100) -> List[Dict[str,Any]]:
        tasks=[]
        for q in questions:
            if str(q.get("status","OPEN")).upper() not in {"OPEN","RESEARCH"}: continue
            domain=str(q.get("domain","GENERAL")).upper()
            sources=self.source_plan(domain)
            tasks.append({"task_id":task_identity(q),"question_id":q.get("question_id"),"entity_id":q.get("entity_id"),"entity":q.get("entity"),"domain":domain,"question":q.get("question"),**{key:q[key] for key in ("lat","lon","latitude","longitude","province","entity_type","description","candidate_id","identity_resolution_status","candidate_status","source_catalog_category","primary_place_type_id","curator_approved_for_publication","topic_id","typed_research_review_required") if q.get(key) is not None},"sources":sources,"status":"QUEUED","created_at":now(),"validation_required":True,"answer_policy":"SOURCE_BACKED_ONLY"})
        return tasks[:max(1,int(max_tasks))]
    def source_plan(self, domain: str) -> List[str]:
        # Source Registry is the single source of truth for connector selection.
        # Keep domain-specific priorities centralized so adding a source later
        # does not require rewriting Research Brain.
        return source_keys_for(domain)
