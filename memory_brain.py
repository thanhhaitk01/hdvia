"""HDVIA BETA 2.1 Memory Brain.

Persists research task state and versioned claims in an append-only learning
memory. Runtime state can live under /tmp on Vercel; GitHub Actions persists
warehouse artifacts.
"""
from __future__ import annotations
import json, os, hashlib
import fcntl, tempfile, time
from contextlib import contextmanager
from functools import wraps
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable
VERSION="2.4.2.3"

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def serialized_write(method):
    """Reload under a cross-process lock before changing the same local store."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._locked():
            self.data = self._load()
            try:
                return method(self, *args, **kwargs)
            except Exception:
                self.data = self._load()
                raise
    return wrapped


class MemoryBrain:
    VERSION=VERSION
    def __init__(self, root: str|Path, *, runtime_root=None):
        source=Path(root)/"data"/"warehouse"/"autonomous_learning_memory.json"
        runtime=Path(runtime_root if runtime_root is not None else
                     os.environ.get("HDVIA_RUNTIME_ROOT","/tmp/hdvia" if os.environ.get("VERCEL") else str(root)))
        self.path=runtime/"data"/"warehouse"/"autonomous_learning_memory.json"
        self.source=source
        self._shared = None
        if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") != "file":
            from task_checkpoint_store import configured_task_checkpoints
            self._shared = configured_task_checkpoints()
        self.data=self._load()
    @contextmanager
    def _locked(self):
        # Separate lock inode survives atomic replacement of the JSON file.
        # This is same-host file coordination, not distributed persistence.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix('.lock').open('a+b') as lock:
            deadline = time.monotonic() + 3.0
            while True:
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Research memory is busy')
                    time.sleep(0.025)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _load(self):
        # Never replace a damaged runtime store with a packaged seed silently.
        for path in dict.fromkeys((self.path, self.source)):
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                continue
            if not isinstance(data, dict):
                raise ValueError('Invalid research memory document')
            if any(not isinstance(data.get(k, {}), dict) for k in ('claims', 'tasks')):
                raise ValueError('Invalid research memory index')
            return self._with_shared_tasks(data)
        return self._with_shared_tasks({"version":VERSION,"claims":{},"tasks":{},"updated_at":now()})

    @staticmethod
    def _task_key(tid):
        return "research-task:" + hashlib.sha256(tid.encode("utf8")).hexdigest()

    def _task_from_checkpoint(self, checkpoint):
        from knowledge_ledger import LedgerUnavailable
        row = checkpoint["payload"]
        tid = row.get("task_id")
        if (not isinstance(tid, str) or not tid
                or checkpoint["task_key"] != self._task_key(tid)
                or "_shared_task_revision" in row):
            raise LedgerUnavailable("Invalid shared research task")
        return {**row, "_shared_task_revision": checkpoint["revision"]}

    def _with_shared_tasks(self, data):
        if self._shared is not None:
            rows = [self._task_from_checkpoint(row) for row in self._shared.research_tasks()]
            data["tasks"] = {row["task_id"]:row for row in rows}
            self._load_shared_references(data)
        return data

    @staticmethod
    def _source_link_key(scope, rid):
        return "source-scope-link:" + hashlib.sha256((scope+"|"+rid).encode("utf8")).hexdigest()

    @staticmethod
    def _validate_shared_reference(key, row):
        from knowledge_ledger import LedgerUnavailable
        from source_reference_catalog import _add, reference_locator
        from urllib.parse import urlsplit
        locator=row.get("locator")
        parsed=reference_locator(locator)
        canonical={}
        if parsed is not None:
            clean,host,_=parsed
            _add(canonical,urlsplit(clean).scheme+"://"+host+"/","PROVIDER_METADATA","")
        rid=row.get("reference_id")
        if not isinstance(rid,str) or key!="source-reference:"+rid or canonical.get(rid)!=row:
            raise LedgerUnavailable("Invalid shared source reference")
        return rid

    def _load_shared_references(self, data):
        from knowledge_ledger import LedgerUnavailable
        from source_reference_catalog import _add
        import re
        inventory, index, links = {}, {}, []
        for checkpoint in self._shared.source_reference_snapshot():
            key, row = checkpoint["task_key"], checkpoint["payload"]
            if key.startswith("source-reference:"):
                rid=self._validate_shared_reference(key,row)
                inventory[rid]=row
            else:
                scope,rid=row.get("scope"),row.get("reference_id")
                if (not isinstance(scope,str) or not re.fullmatch(r"scope:[0-9a-f]{64}",scope)
                        or not isinstance(rid,str) or not re.fullmatch(r"ref:[0-9a-f]{64}",rid)
                        or key!=self._source_link_key(scope,rid)
                        or row!={"scope":scope,"reference_id":rid}):
                    raise LedgerUnavailable("Invalid shared source scope link")
                links.append((scope,rid))
        for scope,rid in links:
            if rid not in inventory:
                raise LedgerUnavailable("Shared source scope has no reference")
            index.setdefault(scope,[]).append(rid)
        data["source_references"]=inventory
        data["source_reference_scopes"]={scope:sorted(ids) for scope,ids in index.items()}

    def _remember_shared_references(self, rows, scope):
        from knowledge_ledger import LedgerUnavailable
        def store(key,payload):
            result=self._shared.append(key,payload,expected_revision=0)
            if result=="COMMITTED":
                return 1
            existing=self._shared.current(key)
            if not existing or existing["revision"]!=1 or existing["payload"]!=payload:
                raise LedgerUnavailable("Conflicting shared reference metadata")
            return 0
        new=linked=0
        for rid,row in rows.items():
            new+=store("source-reference:"+rid,row)
            if scope:
                linked+=store(self._source_link_key(scope,rid),{"scope":scope,"reference_id":rid})
        self._load_shared_references(self.data)
        return {"new":new,"total":len(self.data["source_references"]),
                "reference_ids":sorted(rows),"new_scope_links":linked}

    def refresh(self):
        """Refresh a long-lived reader before selecting retained work."""
        with self._locked():
            self.data = self._load()
            return self.data

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                    dir=self.path.parent, prefix=self.path.name+'.', suffix='.tmp',
                    delete=False) as handle:
                temporary = Path(handle.name)
                # Other memory sections remain local in this QA port. Never
                # persist shared tasks into the local file as a fallback.
                data = {**self.data, "tasks":{}, "source_references":{}, "source_reference_scopes":{}} if self._shared is not None else self.data
                handle.write(json.dumps(data, ensure_ascii=False, indent=2)+'\n')
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @serialized_write
    def remember_claim(self, entity_id:str, question:str, answer:Any, *, source:str, confidence:float, status:str="CANDIDATE") -> Dict[str,Any]:
        key="c:"+hashlib.sha256(f"{entity_id}|{question}".encode()).hexdigest()[:24]
        history=self.data.setdefault("claims",{}).setdefault(key,[])
        record={"claim_id":key,"entity_id":entity_id,"question":question,"answer":answer,"source":source,"confidence":max(0,min(1,float(confidence))),"status":status,"updated_at":now()}
        history.append(record); self.data["updated_at"]=now(); self._save(); return record
    def remember_task(self, task:Dict[str,Any]):
        return self.remember_tasks([task])[0]

    def remember_tasks(self, tasks:Iterable[Dict[str,Any]]):
        if self._shared is None:
            return self._remember_tasks_local(tasks)
        rows = []
        for task in tasks:
            rows.append(self._remember_shared_task(task))
        return rows

    def _remember_shared_task(self, task):
        from knowledge_ledger import LedgerUnavailable
        if not isinstance(task, dict):
            raise ValueError("Invalid research task")
        tid = task.get("task_id") or task.get("question_id")
        if not isinstance(tid, str) or not tid:
            raise ValueError("Shared research tasks require a stable ID")
        candidate = dict(task)
        expected = candidate.pop("_shared_task_revision", None)
        candidate["task_id"] = tid
        key = self._task_key(tid)
        checkpoint = self._shared.current(key)
        prior = self._task_from_checkpoint(checkpoint) if checkpoint else None
        revision = checkpoint["revision"] if checkpoint else 0
        if prior is not None:
            # A planner replay without an observed revision cannot replace
            # a task already advanced by another process.
            from research_brain import CLAIM_QUALIFIER_FIELDS
            identity = ("entity_id","candidate_id","domain","question","question_id",
                        "topic_id","related_entity_id","parent_task_id","national_scope_id","required_claim_scopes",*CLAIM_QUALIFIER_FIELDS)
            if any(candidate.get(field) != prior.get(field) for field in identity):
                raise LedgerUnavailable("Conflicting shared task identity")
            if expected is None:
                self.data.setdefault("tasks",{})[tid] = prior
                return prior
            if type(expected) is not int or expected != revision:
                raise LedgerUnavailable("Stale shared task revision")
            # Shared candidate memory is not a permission grant.
            for field in ("execution_authorized","source_read_authorized",
                          "curator_approved_for_publication","publication_authorized"):
                if candidate.get(field) is True and prior.get(field) is not True:
                    raise LedgerUnavailable("Shared task cannot grant authority")
            if ((prior.get("review_only") is True and candidate.get("review_only") is not True)
                    or (prior.get("publication_policy") == "REVIEW_REQUIRED"
                        and candidate.get("publication_policy") != "REVIEW_REQUIRED")):
                raise LedgerUnavailable("Shared task cannot remove review hold")
            if prior.get("advance_receipt") and candidate.get("advance_receipt") != prior["advance_receipt"]:
                raise LedgerUnavailable("Shared task cannot erase completion receipt")
            if (prior.get("advance_checkpoint") or {}).get("synced") is True and (candidate.get("advance_checkpoint") or {}).get("synced") is not True:
                raise LedgerUnavailable("Shared task cannot regress synchronization")
            comparable = {k:v for k,v in prior.items() if k not in {"updated_at","_shared_task_revision"}}
            if comparable == {k:v for k,v in candidate.items() if k != "updated_at"}:
                self.data.setdefault("tasks",{})[tid] = prior
                return prior
        elif expected is not None:
            raise LedgerUnavailable("Missing shared task revision")
        candidate["updated_at"] = now()
        outcome = self._shared.append(key, candidate, expected_revision=revision)
        if outcome != "COMMITTED":
            current = self._shared.current(key)
            if not current or current["payload"] != candidate:
                raise LedgerUnavailable("Concurrent shared task update; refresh required")
            saved = self._task_from_checkpoint(current)
        else:
            saved = {**candidate, "_shared_task_revision":revision+1}
        self.data.setdefault("tasks",{})[tid] = saved
        return saved

    @serialized_write
    def _remember_tasks_local(self, tasks:Iterable[Dict[str,Any]]):
        rows=[]
        stamp=now()
        for task in tasks:
            tid=str(task.get("task_id") or task.get("question_id") or hashlib.sha256(str(task).encode()).hexdigest()[:20])
            from research_brain import claim_qualifiers
            prior=self.data.setdefault("tasks",{}).get(tid)
            if prior is not None and claim_qualifiers(prior)!=claim_qualifiers(task):
                raise ValueError("Conflicting local task qualifier scope")
            self.data["tasks"][tid]={**task,"updated_at":stamp}
            rows.append(self.data["tasks"][tid])
        if rows:
            self.data["updated_at"]=stamp
            self._save()
        return rows


    @staticmethod
    def _reference_review_key(task_id, revision):
        import re
        if not isinstance(task_id,str) or not re.fullmatch(r"r:[0-9a-f]{20}",task_id):
            raise ValueError("Invalid reference review task ID")
        if type(revision) is not int or not 0<revision<10**16:
            raise ValueError("Invalid reference review revision")
        return "reference-review:"+hashlib.sha256(
            json.dumps([task_id,revision],separators=(",",":")).encode("utf8")).hexdigest()

    def get_shared_reference_review(self, task, revision):
        """Exact revision lookup; a review receipt is not public knowledge."""
        from knowledge_ledger import LedgerUnavailable
        if self._shared is None:
            raise LedgerUnavailable("Shared reference review storage unavailable")
        key=self._reference_review_key(task.get("task_id"),revision)
        checkpoint=self._shared.current(key)
        if checkpoint is None:
            return None
        envelope=checkpoint["payload"]
        receipt=envelope.get("receipt")
        if not isinstance(receipt,dict):
            raise LedgerUnavailable("Invalid shared reference review")
        digest=hashlib.sha256(json.dumps(receipt,ensure_ascii=False,sort_keys=True,
                                       separators=(",",":")).encode("utf8")).hexdigest()
        if (checkpoint["revision"]!=1 or envelope!={"receipt":receipt,"sha256":digest}
                or any(receipt.get(k)!=task.get(k) for k in ("task_id","entity_id","question","domain"))
                or receipt.get("subject")!=task.get("entity") or receipt.get("revision")!=revision
                or receipt.get("source_url")!="https://vi.wikipedia.org/w/index.php?oldid="+str(revision)
                or receipt.get("reference_only") is not True
                or any(receipt.get(k) is not False for k in ("identity_verified","claim_verified","publication_authorized"))
                or not isinstance(receipt.get("reference_tasks"),list)
                or any(not isinstance(r,dict) or r.get("parent_task_id")!=task.get("task_id")
                       or any(r.get(k)!=task.get(k) for k in ("entity_id","question","domain"))
                       or r.get("status")!="HOLD_SOURCE_ACCESS_REVIEW"
                       or any(r.get(k) is not False for k in ("collected","claim_verified",
                           "independence_verified","publication_authorized","automatic_collection"))
                       for r in receipt["reference_tasks"])):
            raise LedgerUnavailable("Shared reference review scope or authority mismatch")
        return receipt

    def remember_reference_review(self,task,review):
        from research_reference_bridge import review_receipt
        receipt=review_receipt(task,review)
        if receipt is None:return None
        if self._shared is not None:
            from knowledge_ledger import LedgerUnavailable
            key=self._reference_review_key(receipt["task_id"],receipt["revision"])
            digest=hashlib.sha256(json.dumps(receipt,ensure_ascii=False,sort_keys=True,
                                            separators=(",",":")).encode("utf8")).hexdigest()
            self._shared.append(key,{"receipt":receipt,"sha256":digest},expected_revision=0)
            retained=self.get_shared_reference_review(task,receipt["revision"])
            if retained!=receipt:
                raise LedgerUnavailable("Conflicting shared reference review revision")
            return retained
        return self._remember_reference_review_local(receipt)

    @serialized_write
    def _remember_reference_review_local(self,receipt):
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
        if self._shared is not None:
            from knowledge_ledger import LedgerUnavailable
            ids=set()
            for item in self._shared.source_references_for_scope(scope):
                rid=self._validate_shared_reference(item["reference_key"],item["reference"])
                if (item["link"]!={"scope":scope,"reference_id":rid}
                        or item["link_key"]!=self._source_link_key(scope,rid)
                        or rid in ids):
                    raise LedgerUnavailable("Invalid scoped shared source link")
                ids.add(rid)
            return sorted(ids)
        return self._cached_reference_ids(scope)

    def _cached_reference_ids(self, scope):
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
        if self._shared is not None:
            return self._remember_reference_rows(references,task=task)
        return self._remember_source_references_local(references,task=task)

    @serialized_write
    def _remember_source_references_local(self,references,*,task=None):
        return self._remember_reference_rows(references,task=task)

    def _remember_reference_rows(self, references, *, task=None):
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
        if self._shared is not None:
            return self._remember_shared_references(rows,self.reference_scope(task))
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
        if self._shared is not None:
            self._load_shared_references(self.data)
        from source_intake_contract import scoped_review_candidates, order_reference_reviews
        wanted, scoped, scoped_rows, domain_ids = set(), set(), {}, {}
        for task in tasks:
            scope=self.reference_scope(task)
            if scope is not None:
                wanted.update(self._cached_reference_ids(scope))
            domain = str(task.get("domain") or "GENERAL").upper()
            if domain not in domain_ids:
                domain_ids[domain] = {r["reference_id"] for r in reference_candidates(domains=[domain])}
            wanted.update(domain_ids[domain])
            for row in scoped_review_candidates(task):
                rid = row["reference_id"]
                scoped.add(rid)
                scoped_rows[rid] = row
        wanted.update(scoped)
        rows = {r["reference_id"]: r for r in reference_candidates()}
        # Keep existing registry provenance for identical locators.
        for rid, row in scoped_rows.items():
            rows.setdefault(rid, row)
        inventory = self.data.get("source_references", {})
        if isinstance(inventory, dict):
            for rid, row in inventory.items():
                if isinstance(row, dict):
                    rows.setdefault(rid, row)
        excluded = set(exclude_ids)
        eligible = [rid for rid, row in rows.items()
                    if rid not in excluded and isinstance(row.get("locator"), str)
                    and row.get("status") == "REFERENCE_ONLY_REVIEW_REQUIRED"
                    and row.get("read_authorized") is False
                    and row.get("publication_authorized") is False]
        from source_policy_review import classify_reference
        reviews = {rid: classify_reference(rows[rid]["locator"],
                    query_or_fragment_removed=rows[rid].get("query_or_fragment_removed", False))
                   for rid in eligible}
        # Prefer scoped, licensed data routes; do not grant permission or
        # replace the independent claim-validation layer.
        eligible = order_reference_reviews(rows, eligible, wanted=wanted, scoped=scoped, reviews=reviews)
        selected = []
        for rid in eligible[:limit]:
            row = rows[rid]
            selected.append({"reference_id": rid, "locator": row["locator"],
                             "status": "WAIT_ACCESS_REUSE_COST_SCOPE_REVIEW",
                             "task_relevance_hint": rid in wanted,
                             "exact_catalogue_scope_hint": rid in scoped,
                             "policy_review": reviews[rid],
                             "required_checks": ["ACCESS_TERMS", "REUSE_RIGHTS", "COST",
                                                 "PUBLISHER_IDENTITY", "FACT_SCOPE", "INDEPENDENCE"],
                             "read_authorized": False, "publication_authorized": False})
        return {"pending": len(eligible), "selected": len(selected), "rows": selected,
                "additional_external_calls": 0, "publication_authorized": False}

