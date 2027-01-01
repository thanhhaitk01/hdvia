"""HDVIA Knowledge Layer V1.

A deterministic, reviewable knowledge retrieval layer for the Beta 1.8.4
assistant. This is retrieval from curated source data, not model training.
"""
from request_timing import timed_phase
import json
import os
import re
from bisect import bisect_right
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
from itertools import chain
from time import perf_counter

import source_freshness
from destination_catalog import DESTINATIONS
from coverage_registry import RECOGNIZED_PLACES, _norm as registry_key
from knowledge_claims import (LedgerFormatError, claim_citations, requires_curator_review, has_public_evidence,
                              latest_claims, ledger_rows, read_packaged_ledger)
from knowledge_ledger import LedgerUnavailable, configured_postgres, postgres_enabled
from province_data import PROVINCES_CURRENT

BASE = os.path.dirname(__file__)
KNOWLEDGE_FILE = os.path.join(BASE, "data", "knowledge_base.json")
WAREHOUSE_KPD_FILE = os.path.join(BASE, "data", "warehouse", "khamphadisan_seed_2026.json")
PACKAGED_LEDGER = os.path.join(BASE, "data", "warehouse", "validated_knowledge.jsonl")
VERIFIED_KNOWLEDGE_FILE = PACKAGED_LEDGER

TYPED_SEED_FILE = os.path.join(BASE, "data", "warehouse", "typed_knowledge_seed_v3.json")
# Production seed contains individually reviewed, explicitly published claims only.


