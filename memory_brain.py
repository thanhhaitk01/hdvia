"""HDVIA BETA 2.1 Memory Brain.

Persists research task state and versioned claims in an append-only learning
memory. Runtime state can live under /tmp on Vercel; GitHub Actions persists
warehouse artifacts.
"""
from __future__ import annotations
import json, os, hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable
VERSION="2.4.2.3"

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
class MemoryBrain:
    VERSION=VERSION
    def __init__(self, root: str|Path):
        source=Path(root)/"data"/"warehouse"/"autonomous_learning_memory.json"
        runtime=Path(os.environ.get("HDVIA_RUNTIME_ROOT","/tmp/hdvia" if os.environ.get("VERCEL") else str(root)))
        self.path=runtime/"data"/"warehouse"/"autonomous_learning_memory.json"
        self.source=source; self.data=self._load()
    def _load(self):
        for p in (self.path,self.source):
            try: return json.loads(p.read_text(encoding="utf-8"))
            except Exception: pass
        return {"version":VERSION,"claims":{},"tasks":{},"updated_at":now()}
    def _save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True); tmp=self.path.with_suffix('.tmp'); tmp.write_text(json.dumps(self.data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); tmp.replace(self.path)
    def remember_claim(self, entity_id:str, question:str, answer:Any, *, source:str, confidence:float, status:str="CANDIDATE") -> Dict[str,Any]:
        key="c:"+hashlib.sha256(f"{entity_id}|{question}".encode()).hexdigest()[:24]
        history=self.data.setdefault("claims",{}).setdefault(key,[])
        record={"claim_id":key,"entity_id":entity_id,"question":question,"answer":answer,"source":source,"confidence":max(0,min(1,float(confidence))),"status":status,"updated_at":now()}
        history.append(record); self.data["updated_at"]=now(); self._save(); return record
    def remember_task(self, task:Dict[str,Any]):
        return self.remember_tasks([task])[0]

    def remember_tasks(self, tasks:Iterable[Dict[str,Any]]):
        rows=[]
        stamp=now()
        for task in tasks:
            tid=str(task.get("task_id") or task.get("question_id") or hashlib.sha256(str(task).encode()).hexdigest()[:20])
            self.data.setdefault("tasks",{})[tid]={**task,"updated_at":stamp}
            rows.append(self.data["tasks"][tid])
        if rows:
            self.data["updated_at"]=stamp
            self._save()
        return rows


    def remember_source_references(self, references):
        """Persist held host-only leads without modifying claims or tasks."""
        from source_reference_catalog import reference_locator, _add
        from urllib.parse import urlsplit
        rows = {}
        for row in references:
            if not isinstance(row, dict):
                continue
            parsed = reference_locator(row.get("locator"))
            if parsed is None:
                continue
            locator, host, _ = parsed
            # Reconstruct rather than trusting incoming approval/status fields.
            root = urlsplit(locator).scheme + "://" + host + "/"
            _add(rows, root, "PROVIDER_METADATA", "")
        inventory = self.data.setdefault("source_references", {})
        if not isinstance(inventory, dict):
            raise ValueError("Invalid source reference inventory")
        new = {key: row for key, row in rows.items() if key not in inventory}
        if new:
            inventory.update(new)
            self.data["updated_at"] = now()
            self._save()
        return {"new": len(new), "total": len(inventory), "reference_ids": sorted(rows)}
