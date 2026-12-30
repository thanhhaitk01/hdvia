"""Decides whether a research task is complete or needs another bounded pass."""
from __future__ import annotations
from typing import Any, Dict


def _selection_matches(task, record, receipt):
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import matches_research_record
    return (matches_research_record(task, record)
            and type(receipt.get("revision")) is int and type(record.get("revision")) is int
            and receipt["revision"] > 0 and isinstance(record.get("knowledge_id"), str)
            and bool(record["knowledge_id"])
            and all(receipt.get(k) == record[k] for k in ("knowledge_id", "revision", "entity_id", "topic_id"))
            and receipt.get("dispatch_event_id") == KnowledgeEventBus.identity("KNOWLEDGE_VERIFIED", record)
            and receipt.get("status") == "SELECTED_FOR_SYNTHESIS"
            and receipt.get("consumer_confirmed") is True)


class ResearchResultEvaluator:
    VERSION="2.4.2.3"
    def evaluate(self, task: Dict[str,Any], evidence: Dict[str,Any], followups: list[dict], *, pipeline=None) -> Dict[str,Any]:
        status=str(evidence.get("status") or "UNVERIFIED").upper()
        if status=="VERIFIED": decision="DONE"
        elif status=="CANDIDATE_REVIEW": decision="DONE"
        elif followups: decision="RESEARCH_AGAIN"
        else: decision="ESCALATE"
        reason = "RESEARCH_COMPLETE_HELD_FOR_CURATOR" if status=="CANDIDATE_REVIEW" else status
        # Completion here is collection/research completion, not answer acceptance.
        # Only the real answer consumer can establish an answer-quality pass.
        pipeline = pipeline or {}
        promotion = pipeline.get("promotion") or {}
        sync = pipeline.get("sync") or {}
        receipt = pipeline.get("reference_receipt")
        # A durably retained article reference needs identity/evidence review
        # even when no verified claim was collected. Do not close collection,
        # promote it, or mistake an HTTP success for an exact source receipt.
        retained_reference = (isinstance(receipt, dict)
            and all(isinstance(task.get(k), str) and task.get(k)
                    and receipt.get(k)==task[k] for k in ("task_id","entity_id","question","domain"))
            and receipt.get("reference_only") is True
            and all(receipt.get(k) is False for k in
                    ("identity_verified","claim_verified","publication_authorized"))
            and type(receipt.get("revision")) is int and 0<receipt["revision"]<10**16
            and isinstance(receipt.get("source_url"),str)
            and receipt["source_url"]=="https://vi.wikipedia.org/w/index.php?oldid="+str(receipt["revision"]))
        metadata_ids=pipeline.get("official_metadata_evidence_ids") or []
        if (not isinstance(metadata_ids,list) or len(metadata_ids)>4 or any(
                not isinstance(eid,str) or len(eid)!=32 or not eid.startswith("evc:")
                for eid in metadata_ids) or len(set(metadata_ids))!=len(metadata_ids)):
            raise ValueError("Invalid official metadata evidence IDs")
        if status == "CANDIDATE_REVIEW" or (status != "VERIFIED" and (retained_reference or metadata_ids)):
            quality_state = "WAITING_CURATOR"
        elif status != "VERIFIED":
            quality_state = "EVIDENCE_INCOMPLETE"
        elif not (promotion.get("promoted") is True or promotion.get("reason") == "ALREADY_CURRENT"):
            quality_state = "WAITING_PUBLICATION"
        else:
            from knowledge_claims import has_public_evidence
            record = promotion.get("record") or {}
            quality_state = ("WAITING_ACTUAL_ANSWER_RETEST" if has_public_evidence(record)
                             and sync.get("ok") is True else "WAITING_PUBLICATION_OR_SYNC")
        # Completed verification is not a completed handoff when a concrete
        # storage/transport failure is reported. Keep the task open for the
        # existing bounded scheduler or operator. Do not retry curator holds
        # by granting new authority, and do not treat missing diagnostics as
        # proof of an operational failure.
        operational_failure = None
        if promotion.get("reason") == "AUTOMATION_STOPPED":
            operational_failure = "AUTOMATION_STOPPED"
        elif status == "VERIFIED":
            if promotion.get("reason") in {"LEDGER_UNAVAILABLE", "SERVERLESS_LEDGER_UNAVAILABLE"}:
                operational_failure = promotion["reason"]
            elif sync.get("ok") is False:
                operational_failure = "KNOWLEDGE_SYNC_FAILED"
        if operational_failure:
            decision = "ESCALATE"
            reason = operational_failure
        consumption = pipeline.get("consumer_check") or {}
        if not isinstance(consumption, dict):
            consumption = {"status":"HOLD_CONSUMER_SCOPE", "consumer_confirmed":False}
        elif consumption.get("status") == "SELECTED_FOR_SYNTHESIS" or consumption.get("consumer_confirmed"):
            if quality_state != "WAITING_ACTUAL_ANSWER_RETEST" or not _selection_matches(task, record, consumption):
                consumption = {"status":"HOLD_CONSUMER_SCOPE", "consumer_confirmed":False}
            else:
                quality_state = ("WAITING_FULL_ANSWER_RETEST" if consumption.get("complete_traceable_scope") is True
                                 else "WAITING_REMAINING_SCOPE")
        from adaptive_research_policy import next_action
        return {"decision":decision,"reason":reason,"next_questions":len(followups),
                "adaptive_action":next_action(status,followups),
                "evidence_grade":evidence.get("evidence_grade"),
                "task_scope_rejections":evidence.get("task_scope_rejections") or {},
                "official_metadata_accepted":(pipeline.get("official_authority_review") or {}).get("accepted_metadata_count",0),
                "quality_state":quality_state,"quality_gap_closed":False,
                "consumer_check":consumption,
                "reference_review_locator":({k:receipt[k] for k in ("task_id","entity_id","question","domain","revision","source_url")}
                    if retained_reference and quality_state=="WAITING_CURATOR" else None),
                "official_metadata_evidence_ids":metadata_ids,
                "awaiting_curator_review":quality_state=="WAITING_CURATOR",
                "publication_authorized":False,"version":self.VERSION}
