"""HDVIA continuous learning orchestrator.

Runs outside the web request path. The three control engines identify gaps,
detect material changes/staleness, and rank bounded learning tasks. The worker
never publishes external facts directly into verified knowledge.
"""
from __future__ import annotations
import json, os, hashlib, math, tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict
from knowledge_gap_engine import KnowledgeGapEngine
from knowledge_change_detector import KnowledgeChangeDetector
from learning_priority_engine import LearningPriorityEngine, balance_ranked, BALANCED_POLICY
from knowledge_layer import load_current_ledger
from research_completion_ledger import ResearchCompletionLedger
from research_brain import FOLLOWUP_FIELDS, requested_claim_scopes, claim_qualifiers, CLAIM_QUALIFIER_FIELDS
from knowledge_claims import requires_curator_review

_REVIEW_FIELDS = ("entity_id", "candidate_id", "candidate_status", "identity_resolution_status",
                  "curator_approved_for_publication", "publication_policy", "publication_status", "stale")


def _national_scope(record):
    root = record.get("national_scope_id")
    if root:
        return str(root)
    for field in ("question_id", "parent_question_id"):
        value = str(record.get(field) or "")
        if value.startswith("national:"):
            return value
    return ""


def _preserve_national_hold(task, record):
    root = _national_scope(record)
    if root:
        for key in ("task_id", "question_id", "parent_task_id", "parent_question_id",
                    "topic_id", "related_entity_id", "depth_level", "entity_id", "entity", "question"):
            if key in record:
                task[key] = record[key]
        # This worker only schedules candidate tasks. A retained national
        # scope never obtains execution or publication authority here.
        task.update(national_scope_id=root, review_only=True,
                    execution_authorized=False, source_read_authorized=False,
                    publication_authorized=False, publication_policy="REVIEW_REQUIRED",
                    curator_approved_for_publication=False)
    return task


def _carry_review_fields(task, record):
    for key in (*_REVIEW_FIELDS, "research_field", "site_key", "preferred_sources", "required_evidence", "source_reference", "staged_evidence_ref", "adaptive_generation"):
        if key in record:
            task[key] = record[key]
    # Preserve bounded strategy history in ordinary and supervised queues.
    # This metadata is advisory; it carries no source or publication grant.
    from adaptive_research_policy import source_families
    for key in ("adaptive_seen_families", "adaptive_failed_families"):
        history = source_families(record.get(key))
        if history:
            task[key] = history
    if task.get("task_type") == "KNOWLEDGE_REFRESH":
        # Preserve only supplied scope; never infer it from a profile name.
        for key in ("entity", "question", "question_id", "topic_id",
                    "related_entity_id", "depth_level", "parent_task_id",
                    "parent_question_id"):
            if key in record:
                task[key] = record[key]
        if _scope_incomplete(record):
            task["scope_incomplete"] = True
    task.update(claim_qualifiers(record))
    scopes = requested_claim_scopes(record)
    if scopes:
        task.update(required_claim_scopes=scopes, scope_incomplete=True,
                    publication_policy="REVIEW_REQUIRED", curator_approved_for_publication=False)
    # Explicit negative grants must survive every queue handoff, even when a
    # legacy task had no curator marker. Never grant authority here.
    for key in ("execution_authorized", "source_read_authorized"):
        if record.get(key) is False:
            task[key] = False
    if record.get("review_only") is True:
        task["review_only"] = True
    if record.get("review_lane") is True or "review_source_allowlist" in record:
        allowed=record.get("review_source_allowlist")
        task.update(review_lane=True,review_source_allowlist=list(dict.fromkeys(allowed)) if (
                    isinstance(allowed,list) and all(isinstance(s,str) and s for s in allowed)) else [],
                    publication_policy="REVIEW_REQUIRED",curator_approved_for_publication=False)
    if record.get("publication_authorized") is False:
        task.update(publication_authorized=False,publication_policy="REVIEW_REQUIRED",
                    curator_approved_for_publication=False)
    return _preserve_national_hold(task, record)

