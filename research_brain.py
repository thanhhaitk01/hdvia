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

VERSION="2.4.2.5"

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def tid(q, *, entity=None, domain=None):
    seed = str(q or "").strip().lower()
    if entity is not None or domain is not None:
        seed = f"{str(entity or "").strip().lower()}|{str(domain or "").strip().lower()}|{seed}"
    return "r:"+hashlib.sha256(seed.encode()).hexdigest()[:20]

class ResearchBrain:
    VERSION=VERSION
    def plan(self, questions: Iterable[Dict[str,Any]], *, max_tasks: int=100) -> List[Dict[str,Any]]:
        tasks=[]
        for q in questions:
            if str(q.get("status","OPEN")).upper() not in {"OPEN","RESEARCH"}: continue
            domain=str(q.get("domain","GENERAL")).upper()
            sources=self.source_plan(domain)
            task_seed = q.get("question_id") or q.get("question")
            parent_task_id = str(q.get("parent_task_id") or "").strip()
            # Adaptive follow-ups must have a distinct task identity even when
            # their contextual question normalizes to the same text as a prior
            # task. Otherwise parent/follow-up evidence gets keyed into the same
            # observation bucket and can be re-fused incorrectly.
            if parent_task_id:
                task_seed = f"{parent_task_id}|{task_seed}"
            task = {
                "task_id": tid(
                    task_seed,
                    entity=q.get("entity"),
                    domain=domain,
                ),
                "question_id": q.get("question_id"),
                "entity_id": q.get("entity_id"),
                "entity": q.get("entity"),
                "domain": domain,
                "question": q.get("question"),
                "sources": sources,
                "status": "QUEUED",
                "created_at": now(),
                "validation_required": True,
                "answer_policy": "SOURCE_BACKED_ONLY",
            }
            # Preserve adaptive-research control metadata so the next research
            # pass can actually exclude previously observed sources/families.
            for key in (
                "parent_task_id",
                "reason",
                "research_strategy",
                "excluded_sources",
                "excluded_source_families",
                "preferred_source",
                "preferred_source_family",
                "root_question",
                "preferred_claim_fields",
                "lat",
                "lon",
                "route_coords",
                "coords",
                "profile",
                "radius_m",
            ):
                if key in q:
                    task[key] = q[key]
            tasks.append(task)
        return tasks[:max(1,int(max_tasks))]
    def source_plan(self, domain: str) -> List[str]:
        # Source Registry is the single source of truth for connector selection.
        # Keep domain-specific priorities centralized so adding a source later
        # does not require rewriting Research Brain.
        return source_keys_for(domain)
