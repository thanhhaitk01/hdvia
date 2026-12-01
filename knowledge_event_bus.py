"""HDVIA 2.2 append-only knowledge events for module synchronization."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import json, hashlib
class KnowledgeEventBus:
    VERSION="2.4.1"
    def __init__(self, root): self.path=Path(root)/"data"/"warehouse"/"knowledge_events.jsonl"; self.path.parent.mkdir(parents=True,exist_ok=True)
    def publish(self,event_type:str,payload:dict)->dict:
        event_id="evt:"+hashlib.sha256((event_type+json.dumps(payload,ensure_ascii=False,sort_keys=True)).encode()).hexdigest()[:24]
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    existing=json.loads(line)
                except json.JSONDecodeError:
                    continue
                if existing.get("event_id")==event_id:
                    return existing
        e={"event_id":event_id,"type":event_type,"payload":payload,"created_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),"version":self.VERSION}
        with self.path.open("a",encoding="utf-8") as f:f.write(json.dumps(e,ensure_ascii=False)+"\n")
        return e