def _merge_queue_restrictions(prior, incoming):
    """Duplicate scheduling must not widen existing task authority."""
    merged = dict(incoming)
    restricted = [r for r in (prior, incoming)
                  if r.get("review_lane") is True or "review_source_allowlist" in r]
    if restricted:
        allowed = []
        for record in restricted:
            sources = record.get("review_source_allowlist")
            allowed.append(list(dict.fromkeys(sources)) if (
                isinstance(sources, list) and all(isinstance(s, str) and s for s in sources)) else [])
        merged.update(review_lane=True,
                      review_source_allowlist=[s for s in allowed[0] if all(s in x for x in allowed[1:])],
                      publication_policy="REVIEW_REQUIRED",
                      curator_approved_for_publication=False)
    for key in ("execution_authorized", "source_read_authorized", "publication_authorized"):
        if prior.get(key) is False or incoming.get(key) is False:
            merged[key] = False
    if prior.get("review_only") is True or incoming.get("review_only") is True:
        merged["review_only"] = True
    if (prior.get("publication_policy") == "REVIEW_REQUIRED"
            or incoming.get("publication_policy") == "REVIEW_REQUIRED"
            or merged.get("publication_authorized") is False):
        merged.update(publication_policy="REVIEW_REQUIRED", curator_approved_for_publication=False)
    if _scope_incomplete(prior) or _scope_incomplete(incoming):
        merged["scope_incomplete"] = True
    if _national_scope(prior):
        merged = _preserve_national_hold(merged, prior)
    return merged


BASE = Path(__file__).resolve().parent
STATE = BASE/'data'/'acquisition'/'continuous_learning_state.json'
CAND = BASE/'data'/'acquisition'/'continuous_learning_candidates.json'
CANDIDATE_QUEUE_CAP = 5000
CANDIDATE_QUEUE_MAX_BYTES = 16_000_000


def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')

def load(p, default):
    try: return json.loads(p.read_text(encoding='utf8'))
    except Exception: return default

def load_candidate_queue(path):
    """Missing is empty; damaged or oversized queues must never be overwritten."""
    try:
        with Path(path).open("rb") as stream:
            raw = stream.read(CANDIDATE_QUEUE_MAX_BYTES + 1)
    except FileNotFoundError:
        return {"version": "1.0", "items": []}
    if len(raw) > CANDIDATE_QUEUE_MAX_BYTES:
        raise ValueError("Continuous candidate queue exceeds review limit")
    try:
        doc = json.loads(raw)
    except (ValueError, UnicodeError):
        raise ValueError("Invalid continuous candidate queue") from None
    if (not isinstance(doc, dict) or not isinstance(doc.get("items"), list)
            or len(doc["items"]) > CANDIDATE_QUEUE_CAP):
        raise ValueError("Invalid continuous candidate queue")
    return doc


def save(p,data):
    p=Path(p)
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=p.parent,
                                         prefix=p.name+".",suffix=".tmp",delete=False) as stream:
            tmp=Path(stream.name)
            stream.write(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(p)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _bounded_score(record, key, default):
    value = record.get(key, default)
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) and 0 <= number <= 1 else default


def _positive_hours(value, default=168.0):
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) and number > 0 else default


def _is_temporal_question(question):
    q = str(question or "").casefold()
    return any(k in q for k in ("hôm nay", "mai", "ngày mai", "tuần này", "hiện tại", "bây giờ", "mưa", "bão", "gió", "nhiệt"))


def _verified_lookup_key(record):
    return (str(record.get("question") or "").strip().casefold(),
            str(record.get("entity") or record.get("place") or "").strip().casefold())


def _verified_lookup(root=None):
    """One current-ledger snapshot for a scheduling cycle, never a publication gate."""
    from collections import defaultdict
    from knowledge_claims import has_public_evidence
    path = (Path(root) if root is not None else BASE) / "data" / "warehouse" / "validated_knowledge.jsonl"
    index = defaultdict(list)
    for record in load_current_ledger(path):
        if has_public_evidence(record):
            index[_verified_lookup_key(record)].append(record)
    return index


def _scope_incomplete(task):
    cognition = task.get("cognition")
    return (task.get("scope_incomplete") is True or bool(task.get("required_claim_scopes")) or bool(task.get("answer_scope_gaps"))
            or (isinstance(cognition, dict) and cognition.get("complete") is False)
            or "MISSING_REQUESTED_SCOPE" in str(task.get("reason") or "").split(";"))


