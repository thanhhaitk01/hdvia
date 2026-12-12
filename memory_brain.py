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


    def remember_reference_review(self,task,review):
        from research_reference_bridge import review_receipt
        receipt=review_receipt(task,review)
        if receipt is None:return None
        inventory=self.data.setdefault("reference_review_receipts",{})
        if not isinstance(inventory,dict):
            raise ValueError("Invalid reference receipt inventory")
        inventory[receipt["task_id"]]=receipt
        self.data["updated_at"]=now()
        self._save()
        return receipt

    @staticmethod
    def reference_scope(task):
        """Hash exact catalog identity and requested facet, never raw question text."""
        import re
        from source_reference_catalog import DOMAIN_TOPICS
        task = task if isinstance(task, dict) else {}
        eid = task.get("entity_id")
        domain = str(task.get("domain") or "").upper()
        topic = task.get("topic_id") or ""
        related = task.get("related_entity_id") or ""
        # Do not index ambiguous, unresolved, or identity-free queries.
        if (not isinstance(eid, str) or not re.fullmatch(r"[A-Za-z0-9:_.-]{1,180}", eid)
                or domain not in DOMAIN_TOPICS and domain != "MEDIA"
                or any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9:_.\/-]{0,180}", v)
                       for v in (topic, related))
                or str(task.get("identity_resolution_status") or "").startswith("HOLD_")
                or str(task.get("candidate_status") or "").startswith("HOLD_")):
            return None
        raw = json.dumps([eid, domain, topic, related], ensure_ascii=False, separators=(",", ":"))
        return "scope:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def reference_ids_for_task(self, task):
        """Return previously retained, still-held leads for this exact scope."""
        scope = self.reference_scope(task)
        if scope is None:
            return []
        index = self.data.get("source_reference_scopes", {})
        inventory = self.data.get("source_references", {})
        if not isinstance(index, dict) or not isinstance(inventory, dict):
            return []
        ids = index.get(scope, [])
        if not isinstance(ids, list):
            return []
        return sorted({rid for rid in ids if isinstance(rid, str)
                       and isinstance(inventory.get(rid), dict)
                       and inventory[rid].get("status") == "REFERENCE_ONLY_REVIEW_REQUIRED"
                       and inventory[rid].get("publication_authorized") is False
                       and inventory[rid].get("read_authorized") is False})

    def remember_source_references(self, references, *, task=None):
        """Persist held host-only leads and exact-scope links, never claim authority."""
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
        scope = self.reference_scope(task)
        linked = 0
        if scope is not None and rows:
            index = self.data.setdefault("source_reference_scopes", {})
            if not isinstance(index, dict) or not isinstance(index.get(scope, []), list):
                raise ValueError("Invalid source scope index")
            prior = set(index.get(scope, []))
            added = set(rows) - prior
            if added:
                index[scope] = sorted(prior | added)
                linked = len(added)
        if new or linked:
            inventory.update(new)
            self.data["updated_at"] = now()
            self._save()
        return {"new": len(new), "total": len(inventory), "reference_ids": sorted(rows),
                "new_scope_links": linked}

    def source_review_queue(self, tasks=(), *, limit=50, exclude_ids=()):
        """Bound review work, not source inventory. No access or publication grant."""
        from source_reference_catalog import reference_candidates
        if type(limit) is not int or not 0 <= limit <= 500:
            raise ValueError("Invalid review batch limit")
        wanted = set()
        for task in tasks:
            wanted.update(self.reference_ids_for_task(task))
            wanted.update(r["reference_id"] for r in reference_candidates(
                domains=[str(task.get("domain") or "GENERAL").upper()]))
        rows = {r["reference_id"]: r for r in reference_candidates()}
        inventory = self.data.get("source_references", {})
        if isinstance(inventory, dict):
            rows.update({k: v for k, v in inventory.items() if isinstance(v, dict)})
        excluded = set(exclude_ids)
        eligible = [rid for rid, row in rows.items()
                    if rid not in excluded and row.get("status") == "REFERENCE_ONLY_REVIEW_REQUIRED"
                    and row.get("read_authorized") is False
                    and row.get("publication_authorized") is False]
        from source_policy_review import classify_reference
        reviews = {rid: classify_reference(rows[rid]["locator"]) for rid in eligible}
        # Prefer scoped, licensed data routes; do not grant permission or
        # replace the independent claim-validation layer.
        eligible.sort(key=lambda rid: (rid not in wanted,
                      reviews[rid]["classification"] != "OPEN_DATA_IMPORT_CANDIDATE", rid))
        selected = []
        for rid in eligible[:limit]:
            row = rows[rid]
            selected.append({"reference_id": rid, "locator": row["locator"],
                             "status": "WAIT_ACCESS_REUSE_COST_SCOPE_REVIEW",
                             "task_relevance_hint": rid in wanted,
                             "policy_review": reviews[rid],
                             "required_checks": ["ACCESS_TERMS", "REUSE_RIGHTS", "COST",
                                                 "PUBLISHER_IDENTITY", "FACT_SCOPE", "INDEPENDENCE"],
                             "read_authorized": False, "publication_authorized": False})
        return {"pending": len(eligible), "selected": len(selected), "rows": selected,
                "additional_external_calls": 0, "publication_authorized": False}