def _file_revision(path):
    """Metadata check only; no full-file read on a cache hit."""
    try:
        st = os.stat(path)
        return (str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    except FileNotFoundError:
        return (str(path), "MISSING")
    except OSError:
        return (str(path), "UNAVAILABLE")


@lru_cache(maxsize=1)
def _read_ledger(revision):
    if revision is None:
        return None
    if revision[0] is None:
        return tuple(json.loads(payload) for payload in revision[1])
    try:
        if revision[0] == PACKAGED_LEDGER:
            return read_packaged_ledger(revision[0])
        with open(revision[0], "rb") as stream:
            rows = tuple(ledger_rows(stream))
        return rows or None
    except (OSError, ValueError):
        return None


_request_ledger = ContextVar("knowledge_request_ledger", default=None)
_request_instant = ContextVar("knowledge_request_instant", default=None)
_request_knowledge = ContextVar("knowledge_request_observation", default=None)
_read_observer = ContextVar("knowledge_read_observer", default=None)
_stopped_qa_snapshot = ContextVar("knowledge_stopped_qa_snapshot", default=None)


@contextmanager
def stopped_qa_snapshot(ledger, *, supplement=None, target_sha=None, target_tree=None, instant=None):
    """Reuse one QA snapshot for a stopped-worker diagnostic in this context."""
    if (os.environ.get("VERCEL_ENV") != "qa" or os.environ.get("HDVIA_AUTOMATION_STOP") != "1"
            or _request_ledger.get() is not None or _stopped_qa_snapshot.get() is not None
            or ledger is not configured_postgres()):
        raise LedgerUnavailable("A stopped isolated QA ledger is required")
    snapshot = ledger.snapshot()
    summary = None
    if supplement is not None:
        from qa.reviewed_snapshot import extend_snapshot
        snapshot, summary = extend_snapshot(snapshot, supplement, target_sha=target_sha,
                                            target_tree=target_tree, instant=instant)
    token = _stopped_qa_snapshot.set(snapshot)
    try:
        yield snapshot, summary
    finally:
        _stopped_qa_snapshot.reset(token)


@contextmanager
def knowledge_read_scope():
    """Use one committed ledger view and effective instant throughout an answer."""
    if _request_ledger.get() is not None:
        yield
        return
    clock = _request_instant.set(source_freshness.datetime.now(timezone.utc))
    evidence_clock = source_freshness.evidence_request_instant.set(_request_instant.get())
    token = _request_ledger.set([])
    observation = _request_knowledge.set({})
    try:
        yield
    finally:
        _request_knowledge.reset(observation)
        _request_ledger.reset(token)
        source_freshness.evidence_request_instant.reset(evidence_clock)
        _request_instant.reset(clock)


def _file_ledger_revision(path):
    revision = _file_revision(path)
    if revision[0] == PACKAGED_LEDGER:
        revision += (_file_revision(revision[0] + ".sha256"),)
    return revision


@contextmanager
def observe_ledger_reads():
    """Count lookups inside a sub-operation without changing its shared snapshot.

    In a batch the outer caller already opened the ledger. This distinguishes
    an individual answer's real lookups from that preflight and its neighbours.
    """
    observation = {"lookups": 0}
    token = _read_observer.set(observation)
    try:
        yield observation
    finally:
        _read_observer.reset(token)


@timed_phase("ledger_ms")
def _ledger_revision():
    observation = _read_observer.get()
    if observation is not None:
        observation["lookups"] += 1
    scoped = _request_ledger.get()
    if scoped:
        return scoped[0]
    trace = _request_knowledge.get()
    started = perf_counter() if trace is not None else None
    authority = "PACKAGED_FILE"
    try:
        from production_knowledge_reader import production_read_enabled, production_snapshot
        if production_read_enabled():
            authority = "PRODUCTION_READER"
            revision = (None, production_snapshot())
        elif postgres_enabled():
            authority = "SHARED_POSTGRES"
            snapshot = _stopped_qa_snapshot.get()
            revision = (None, configured_postgres().snapshot() if snapshot is None else snapshot)
        else:
            revision = _file_ledger_revision(VERIFIED_KNOWLEDGE_FILE)
    except LedgerUnavailable:
        revision = None
    if scoped is not None:
        scoped.append(revision)
    if trace is not None:
        trace.update(authority=authority, snapshot_ms=(perf_counter() - started) * 1000)
    return revision


def request_knowledge_diagnostic():
    """Describe only the ledger view already selected by this response."""
    scoped = _request_ledger.get()
    trace = _request_knowledge.get() or {}
    if not scoped:
        state, detail = "NOT_REQUESTED", "NO_LEDGER_ACCESS"
    elif scoped[0] is None:
        state, detail = "LEDGER_UNAVAILABLE", "READER_UNAVAILABLE"
    else:
        revision = scoped[0]
        rows = _read_ledger(revision)
        if rows is None:
            state = "LEDGER_UNAVAILABLE"
            detail = "PACKAGED_INPUT_MISSING" if revision[1] == "MISSING" else "PACKAGED_INPUT_UNREADABLE"
        else:
            state = "LEDGER_VIEW_AVAILABLE"
            detail = ("EMPTY_CURRENT_VIEW" if not rows else
                      "NO_PUBLIC_CURRENT_REVISION" if trace.get("public_claim_count") == 0 else
                      "CURRENT_VIEW_AVAILABLE")
    result = {"state": state, "detail": detail, "publication_authorized": False}
    if "authority" in trace:
        result.update(authority=trace["authority"], snapshot_ms=round(trace["snapshot_ms"], 3))
    return result


def load_current_ledger(path=None):
    """Current revisions for research bookkeeping, without the publication seed."""
    from production_knowledge_reader import production_read_enabled
    # An explicit legacy path is not permission to bypass the selected
    # shared production reader. Research and synthesis use one authority.
    revision = (_ledger_revision() if path is None or postgres_enabled() or production_read_enabled()
                else _file_ledger_revision(path))
    return tuple(latest_claims(_read_ledger(revision) or ()).values())


def scoped_qa_version():
    """Recheck the same isolated authority without a full ledger read."""
    if (os.environ.get("VERCEL_ENV") != "qa" or not postgres_enabled()
            or _request_ledger.get() is not None):
        raise LedgerUnavailable("Scoped trial requires a separate isolated QA read")
    return configured_postgres().scoped_version()


def load_scoped_qa_claims(pairs, *, limit=2000):
    """Trial read boundary; exact current, public-evidence rows only.

    Do not mix with an existing full-ledger request snapshot, fall back to
    files, or connect to production. No writes, network providers or grants.
    """
    if (os.environ.get("VERCEL_ENV") != "qa" or not postgres_enabled()
            or _request_ledger.get() is not None):
        raise LedgerUnavailable("Scoped trial requires a separate isolated QA read")
    version, rows = configured_postgres().scoped_snapshot(pairs, limit=limit)
    return version, tuple(row for row in rows if has_public_evidence(row))


def load_scoped_qa_subjects(entity_ids, *, incoming=False, limit=2000):
    """Same isolated authority boundary as exact facet retrieval."""
    if (os.environ.get("VERCEL_ENV") != "qa" or not postgres_enabled()
            or _request_ledger.get() is not None):
        raise LedgerUnavailable("Scoped trial requires a separate isolated QA read")
    version, rows = configured_postgres().scoped_subject_snapshot(entity_ids, incoming=incoming, limit=limit)
    return version, tuple(row for row in rows if has_public_evidence(row))


@timed_phase("typed_read_ms")
def load_typed_claims():
    # Owner-authorized isolated evaluation only. No staging publication or
    # production fallback; all three gates must be present.
    seed = TYPED_SEED_FILE
    if (os.environ.get("VERCEL_ENV") == "preview"
            and os.environ.get("HDVIA_BETA3_COGNITION_PREVIEW") == "1"
            and os.environ.get("HDVIA_PREVIEW_TYPED_SEED") == "1"):
        seed = os.path.join(BASE, "data", "staging", "beta3", "typed_knowledge_seed_v3.json")
    revisions = _file_revision(seed), _ledger_revision()
    effective_at = _effective_at(revisions)
    rows = _load_typed_claims_revision(*revisions, effective_at)
    trace = _request_knowledge.get()
    if trace is not None:
        # Keep the exact input selected for this request. The process-level
        # one-entry LRU can be evicted by an unrelated concurrent request.
        if trace.get("authority") == "PRODUCTION_READER":
            trace.setdefault("review_input", rows)
        trace["public_claim_count"] = len(rows)
    return rows


def is_review_input(rows):
    """Require the object obtained in this reader scope, not a supplied copy."""
    trace = _request_knowledge.get()
    return bool(trace and rows and trace.get("authority") == "PRODUCTION_READER"
                and trace.get("review_input") is rows)


@lru_cache(maxsize=1)
def _folded_claims(seed_revision, ledger_revision):
    """Fold reviewed seed claims and ledger revisions before checking evidence."""
    ledger = _read_ledger(ledger_revision)
    if ledger is None:
        return ()  # An unavailable ledger may hide a withdrawal.
    if ledger_revision[0] is None:
        # The shared ledger is authoritative after its reviewed import.
        return tuple((row, True) for row in ledger)
    seed_rows = []
    try:
        with open(seed_revision[0], encoding="utf-8") as stream:
            seed = json.load(stream)
        if isinstance(seed, dict) and isinstance(seed.get("records"), list):
            seed_rows = seed["records"]
    except (OSError, ValueError):
        pass
    latest = latest_claims(chain(seed_rows, ledger))
    ledger_rows_set = {id(row) for row in ledger}
    return tuple((row, id(row) in ledger_rows_set) for row in latest.values())


@lru_cache(maxsize=1)
def _effective_boundaries(seed_revision, ledger_revision):
    # All nonempty valid_to values are excluded by the withdrawal policy.
    # Parse starts once per revision with the same Vietnam/ISO rules as evidence.
    starts = set()
    for row, _ in _folded_claims(seed_revision, ledger_revision):
        if row.get("valid_to"):
            continue
        provenance = row.get("provenance")
        for item in chain((row,), provenance if isinstance(provenance, list) else ()):
            if not isinstance(item, dict) or not item.get("valid_from") or item.get("valid_to"):
                continue
            try:
                starts.add(source_freshness._bound(item["valid_from"]))
            except (ValueError, TypeError, OverflowError):
                continue  # has_public_evidence rejects malformed validity.
    return tuple(sorted(starts))


def _effective_at(revisions):
    boundaries = _effective_boundaries(*revisions)
    # A warm index must change at each record OR source effective start.
    now = _request_instant.get() or source_freshness.evidence_instant()
    index = bisect_right(boundaries, now)
    return boundaries[index - 1] if index else datetime.min.replace(tzinfo=timezone.utc)


@lru_cache(maxsize=1)
@timed_phase("evidence_filter_ms")
def _current_public_claims(seed_revision, ledger_revision, effective_at=None):
    return tuple((row, from_ledger) for row, from_ledger in _folded_claims(seed_revision, ledger_revision)
                 if has_public_evidence(row, now=effective_at))


@lru_cache(maxsize=1)
def _load_typed_claims_revision(seed_revision, ledger_revision, effective_at):
    return tuple(row for row, _ in _current_public_claims(seed_revision, ledger_revision, effective_at))

# Preserve the existing test/admin cache-clear interface.
load_typed_claims.cache_clear = _load_typed_claims_revision.cache_clear
load_typed_claims.cache_info = _load_typed_claims_revision.cache_info



def load_reference_warehouse():
    return _load_reference_warehouse_revision(_file_revision(WAREHOUSE_KPD_FILE))


@lru_cache(maxsize=1)
def _load_reference_warehouse_revision(revision):
    """Load compact, source-attributed reference records for destination QA.

    These are not model-training data and are not treated as verified facts merely
    because they came from an editorial travel source.
    """
    try:
        with open(revision[0], "r", encoding="utf-8") as f:
            payload=json.load(f)
        if not isinstance(payload,dict) or not isinstance(payload.get("records"),list):
            return []
        # The source container determines the trust class, not a legacy
        # row's self-declared status or absent source_type.
        return [{**row,"source_type":"editorial_reference","status":"REFERENCE",
                 "publication_authorized":False}
                for row in payload["records"] if isinstance(row,dict)]
    except (FileNotFoundError, json.JSONDecodeError):
        return []


load_reference_warehouse.cache_clear = _load_reference_warehouse_revision.cache_clear
load_reference_warehouse.cache_info = _load_reference_warehouse_revision.cache_info


def _tokens(text):
    return set(re.findall(r"[\wÀ-ỹĐđ]+", (text or "").lower(), flags=re.UNICODE))


def load_knowledge():
    return _load_knowledge_revision(_file_revision(KNOWLEDGE_FILE))


@lru_cache(maxsize=1)
def _load_knowledge_revision(revision):
    with open(revision[0], "r", encoding="utf-8") as f:
        data = json.load(f)
    return data


load_knowledge.cache_clear = _load_knowledge_revision.cache_clear
load_knowledge.cache_info = _load_knowledge_revision.cache_info


def load_verified_knowledge():
    """Load publishable current ledger claims for legacy search."""
    revisions = _public_revisions()
    return _load_verified_knowledge_revision(revisions, _effective_at(revisions))


def _public_revisions():
    # The legacy search route never reads the optional preview seed.
    return _file_revision(TYPED_SEED_FILE), _ledger_revision()


def shared_knowledge_authority():
    """One authority selector for retrieval and answer composition."""
    from production_knowledge_reader import production_read_enabled
    return postgres_enabled() or production_read_enabled()


def _retrieval_revisions():
    """Bind cached ranking and exact lookups to every indexed source revision.

    File metadata avoids a full content read on warm queries. This is cache
    invalidation between requests, not a transactional multi-file snapshot.
    """
    shared=shared_knowledge_authority()
    # Bind cache entries to the selected knowledge authority. A warm legacy
    # file cache cannot become a fallback for the shared ledger.
    public = _public_revisions()
    return (*public, _file_revision(KNOWLEDGE_FILE),
            _file_revision(WAREHOUSE_KPD_FILE), _effective_at(public),
            "SHARED_LEDGER_ONLY" if shared else "LEGACY_FILE_MODE")


@lru_cache(maxsize=1)
def _load_verified_knowledge_revision(revisions, effective_at=None):
    rows = []
    for record, from_ledger in _current_public_claims(*revisions, effective_at):
        if not from_ledger:
            continue
        value = record.get("value")
        entity = str(record.get("entity") or record.get("place") or "").strip()
        # Quantitative and structured facts need the typed path's unit and
        # temporal checks before rendering.
        if not isinstance(value, str) or not value.strip() or not entity or record["topic_id"].startswith("topic:31/"):
            continue
        # The legacy text index cannot enforce a relation, measurement
        # scope, or historical snapshot. Keep these records in the typed
        # warehouse rather than silently erasing their qualifiers.
        if any(record.get(key) is not None for key in
               ("related_entity_id", "as_of", "scope", "valid_from", "unit")):
            continue
        question = str(record.get("question") or "").strip()
        domain = str(record.get("domain") or "").strip()
        citations = claim_citations(record, now=effective_at)
        urls = [item.get("url") or item["source_url"] for item in citations]
        rows.append({
            "id": record["knowledge_id"],
            **({"claim_scope": record["claim_scope"]} if isinstance(record.get("claim_scope"), str) else {}),
            **({"revision": record["revision"]} if type(record.get("revision")) is int
               and record["revision"] >= 1 else {}),
            "heritage_subject": record.get("heritage_subject") if record["topic_id"] == "topic:16/inscription" else None,
            "entity_id": record["entity_id"],
            "topic_id": record["topic_id"],
            "claim_ids": [record["knowledge_id"]],
            "destination": entity,
            "place": entity,
            "title": question or f"{entity} – {domain or 'tri thức đã xác minh'}",
            "category": domain,
            "topic": domain,
            "domain": domain,
            "summary": value.strip()[:4000],
            "content": value.strip()[:12000],
            "keywords": [entity, domain, question],
            "source": "HDVIA Verified Knowledge Warehouse",
            "source_type": "verified_knowledge",
            "status": "VERIFIED",
            "updated_at": record.get("updated_at"),
            "provenance": citations,
            "sources": urls,
            "source_urls": urls,
        })
    return rows


load_verified_knowledge.cache_clear = _load_verified_knowledge_revision.cache_clear
load_verified_knowledge.cache_info = _load_verified_knowledge_revision.cache_info


def eligible_verified_row(item):
    """Explicit verified status is necessary for legacy retrieval.

    This predicate is not a substitute for the publication ledger's evidence
    checks. A reference or explicit publication hold cannot be upgraded by
    a missing or contradictory legacy status.
    """
    return (isinstance(item,dict)
            and item.get("status")=="VERIFIED"
            and item.get("source_type") not in {"editorial_reference","catalog_reference"}
            and not item.get("catalog")
            and item.get("source") not in {"HDVIA Destination Catalog","HDVIA Vietnam Coverage Registry"}
            and not requires_curator_review(item)
            and item.get("publication_status") in (None,"APPROVED_FOR_PUBLICATION"))


def _retrieval_scope_keys(item):
    """Use exactly the same identity precedence as the scope predicate."""
    eid = item.get("entity_id")
    if eid:
        return (("id", eid),) if isinstance(eid, str) else ()
    labels = [item.get("destination"), item.get("place")]
    if not any(labels):
        labels = [item.get("title")]
    return tuple(dict.fromkeys(("name", _norm(label)) for label in labels
                               if isinstance(label, str) and label))


class _KnowledgeIndex(tuple):
    """One revision-bound index, sharing references rather than copying facts."""
    def __new__(cls, rows):
        from array import array
        from collections import defaultdict
        index = super().__new__(cls, rows)
        by_place = defaultdict(list)
        by_entity = defaultdict(list)
        # Small stores are faster to scan. Larger stores use compact token
        # postings when the index fits a bounded memory allowance.
        postings = {} if len(index) >= 1024 else None
        # Scoped questions with common Vietnamese words otherwise scan most
        # of the token index. Store compact ordinal postings, including the
        # legacy reference rows, without treating those as verified evidence.
        scope_postings = {} if len(index) >= 1024 else None
        scope_memberships = 0
        memberships = 0
        for ordinal, (item, tokens) in enumerate(index):
            if scope_postings is not None:
                keys = _retrieval_scope_keys(item)
                scope_memberships += len(keys)
                if scope_memberships > 2_000_000:
                    scope_postings = None
                else:
                    for key in keys:
                        if key not in scope_postings:
                            if len(scope_postings) >= 50_000:
                                scope_postings = None
                                break
                            scope_postings[key] = array("I")
                        scope_postings[key].append(ordinal)
            if postings is not None:
                memberships += len(tokens)
                if memberships > 2_000_000:
                    postings = None
                else:
                    for token in tokens:
                        if token not in postings:
                            if len(postings) >= 50_000:
                                postings = None
                                break
                            postings[token] = array("I")
                        postings[token].append(ordinal)
            if eligible_verified_row(item):
                key = _norm(item.get("destination") or item.get("place") or "")
                if key:
                    by_place[key].append((ordinal, item))
                eid = item.get("entity_id")
                if isinstance(eid, str) and eid:
                    by_entity[eid].append((ordinal, item))
        index.by_entity = {key: tuple(values) for key, values in by_entity.items()}
        index.by_place = {key: tuple(values) for key, values in by_place.items()}
        index.token_postings = postings
        index.scope_postings = scope_postings
        return index

    def candidate_rows(self, query_tokens, *, scope=None):
        """Select all token-overlap rows, retaining the original order."""
        if scope is not None and self.scope_postings is not None:
            names, ids = scope
            keys = [("name", name) for name in names] + [("id", eid) for eid in ids]
            scoped = [self.scope_postings[key] for key in keys if key in self.scope_postings]
            if sum(map(len, scoped)) < len(self) // 2:
                ordinals = set()
                for posting in scoped:
                    ordinals.update(posting)
                return (self[i] for i in sorted(ordinals) if query_tokens & self[i][1])
        if self.token_postings is None:
            return self
        lists = [self.token_postings[token] for token in query_tokens
                 if token in self.token_postings]
        # Broad/common words can cover most of the index. In that case a
        # linear scan avoids allocating and sorting a large candidate set.
        if sum(map(len, lists)) >= len(self) // 2:
            return self
        ordinals = set()
        for posting in lists:
            ordinals.update(posting)
        return (self[i] for i in sorted(ordinals))

    def exact_places(self, names, entity_ids=()):
        ids = set(entity_ids)
        matches = {}
        for name in set(names):
            for ordinal,item in self.by_place.get(name, ()):
                if not ids or not item.get("entity_id") or item["entity_id"] in ids:
                    matches[ordinal] = item
        for eid in ids:
            for ordinal,item in self.by_entity.get(eid, ()):
                matches[ordinal] = item
        return tuple(matches[ordinal] for ordinal in sorted(matches))


@lru_cache(maxsize=1)
def _knowledge_index(revisions):
    """Pre-tokenize curated entries so repeated HDV questions stay fast.

    The index is deterministic and read-only; it changes retrieval performance,
    not the underlying knowledge or ranking semantics.
    """
    rows=[]
    legacy=() if revisions[-1]=="SHARED_LEDGER_ONLY" else chain(
        load_knowledge().get("entries", []), load_reference_warehouse())
    for item in chain(legacy,_load_verified_knowledge_revision(revisions[:2], revisions[-2])):
        hay = " ".join([
            item.get("title", ""), item.get("destination", ""),
            item.get("category", ""), item.get("summary", ""),
            " ".join(item.get("keywords", [])), item.get("content", "")
        ]).lower()
        if not item.get("summary"):
            item = {**item, "summary": item.get("content", "")[:600], "id": item.get("id") or item.get("knowledge_id", "")}
        rows.append((item, _tokens(hay)))
    return _KnowledgeIndex(rows)


def _matches_retrieval_scope(item, scope):
    """Exact entity IDs take precedence over legacy name-only records."""
    if scope is None:
        return True
    names, ids = scope
    eid = item.get("entity_id")
    if eid:
        return isinstance(eid, str) and eid in ids
    labels = [item.get("destination"), item.get("place")]
    if not any(labels):
        labels = [item.get("title")]
    return any(isinstance(label, str) and _norm(label) in names for label in labels if label)


@lru_cache(maxsize=4096)
def _search_knowledge_cached(query_norm: str, limit: int, intent: str, revisions, scope=None):
    """Rank evidence by semantic signals instead of raw token count.

    Signals: exact phrase, place/topic overlap, curated-source priority and
    freshness/status. This is deterministic retrieval, not model training.
    """
    q = _tokens(query_norm)
    if not q:
        return ()
    intent_map = {
        "HISTORY": {"lịch sử", "di sản", "triều đại", "vua", "chiến tranh"},
        "CULTURE": {"văn hóa", "phong tục", "truyền thống", "di sản"},
        "FOOD": {"ẩm thực", "món ăn", "đặc sản", "ăn gì", "nhà hàng"},
        "GUIDE_SCRIPT": {"thuyết minh", "giới thiệu", "kịch bản", "nói với khách"},
        "DESTINATION": {"điểm đến", "tham quan", "nổi tiếng", "có gì", "check-in"},
        "EXPERIENCE": {"kinh nghiệm", "trải nghiệm", "mẹo", "lưu ý"},
        "FESTIVAL": {"lễ hội", "sự kiện", "ngày hội"},
        "CURRENT_EVENTS": {"hôm nay", "ngày mai", "đang diễn ra", "sự kiện"},
        "ITINERARY": {"lịch trình", "hành trình", "3 ngày", "4 ngày", "5 ngày"},
    }
    wanted = intent_map.get(intent, set())
    def candidates():
        index = _knowledge_index(revisions)
        rows = index.candidate_rows(q, scope=scope) if isinstance(index, _KnowledgeIndex) else index
        for item, t in rows:
            if not _matches_retrieval_scope(item, scope):
                continue
            # Reject zero-overlap entries before rebuilding their search text.
            # This preserves the score, ordering and revision-aware cache contract.
            overlap = len(q & t)
            if not overlap:
                continue
            title = (item.get("title") or "").lower()
            dest = (item.get("destination") or item.get("place") or "").lower()
            topic = (item.get("category") or item.get("topic") or "").lower()
            keywords = " ".join(item.get("keywords", [])).lower()
            hay = " ".join([title, dest, topic, keywords, item.get("summary", ""), item.get("content", "")]).lower()
            score = overlap * 1.0
            # Exact phrase is a much stronger signal than isolated words.
            if query_norm in hay:
                score += 4.0
            for phrase in wanted:
                if phrase in hay:
                    score += 1.5
            if dest and dest in query_norm:
                score += 3.0
            if topic and any(tok in topic for tok in q):
                score += 1.0
            status = str(item.get("status", "UNKNOWN")).upper()
            source = str(item.get("source", ""))
            if source == "HDVIA Destination Catalog":
                score += 2.0
            elif status == "REFERENCE":
                score += 0.5
            elif status == "DISCOVERY_SOURCE":
                score -= 0.25
            yield score, item

    # Keep only the requested top results in memory on the normal path.
    # nsmallest preserves stable tie ordering for equal keys.
    key = lambda x: (-x[0], x[1].get("id", x[1].get("knowledge_id", "")))
    if isinstance(limit, int) and limit >= 0:
        from heapq import nsmallest
        selected = nsmallest(limit, candidates(), key=key)
    else:
        # Preserve historical slice semantics for unusual caller limits.
        selected = sorted(candidates(), key=key)[:limit]
    return tuple(item for _, item in selected)



def _norm(s):
    return " ".join(re.findall(r"[\wÀ-ỹĐđ]+", (s or "").lower(), flags=re.UNICODE))


@lru_cache(maxsize=4096)
def catalog_entries(query=""):
    """Return structured catalog knowledge when curated KB has no direct hit.

    This is intentionally limited to fields already present in the destination/province
    catalog. It never fabricates historical or cultural facts for a place that lacks
    curated fields.
    """
    q=_norm(query)
    out=[]
    for d in DESTINATIONS:
        # Only an exact destination identity may load its destination catalog.
        # A landmark highlight must never inherit the parent city's full profile.
        names=[d.get("name", ""), d.get("slug", "")]
        if q and any(_norm(n) == q for n in names if _norm(n)):
            out.append({"id":"catalog-"+d["slug"],"destination":d["name"],"category":"Destination Catalog",
                        "title":d["name"]+" – hồ sơ điểm đến",
                        "summary":d.get("overview", ""), "content":d.get("overview", ""),
                        "keywords":names, "catalog":d, "source":"HDVIA Destination Catalog",
                        "status":"REFERENCE","source_type":"catalog_reference",
                        "publication_authorized":False})
    for p in PROVINCES_CURRENT:
        # Tourism hubs are recognized as related places elsewhere; they are not
        # interchangeable with the province's own catalog record.
        names=[p.get("name", ""), *(p.get("aliases") or [])]
        if q and any(_norm(n) == q for n in names if _norm(n)):
            out.append({"id":"province-"+p["slug"],"destination":p["name"],"category":"Vietnam Tourism Coverage",
                        "title":p["name"]+" – phạm vi du lịch",
                        "summary":f"{p.get('name','')} thuộc {p.get('region','')}. Các trung tâm/địa danh du lịch được registry nhận diện gồm: {', '.join(p.get('tourism_hubs') or [])}.",
                        "content":"Đây là dữ liệu nhận diện và phạm vi coverage; chưa phải bộ thuyết minh đã kiểm duyệt cho từng địa danh.",
                        "keywords":names, "catalog":p, "source":"HDVIA Vietnam Coverage Registry",
                        "status":"REFERENCE","source_type":"catalog_reference",
                        "publication_authorized":False})
    if q and not out:
        key = registry_key(query)
        place = RECOGNIZED_PLACES.get(key)
        if place and place.get("kind") in {"landmark", "tourism-hub"} and place.get("province"):
            name, parent = place["name"], place["province"]
            out.append({"id": f"registry-{key}",
                        "destination": name, "category": "Vietnam Tourism Coverage",
                        "title": name, "summary": f"{name} được ghi trong danh mục du lịch của {parent}.",
                        "status": "REFERENCE", "keywords": [name], "source": "HDVIA Vietnam Coverage Registry",
                        "source_type":"catalog_reference","publication_authorized":False})
    return out

@lru_cache(maxsize=1024)
def _exact_place_claims(names, revisions, entity_ids=()):
    """Return curated/verified claims by resolved identity or legacy exact name."""
    accepted = set(names)
    ids = set(entity_ids)
    index = _knowledge_index(revisions)
    if isinstance(index, _KnowledgeIndex):
        return index.exact_places(accepted, ids)
    # Compatibility for alternate/test index implementations.
    return tuple(item for item, _ in index
                 if (item.get("entity_id") in ids or
                     (_norm(item.get("destination") or item.get("place") or "") in accepted
                      and (not ids or not item.get("entity_id"))))
                 and eligible_verified_row(item))


def exact_place_claims(names, *, entity_ids=()):
    normalized = tuple(sorted({_norm(str(name)) for name in names if name}))
    ids = tuple(sorted({eid for eid in entity_ids if isinstance(eid,str) and eid}))
    return deepcopy(list(_exact_place_claims(normalized, _retrieval_revisions(), ids))) if normalized or ids else []


@timed_phase("retrieval_ms")
def search_knowledge(query, limit=5, intent=None, *, scope=None):
    """Return relevant curated entries with deterministic cached retrieval."""
    query_norm = _norm(query)
    if not query_norm:
        return []
    revisions=_retrieval_revisions()
    if scope is not None:
        names, ids = scope
        scope = (tuple(sorted({_norm(name) for name in names if isinstance(name,str) and _norm(name)})),
                 tuple(sorted({eid for eid in ids if isinstance(eid,str) and eid})))
        if not any(scope):
            return []
    # Scope is part of the cache key: a result for one resolved place
    # must not be reused for another entity with the same query text.
    result = list(_search_knowledge_cached(query_norm, limit, intent or "", revisions, scope)
                  if scope is not None else _search_knowledge_cached(query_norm, limit, intent or "", revisions))
    # Shared knowledge authority must not be displaced by an unpublished
    # catalog row. Explicit recognition/catalog consumers remain separate.
    # Retain the historical catalog behavior only in legacy file mode.
    catalog_hits = [] if revisions[-1]=="SHARED_LEDGER_ONLY" else [
        hit for hit in catalog_entries(query) if _matches_retrieval_scope(hit, scope)]
    if catalog_hits and not any((h.get("source") in ("HDVIA Vietnam Coverage Registry", "HDVIA Destination Catalog") or str(h.get("id","")).startswith(("catalog-","province-"))) for h in result):
        if len(result) >= limit:
            result = result[:max(0, limit-1)] + catalog_hits[:1]
        else:
            result.append(catalog_hits[0])

    if len(result) < limit:
        seen={item.get("id") for item in result}
        query_tokens = _tokens(query_norm)
        for item in (() if revisions[-1]=="SHARED_LEDGER_ONLY" else load_reference_warehouse()):
            if not _matches_retrieval_scope(item, scope):
                continue
            hay = _tokens(" ".join([item.get("title",""), item.get("place",""), item.get("topic",""), item.get("content",""), " ".join(item.get("keywords",[]))]))
            if query_tokens & hay and item.get("knowledge_id") not in seen:
                result.append({**item, "id": item.get("knowledge_id"), "category": item.get("topic"), "summary": item.get("content",""), "destination": item.get("place",""), "status":"REFERENCE", "source_type":"editorial_reference","publication_authorized":False})
                seen.add(item.get("knowledge_id"))
                if len(result)>=limit: break
        for item in catalog_hits:
            if item.get("id") not in seen:
                result.append(item); seen.add(item.get("id"))
                if len(result)>=limit: break
    # The index holds shared mutable dictionaries. Isolate public callers,
    # including nested provenance and source lists; preserve ranking/cache keys.
    return deepcopy(result)


def answer_from_knowledge(query, limit=3):
    """Build reader-facing prose only from curated/verified knowledge.

    Editorial references remain attached to the returned evidence for internal
    review, but their titles, publisher names and raw excerpts are never rendered.
    """
    hits = search_knowledge(query, limit=limit)
    if not hits:
        return None, []
    approved = [
        item for item in hits
        if eligible_verified_row(item)
    ]
    if not approved:
        return "HDVIA hiện chưa có đủ thông tin đã được thẩm định để trình bày nội dung này.", hits
    lines = []
    for item in approved:
        catalog = item.get("catalog") or {}
        title = str(catalog.get("name") or item.get("destination") or "").strip()
        detail = str(item.get("summary") or item.get("content") or "").strip()
        if detail:
            lines.append(f"{title}: {detail}" if title else detail)
    return ("\n".join(lines) if lines else "HDVIA hiện chưa có đủ thông tin đã được thẩm định để trình bày nội dung này."), hits