def _verified_current_for_task(task, root=None, *, lookup=None):
    """Suppress only exact stable questions with usable, source-backed claims."""
    if _refreshable(task) or _scope_incomplete(task):
        return False
    key = _verified_lookup_key(task)
    if not all(key) or not task.get("entity_id") or not task.get("domain"):
        return False
    index = _verified_lookup(root) if lookup is None else lookup
    return any(record.get("entity_id") == task["entity_id"]
               and record.get("domain") == task["domain"]
               and (record.get("related_entity_id") or None) == (task.get("related_entity_id") or None)
               and all(not task.get(field) or record.get(field) == task[field]
                       for field in ("topic_id", "question_id", "parent_task_id"))
               and all(record.get(field)==value for field,value in claim_qualifiers(task).items())
               for record in index.get(key, ()))


def _refreshable(task):
    from knowledge_lifecycle_policy import classify
    lifecycle=classify(task.get("domain"),task.get("question"))
    return (lifecycle["review_interval_hours"] is not None
            or str(task.get("domain") or "").upper() in {"WEATHER", "TRAFFIC", "EVENT", "OPENING_HOURS", "PRICE", "CURRENT_STATUS"}
            or _is_temporal_question(task.get("question"))
            or bool(task.get("stale")))


def run_once(records=None, *, sandbox_root=None, task_cap=None, include_national_review=False):
    """Serialize one file-backed planning cycle on the same runtime filesystem.

    The shared research execution path uses its own database guards. This
    lock is not a distributed scheduler, nor a source or publication grant.
    """
    from research_task_admission import local_execution_guard, research_stopped
    root=Path(sandbox_root) if sandbox_root is not None else BASE
    def held(state):
        return {"ok":False,"state":state,"tasks":[],"task_count":0,
                "policy":"CANDIDATE_ONLY","publication_authorized":False,
                "execution_authorized":False}
    if research_stopped():
        return held("HOLD_AUTOMATION_STOPPED")
    with local_execution_guard(root,"scheduler:continuous-learning") as acquired:
        if not acquired:
            return held("HOLD_SCHEDULER_BUSY")
        if research_stopped():
            return held("HOLD_AUTOMATION_STOPPED")
        return _run_once(records,sandbox_root=sandbox_root,task_cap=task_cap,
                         include_national_review=include_national_review)

def _run_once(records=None, *, sandbox_root=None, task_cap=None, include_national_review=False):
    records = list(records or [])
    changes = (KnowledgeChangeDetector(Path(sandbox_root) / "data/acquisition/knowledge_change_state.json")
               if sandbox_root is not None else KnowledgeChangeDetector())
    # Commit observation fingerprints last. A failed queue or state save
    # leaves the old baseline available for replay. If only the queue was
    # saved, its stable task keys deduplicate the retry.
    with changes.batch():
        return _plan_cycle(records, changes, sandbox_root, task_cap, include_national_review)


