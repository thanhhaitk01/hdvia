"""HDVIA 2.2 canonical promotion with complete provenance."""
from __future__ import annotations
from datetime import datetime,timezone
from pathlib import Path
from typing import Any,Dict
import json,hashlib
class KnowledgePromotionEngine:
    VERSION="2.4.0"
    def __init__(self,root): self.path=Path(root)/"data"/"warehouse"/"validated_knowledge.jsonl"
    def promote(self,task:Dict[str,Any],evidence:Dict[str,Any])->Dict[str,Any]:
        if evidence.get("status")!="VERIFIED": return {"promoted":False,"reason":"NOT_VERIFIED"}
        selected=evidence.get("selected") or {}; value=selected.get("value",selected.get("answer")); ev=evidence.get("evidence") or []
        kid="k:"+hashlib.sha256(f"{task.get('entity_id') or task.get('entity')}|{task.get('question')}".encode()).hexdigest()[:24]
        record={"knowledge_id":kid,"entity_id":task.get("entity_id"),"entity":task.get("entity"),"question":task.get("question"),"value":value,"status":"VERIFIED","confidence":evidence.get("confidence"),"evidence_grade":evidence.get("evidence_grade"),"sources":[x.get("source") for x in ev if x.get("source")],"source_families":evidence.get("source_family_names",[]),"provenance":ev,"updated_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"version":self.VERSION}
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.path.open("a",encoding="utf-8") as f:f.write(json.dumps(record,ensure_ascii=False)+"\n")
        return {"promoted":True,"record":record}
