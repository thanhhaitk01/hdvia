"""Append-only knowledge memory with supersession instead of destructive overwrite."""
from __future__ import annotations
from pathlib import Path
import json, hashlib, datetime
class KnowledgeMemory:
    def __init__(self, root):
        self.path=Path(root)/"data"/"warehouse"/"knowledge_memory.jsonl"; self.path.parent.mkdir(parents=True,exist_ok=True)
    def remember(self, entity_id, claim_key, value, source, confidence):
        rec={"memory_id":"mem:"+hashlib.sha256(f"{entity_id}|{claim_key}|{value}".encode()).hexdigest()[:24],
             "entity_id":entity_id,"claim_key":claim_key,"value":value,"source":source,
             "confidence":float(confidence),"status":"ACTIVE","observed_at":datetime.datetime.now(datetime.timezone.utc).isoformat()}
        with self.path.open("a",encoding="utf8") as f:f.write(json.dumps(rec,ensure_ascii=False)+"\n")
        return rec