def _plan_cycle(records, changes, sandbox_root, task_cap, include_national_review):
    root = Path(sandbox_root) if sandbox_root is not None else BASE
    state_path = root / "data/acquisition" / STATE.name if sandbox_root is not None else STATE
    candidates_path = root / "data/acquisition" / CAND.name if sandbox_root is not None else CAND
    # Validate retained tasks before mutating any learning state.
    initial_queue=load_candidate_queue(candidates_path)
    # Keep completed-collection reviews outside executable candidate items.
    # Retain their original completion identity across scheduler cycles.
    saved_reviews=initial_queue.get("quality_review",[])
    if not isinstance(saved_reviews,list) or len(saved_reviews)>5000:
        raise ValueError("Invalid retained quality review queue")
    quality_reviews={}
    gaps = KnowledgeGapEngine()
    priority = LearningPriorityEngine()
    ledger = ResearchCompletionLedger(root)
    tasks = []; changed = 0; skipped_verified = 0; skipped_completed = 0
    skipped_unresolved = 0
    # Reconcile every retained review against the actual completion ledger.
    # A persisted queue entry is neither a source grant nor a quality pass.
    def retain_quality_review(task):
        pending=ledger.pending_quality_review(task)
        if pending is None:
            return
        identity={k:task[k] for k in ("task_id","entity_id","entity","place","question","domain",
            "candidate_id","identity_resolution_status","curator_approved_for_publication",
            "topic_id","related_entity_id","question_id","parent_task_id","required_claim_scopes",
            "recognition_gap_key",*CLAIM_QUALIFIER_FIELDS)
            if k in task}
        quality_reviews[pending["completion_id"]]={"identity":identity,"review":pending}

    for item in saved_reviews:
        if (not isinstance(item,dict) or set(item)!={"identity","review"}
                or not isinstance(item["identity"],dict) or not isinstance(item["review"],dict)):
            raise ValueError("Invalid retained quality review entry")
        retain_quality_review(item["identity"])
    verified_lookup = None
    retained_tasks = None
    def retained_scope_matches(record):
        # A task received from the queue is not itself a trusted scope receipt.
        # Reconcile with the already-persisted research task, without copying
        # any publication/source permissions from it.
        nonlocal retained_tasks
        from research_brain import task_identity
        tid = record.get("task_id")
        if not isinstance(tid, str) or tid != task_identity(record):
            return False
        if retained_tasks is None:
            from memory_brain import MemoryBrain
            retained_tasks = MemoryBrain(root).data.get("tasks", {})
        prior = retained_tasks.get(tid)
        fields = ("entity_id", "entity", "domain", "question", "question_id",
                  "parent_task_id", "parent_question_id", "topic_id", "related_entity_id",
                  "depth_level", "candidate_id", "identity_resolution_status",
                  "publication_policy", "curator_approved_for_publication",
                  "review_only", "execution_authorized", "source_read_authorized",
                  "publication_authorized")
        return (isinstance(prior, dict)
                and all(prior.get(k) == record.get(k) for k in fields)
                and requested_claim_scopes(prior) == requested_claim_scopes(record)
                and claim_qualifiers(prior) == claim_qualifiers(record))

    def verified_for_cycle(task):
        nonlocal verified_lookup
        if _refreshable(task):
            return False
        if verified_lookup is None:
            verified_lookup = _verified_lookup(sandbox_root)
        return _verified_current_for_task(task, sandbox_root, lookup=verified_lookup)
    from tourism_temporal_policy import policy_for, due_record
    from knowledge_lifecycle_policy import classify, source_review_due
    if records:
        for rec in records:
            if not isinstance(rec, dict):
                continue
            # A clarification is neither an exact research question nor a
            # fresh observation about one candidate. Hold only this record.
            resolution = rec.get("scope_resolution")
            if (isinstance(resolution, dict) and resolution.get("state") == "UNRESOLVED_IDENTITY"
                    or rec.get("identity_scope_unresolved") is True):
                skipped_unresolved += 1
                continue
            if not rec.get("domain") and isinstance(rec.get("intent"),str) and rec["intent"].strip():
                rec={**rec,"domain":rec["intent"].strip().upper()}
            lifecycle=classify(rec.get("domain"),rec.get("question") or rec.get("query"))
            dynamic=policy_for(rec.get("domain"),rec.get("question") or rec.get("query"))
            if dynamic and dynamic.get("refresh_interval_hours"):
                rec={**rec,"stale":bool(rec.get("stale")) or due_record(rec),
                     "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
            elif lifecycle["review_interval_hours"] is not None:
                rec={**rec,"stale":bool(rec.get("stale")) or source_review_due(
                    rec.get("domain"),rec.get("question") or rec.get("query"),rec.get("checked_at"))}
            gap_items = gaps.from_record(rec)
            for g in gap_items:
                task = {**g, "task_type":"KNOWLEDGE_GAP",
                        "entity":str(rec.get("entity") or rec.get("place") or "").strip(),
                        "freshness_need": 1.0 if g["required_freshness_hours"] <= 24 else .4,
                        "user_demand": _bounded_score(rec, "user_demand", .5), "risk": _bounded_score(rec, "risk", .2),
                        "change_rate": _bounded_score(rec, "change_rate", .3), "geo_relevance": _bounded_score(rec, "geo_relevance", .5),
                        "source_availability": _bounded_score(rec, "source_availability", .5), "gap_severity": g["severity"]}
                _carry_review_fields(task, rec)
                if _scope_incomplete(rec) or _scope_incomplete(task):
                    task["scope_incomplete"] = True
                task["knowledge_lifecycle"]=lifecycle
                if lifecycle["review_interval_hours"] is not None:
                    task["required_freshness_hours"]=lifecycle["review_interval_hours"]
                    task["freshness_need"]=1.0
                if dynamic and dynamic.get("refresh_interval_hours"):
                    task["temporal_refresh_policy"]=dynamic
                    task["required_freshness_hours"]=dynamic["refresh_interval_hours"]
                    task["freshness_need"]=1.0
                # Preserve scope for already-held research tasks, not authority to
                # publish. Sandbox-only provenance remains isolated.
                if sandbox_root is not None or requires_curator_review(task):
                    for key in ("task_id", "question_id", "topic_id",
                                "depth_level", "related_entity_id"):
                        if key in rec:
                            task[key] = rec[key]
                    for key in FOLLOWUP_FIELDS:
                        if key in rec and key not in {"required_claim_scopes", "adaptive_seen_families", "adaptive_failed_families"}:
                            task["followup_reason" if key == "reason" else key] = rec[key]
                # A scheduled ordinary follow-up is still the same exact
                # research task. Do not discard lineage when there is no
                # curator hold or sandbox flag. Never copy positive grants
                # from this path.
                if all(isinstance(rec.get(k), str) and rec[k].strip()
                       for k in ("parent_task_id", "question_id")):
                    scoped = any(rec.get(k) is not None for k in
                                 ("topic_id", "related_entity_id", "depth_level"))
                    if (not scoped or sandbox_root is not None or requires_curator_review(task)
                            or retained_scope_matches(rec)):
                        for key in ("task_id", "question_id", "parent_task_id",
                                    "parent_question_id", "topic_id", "related_entity_id", "depth_level"):
                            if key in rec:
                                task[key] = rec[key]
                        reason = rec.get("followup_reason") or rec.get("reason")
                        if isinstance(reason, str) and reason:
                            task["followup_reason"] = reason
                _preserve_national_hold(task, rec)
                # An open research task may already have a retained reference
                # awaiting review. Keep that review visible alongside research.
                retain_quality_review(task)
                if sandbox_root is not None and "provenance" in rec:
                    task["provenance"] = rec["provenance"]
                if not requires_curator_review(task) and not _scope_incomplete(task) and not _refreshable(task) and ledger.is_completed(task):
                    skipped_completed += 1
                    retain_quality_review(task)
                    continue
                if not requires_curator_review(task) and verified_for_cycle(task):
                    skipped_verified += 1
                    continue
                tasks.append(task)
            if rec.get("knowledge_key") and rec.get("knowledge_value") is not None:
                # A queued refresh task carries a key but not an observation.
                # Never replace a retained value with missing/null task data,
                # or invent a material transition from a scheduling replay.
                # This is a replay of a stored observation, not a new source read.
                # Missing source-check time must not become 'now'.
                obs = changes.observe(str(rec["knowledge_key"]), rec.get("knowledge_value"), source=str(rec.get("source", "")), topic=str(rec.get("domain", "")), observed_at=rec.get("checked_at"), retained=True)
                interval=lifecycle["review_interval_hours"]
                kind = changes.classify(obs, max_age_hours=min(_positive_hours(rec.get("max_age_hours")),interval) if interval is not None else _positive_hours(rec.get("max_age_hours")))
                if kind in {"MATERIAL_CHANGE", "STALE"}:
                    changed += 1
                    tasks.append(_carry_review_fields({"task_type":"KNOWLEDGE_REFRESH", "knowledge_key":rec["knowledge_key"], "reason":kind,
                                  "domain":rec.get("domain","GENERAL"), "knowledge_lifecycle":lifecycle,
                                  "freshness_need":1.0 if kind=="STALE" else .9,
                                  "user_demand":_bounded_score(rec, "user_demand", .5), "risk":_bounded_score(rec, "risk", .3),
                                  "change_rate":_bounded_score(rec, "change_rate", .6), "geo_relevance":_bounded_score(rec, "geo_relevance", .5),
                                  "source_availability":_bounded_score(rec, "source_availability", .5), "gap_severity":.5}, rec))
    ranked = priority.rank(tasks)
    try:
        cap = max(1, int(os.environ.get("HDVIA_LEARNING_TASK_CAP", "100")))
    except (TypeError, ValueError):
        cap = 100
    if task_cap is not None:
        cap = min(cap, max(0, task_cap))
    unique = {}
    for task in ranked:
        task["task_key"] = _task_key(task)
        key = task["task_key"]
        unique[key] = _merge_queue_restrictions(task, unique[key]) if key in unique else task
    ranked = balance_ranked(unique.values())[:cap]
    # Fresh, changed observations would look stable on the next cycle if
    # their fingerprints advanced before they earned a place in the queue.
    # Stale items remain due under the existing source-time policy.
    selected_keys = {task["task_key"] for task in ranked}
    deferred = {str(task["knowledge_key"]) for task in tasks
                if task.get("task_type") == "KNOWLEDGE_REFRESH"
                and task.get("reason") == "MATERIAL_CHANGE"
                and _task_key(task) not in selected_keys}
    if deferred:
        changes.defer_changes(deferred)
    # Reconcile retained restrictions before constructing source plans and
    # returning executable tasks. Match the existing exact scoped task key;
    # distinct curator lanes and unrelated identities remain separate.
    retained_by_key = {}
    for item in initial_queue.get("items", []):
        if not isinstance(item, dict):
            continue
        item = _preserve_national_hold(dict(item), item)
        key = _task_key(item)
        retained_by_key[key] = (_merge_queue_restrictions(retained_by_key[key], item)
                                if key in retained_by_key else item)
    ranked = [_merge_queue_restrictions(retained_by_key[task["task_key"]], task)
              if task["task_key"] in retained_by_key else task for task in ranked]
    # Scheduled worker can route public reference leads without fetching pages.
    # Do not change task identities or any publication/curator flags.
    from source_reference_catalog import reference_candidates
    from memory_brain import MemoryBrain
    reference_memory = MemoryBrain(root)
    reference_ids_by_domain = {}
    for task in ranked:
        domain = str(task.get("domain") or "GENERAL").upper()
        if domain not in reference_ids_by_domain:
            reference_ids_by_domain[domain] = [r["reference_id"] for r in reference_candidates(domains=[domain])]
        from official_source_discovery import reference_leads as discovered_official_leads
        official_leads=discovered_official_leads(task.get("entity_id"),domain,root)
        if official_leads:
            task["discovered_official_reference_leads"]=official_leads
        from official_heritage_catalogue import reference_leads as catalogue_leads
        catalogue_rows=catalogue_leads(task.get("entity_id"),domain,root)
        if catalogue_rows:
            task["official_heritage_catalogue_receipts"]=catalogue_rows
        task["reference_leads"] = list(dict.fromkeys([
            *reference_ids_by_domain[domain], *reference_memory.reference_ids_for_task(task)]))
    payload = {"ok":True,"version":"1.1.1","engines":{"gap":"1.0","change":"1.0","priority":"1.0"},
               "tasks":ranked,"task_count":len(ranked),"changed_candidates":changed,"planning_policy":BALANCED_POLICY,
               "deferred_material_change_keys":len(deferred),
               "skipped_unresolved_identity_records":skipped_unresolved,
               "skipped_verified_tasks":skipped_verified,"skipped_completed_tasks":skipped_completed,"updated_at":now(),
               "policy":"CANDIDATE_ONLY","source_discovery":{"reference_leads":len({rid for task in ranked for rid in task["reference_leads"]}),"additional_external_calls":0,"publication_authorized":False},
               "source_review":reference_memory.source_review_queue(ranked)}
    if include_national_review:
        from national_review_cycle import plan_cycle
        payload["national_review"] = plan_cycle(root)
    if ranked or candidates_path.exists() or quality_reviews:
        c=load_candidate_queue(candidates_path)
        existing = {}
        for item in c.get("items", []):
            if not isinstance(item, dict):
                continue
            item = _preserve_national_hold(dict(item), item)
            if item.get("task_type") == "KNOWLEDGE_GAP":
                retain_quality_review(item)
            if item.get("task_type") == "KNOWLEDGE_GAP" and not requires_curator_review(item) and not _refreshable(item):
                if not _scope_incomplete(item) and ledger.is_completed(item):
                    retain_quality_review(item)
                    continue
                if not _scope_incomplete(item) and verified_for_cycle(item):
                    continue
            key = _task_key(item)
            item = {**item, "task_key": key}
            existing[key] = _merge_queue_restrictions(existing[key], item) if key in existing else item
        for index, task in enumerate(ranked):
            prior = existing.get(task["task_key"], {})
            merged = _merge_queue_restrictions(prior, task) if prior else task
            existing[task["task_key"]] = merged
            # The persisted and returned executable task must be the same.
            ranked[index] = merged
        payload["source_review"] = reference_memory.source_review_queue(ranked)
        # Backpressure rather than evict unresolved research. Never write
        # a queue that the next cycle's bounded reader cannot load.
        if len(existing) > CANDIDATE_QUEUE_CAP:
            raise ValueError("Candidate research backlog exceeds bounded queue")
        c["items"] = list(existing.values())
        # Do not silently discard unresolved quality reviews on overflow.
        if len(quality_reviews)>5000:
            raise ValueError("Quality review backlog exceeds bounded queue")
        c["quality_review"]=list(quality_reviews.values())
        c["updated_at"]=now()
        if len((json.dumps(c,ensure_ascii=False,indent=2)+'\n').encode("utf8")) > CANDIDATE_QUEUE_MAX_BYTES:
            raise ValueError("Candidate research backlog exceeds bounded byte limit")
        save(candidates_path,c)
    payload["quality_review"]={"count":len(quality_reviews),
        "pending":[v["review"] for v in quality_reviews.values()][:cap],
        "external_calls":0,"publication_authorized":False}
    # Quality review scheduling is separate from candidate execution.
    if quality_reviews and cap > 0:
        from adaptive_learning_review import quality_curriculum
        payload["quality_review"]["curriculum"] = quality_curriculum(
            [v["review"] for v in quality_reviews.values()],limit=min(cap,5000))
    save(state_path,payload)
    return payload


def _task_key(task):
    """Stable identity for a learning task across 3-minute cycles."""
    national = _national_scope(task)
    qualifiers=claim_qualifiers(task)
    scopes=requested_claim_scopes(task)
    # Legacy unqualified keys stay stable. Existing scoped records are
    # re-indexed from fields, never inferred from a historical hash.
    def scoped_suffix(base, *, include_scopes=False):
        extra = {}
        if qualifiers: extra["qualifiers"]=qualifiers
        if include_scopes and scopes: extra["scopes"]=scopes
        return base + (":constraints:" + hashlib.sha256(json.dumps(extra,ensure_ascii=False,sort_keys=True).encode()).hexdigest()[:24] if extra else "")
    if national:
        # Namespace held national work separately from legacy tasks, even
        # when a refresh shares a knowledge key with another scope.
        identity = [task.get(key) for key in ("task_type", "knowledge_key", "entity_id",
                    "domain", "question", "question_id", "topic_id", "related_entity_id", "parent_task_id")]
        return scoped_suffix("national-held:" + hashlib.sha256(json.dumps(
            [national, identity], ensure_ascii=False).encode("utf8")).hexdigest()[:24], include_scopes=True)
    if task.get("task_type") == "KNOWLEDGE_REFRESH":
        base = "refresh:" + str(task.get("knowledge_key", ""))
        scope = [task.get(k) for k in ("entity_id", "entity", "domain", "question",
                 "question_id", "topic_id", "related_entity_id", "parent_task_id",
                 "parent_question_id")]
        # Keep legacy unscoped keys stable; separate distinct exact questions.
        if any(scope[3:]):
            base += ":scope:" + hashlib.sha256(json.dumps(
                scope, ensure_ascii=False).encode("utf8")).hexdigest()[:24]
        if requires_curator_review(task):
            base += ":review:" + hashlib.sha256(json.dumps([task.get(k) for k in _REVIEW_FIELDS if k != "stale"], ensure_ascii=False).encode("utf8")).hexdigest()[:24]
        return scoped_suffix(base, include_scopes=True)
    if task.get("task_type") == "KNOWLEDGE_GAP":
        identity = [str(task.get("entity_id") or task.get("entity") or task.get("place") or ""),
                    str(task.get("question") or ""), str(task.get("domain") or "GENERAL"),
                    str(task.get("candidate_id") or ""), str(task.get("identity_resolution_status") or ""),
                    bool(task.get("curator_approved_for_publication"))]
        if requires_curator_review(task):
            identity.extend(["REVIEW_REQUIRED", str(task.get("candidate_status") or ""),
                             str(task.get("publication_policy") or ""), str(task.get("publication_status") or "")])
        if task.get("parent_task_id") and task.get("question_id"):
            identity.extend([task["parent_task_id"], task["question_id"]])
        # Keep legacy keys for unscoped records and existing parent/question
        # pairs. Typed scope must distinguish otherwise identical questions.
        scope = [str(task.get(key) or "") for key in ("topic_id", "related_entity_id")]
        if not task.get("parent_task_id"):
            scope.append(str(task.get("question_id") or ""))
        if any(scope):
            identity.append(["typed-scope-v1", *scope])
        if task.get("required_claim_scopes"):
            identity.append(["required-claim-scopes-v1", requested_claim_scopes(task)])
        return scoped_suffix("gap:" + hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode("utf8")).hexdigest()[:24])
    return str(task.get("task_id") or task.get("knowledge_key") or task.get("id") or "").strip()

def main():
    from research_task_admission import local_execution_guard, research_stopped
    def held(state):
        return {"ok":False,"state":state,"tasks":[],"task_count":0,
                "policy":"CANDIDATE_ONLY","publication_authorized":False,
                "execution_authorized":False}
    if research_stopped():
        return held("HOLD_AUTOMATION_STOPPED")
    # Serialize scheduled entry points, including the festival sidecar.
    # run_once separately protects the shared file-backed learning queue.
    with local_execution_guard(BASE,"scheduler:learning-entry") as acquired:
        if not acquired:
            return held("HOLD_SCHEDULER_BUSY")
        if research_stopped():
            return held("HOLD_AUTOMATION_STOPPED")
        return _scheduled_main()

def _scheduled_main():
    from research_task_admission import research_stopped
    # Learn from auditable observations already produced by acquisition/sync.
    observations = []
    for path in [BASE/'data'/'acquisition'/'candidates.json', BASE/'data'/'acquisition'/'continuous_learning_candidates.json']:
        payload = load_candidate_queue(path) if path.name == CAND.name else load(path, {})
        rows = payload.get('records', payload.get('items', [])) if isinstance(payload, dict) else []
        observations.extend(rows if isinstance(rows, list) else [])
    smart = load(BASE/'data'/'warehouse'/'smart_knowledge_cache.json', {'profiles':{}})
    for profile in (smart.get('profiles', {}) if isinstance(smart, dict) else {}).values():
        observations.append({'knowledge_key':'smart:'+str(profile.get('name','')),'knowledge_value':profile,
            'source':'smart_knowledge','domain':'DESTINATION','max_age_hours':168,'source_availability':.8,
            'geo_relevance':1.0,'change_rate':.4})
    # Discover new events by geography, not just by existing festival names.
    # This is a separately bounded research queue; it cannot publish events.
    from festival_discovery_watch import plan_watch, WATCH_STATE
    result=run_once(observations, include_national_review=True)
    if result.get("ok") is not True or research_stopped():
        return result
    watch=plan_watch(BASE,load(WATCH_STATE,{}))
    if research_stopped():
        return {**result,"festival_discovery_watch":{"state":"HOLD_AUTOMATION_STOPPED",
                "live_search_executed":False,"publication_authorized":False}}
    save(WATCH_STATE,watch)
    return {**result,"festival_discovery_watch":{"queued":len(watch["tasks"]),
            "coverage_units":watch["coverage_units"],"live_search_executed":False,
            "publication_authorized":False}}

if __name__=='__main__': print(json.dumps(main(),ensure_ascii=False))
