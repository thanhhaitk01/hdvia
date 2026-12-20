"""Append-only evidence-candidate ledger for autonomous place research.

Stores compact, source-attributed observations separately from the names-only
POI registry. Candidate evidence is never treated as published knowledge.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any, Dict, Iterable
import hashlib
import json
import fcntl
import os
from evidence_content import excerpt_digest, valid_content_binding


class ResearchEvidenceLedger:
    VERSION = "1.0.2"
    KEEP_KEYS = {
        "title", "label", "description", "extract", "snippet", "name", "id",
        "type", "lat", "lon", "address", "tags", "query", "search", "results",
        "entities", "pages", "elements", "claims", "statements", "sitelinks", "coordinates", "geometry", "properties", "wikidata", "url",
        "reference_only", "reference_ids", "page_id", "revision",
    }

    def __init__(self, root):
        self.path = Path(root) / "data" / "warehouse" / "research_evidence_candidates.jsonl"
        self._shared = None
        self._ids = set()
        self._file_size = -1
        if os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND", "file") != "file":
            from task_checkpoint_store import configured_task_checkpoints
            self._shared = configured_task_checkpoints()
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._load_index()

    @classmethod
    def compact_value(cls, value: Any, depth: int = 0) -> Any:
        if depth > 3:
            return None
        if isinstance(value, str):
            return value.strip()[:1800]
        if isinstance(value, (int, float, bool)) or value is None:
            return value
        if isinstance(value, list):
            return [cls.compact_value(item, depth + 1) for item in value[:8]]
        if isinstance(value, dict):
            out = {}
            for key, item in value.items():
                if str(key).lower() not in cls.KEEP_KEYS:
                    continue
                compact = cls.compact_value(item, depth + 1)
                # MediaWiki query.search rows sit below the ordinary depth
                # limit. Keep bounded reference pointers, not raw HTML snippets,
                # credentials or unreviewed claim content. These are candidates.
                if depth == 0 and key == "query" and isinstance(item, dict) and isinstance(item.get("search"), list):
                    hits = []
                    for hit in item["search"][:8]:
                        if not isinstance(hit, dict):
                            continue
                        page_id, title = hit.get("pageid"), hit.get("title")
                        if type(page_id) is not int or not 0 < page_id < 10**16:
                            continue
                        if not isinstance(title, str) or not title.strip():
                            continue
                        hits.append({"pageid": page_id, "title": title.strip()[:300]})
                    compact = dict(compact) if isinstance(compact, dict) else {}
                    if hits:
                        compact["search"] = hits
                    else:
                        compact.pop("search", None)
                if compact not in (None, "", [], {}):
                    out[str(key)] = compact
                if len(out) >= 16:
                    break
            return out
        return str(value)[:500]

    @staticmethod
    def _identity(row: Dict[str, Any]) -> str:
        # Versioned, unambiguous identity; observation timestamps and confidence
        # are intentionally excluded so repeated fetches remain idempotent.
        revision = row.get("revision_id")
        if type(revision) is not int or revision <= 0:
            revision = None
        identity = [
            "evidence-v2", row.get("candidate_id"), row.get("entity_id"),
            row.get("entity") if not (row.get("candidate_id") or row.get("entity_id")) else None,
            row.get("domain") or "GENERAL", row.get("question") or "",
            row.get("topic_id"), row.get("related_entity_id"),
            row.get("source"), row.get("source_url"), revision,
            row.get("value_excerpt"),
        ]
        # Preserve legacy IDs for unqualified observations. Explicit observed
        # identity/period differences must not collapse into one candidate.
        if row.get("observation_scope") or row.get("task_qualifiers"):
            identity.append(["scope-v3",row.get("observation_scope"),row.get("task_qualifiers")])
        encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, default=str)
        return "evc:" + hashlib.sha256(encoded.encode("utf8")).hexdigest()[:28]

    def _load_index(self):
        ids = set()
        try:
            raw = self.path.read_text(encoding="utf8") if self.path.exists() else ""
            for line in raw.splitlines():
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict) and row.get("evidence_id"):
                    ids.add(str(row["evidence_id"]))
                    # Index legacy rows by their retained scope as well. Never
                    # rewrite historical IDs or assume missing revision data.
                    if "value_excerpt" in row and row.get("source"):
                        ids.add(self._identity(row))
            self._file_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            self._file_size = -1
        self._ids = ids

    def get_shared(self, evidence_id: str):
        """Read an exact immutable candidate in explicit shared QA mode."""
        from knowledge_ledger import LedgerUnavailable
        if self._shared is None:
            raise LedgerUnavailable("Shared evidence storage is not enabled")
        if (not isinstance(evidence_id, str) or not evidence_id.startswith("evc:")
                or len(evidence_id) != 32
                or any(ch not in "0123456789abcdef" for ch in evidence_id[4:])):
            raise ValueError("Invalid evidence identity")
        checkpoint = self._shared.current("evidence:" + evidence_id)
        if checkpoint is None:
            return None
        row = checkpoint["payload"]
        if (checkpoint["revision"] != 1 or row.get("evidence_id") != evidence_id
                or row.get("publication_status") != "NOT_PUBLISHED"
                or not valid_content_binding(row)
                or self._identity(row) != evidence_id):
            raise LedgerUnavailable("Invalid shared evidence candidate")
        return row

    def _record_shared(self, row):
        from knowledge_ledger import LedgerUnavailable
        evidence_id = row["evidence_id"]
        # A candidate's identity is immutable; metadata-only replays retain
        # the first durable record, even when two workers race.
        if self.get_shared(evidence_id) is not None:
            return False
        result = self._shared.append("evidence:" + evidence_id, row, expected_revision=0)
        if result == "COMMITTED":
            return True
        if result in {"ALREADY_CURRENT", "STALE_REVISION"}:
            if self.get_shared(evidence_id) is not None:
                return False
        raise LedgerUnavailable("Could not confirm shared evidence candidate")

    def record(self, task: Dict[str, Any], observations: Iterable[Dict[str, Any]], *, status: str = "CANDIDATE", observation_statuses=None) -> Dict[str, Any]:
        written = skipped = 0
        evidence_ids = []
        observation_statuses = observation_statuses or {}
        for observation in observations or []:
            if not isinstance(observation, dict) or not observation.get("source"):
                continue
            compact = self.compact_value(observation.get("value"))
            # Keep the exact synthetic input binding for a reference-only
            # candidate. Never retain a raw document, or broaden claim fields.
            raw_value=observation.get("value")
            if (observation.get("reference_only") is True and isinstance(raw_value,dict)
                    and raw_value.get("reference_only") is True and raw_value.get("synthetic") is True):
                import re
                from official_document_adapter import FIXTURE_FORMATS
                source=observation.get("source")
                record_id=raw_value.get("record_id")
                digests={k:raw_value.get(k) for k in ("document_sha256","raw_document_sha256")}
                if (source in FIXTURE_FORMATS and raw_value.get("export_format")==FIXTURE_FORMATS[source]
                        and isinstance(record_id,str) and record_id.startswith("qa:") and len(record_id)<=160
                        and all(isinstance(v,str) and re.fullmatch(r"[0-9a-f]{64}",v) for v in digests.values())):
                    compact.update(synthetic=True,record_id=record_id,export_format=FIXTURE_FORMATS[source],**digests)

            if compact in (None, "", [], {}):
                continue
            try:
                content_sha256=excerpt_digest(compact)
            except (ValueError,TypeError,RecursionError):
                # Invalid non-finite or non-serializable observations cannot be bound.
                continue
            revision = observation.get("revision_id")
            row = {
                "entity_id": task.get("entity_id"),
                "candidate_id": task.get("candidate_id"),
                "entity": task.get("entity"),
                "domain": task.get("domain"),
                "question": task.get("question"),
                "topic_id": task.get("topic_id"),
                "related_entity_id": task.get("related_entity_id"),
                "source": observation.get("source"),
                "source_url": observation.get("source_url"),
                "revision_id": revision if type(revision) is int and revision > 0 else None,
                "source_family": observation.get("source_family"),
                "accessed_at": observation.get("accessed_at"),
                "confidence": observation.get("confidence"),
                "attribution": observation.get("attribution"),
                "value_excerpt": compact,
                "content_sha256": content_sha256,
                "evidence_status": observation_statuses.get(id(observation), status),
                "publication_status": "NOT_PUBLISHED",
                "version": self.VERSION,
            }
            qualifiers = ("valid_from","valid_to","as_of","time_scope","event_year","scope","unit","claim_slot")
            def bounded_scope(source, keys):
                return {key:source[key] for key in keys if key in source
                        and ((isinstance(source[key],str) and 0<len(source[key])<=500)
                             or type(source[key]) is int)}
            observed = bounded_scope(observation, (*qualifiers,"entity_id","candidate_id","topic_id",
                                                   "related_entity_id","domain","question"))
            # Keep observed identity only when it differs from the task;
            # avoid changing stable IDs for ordinary equivalent observations.
            observed = {k:v for k,v in observed.items() if k in qualifiers or v != task.get(k)}
            if observed:
                row["observation_scope"] = observed
            task_qualifiers = bounded_scope(task, qualifiers)
            if task_qualifiers:
                row["task_qualifiers"] = task_qualifiers
            evidence_id = self._identity(row)
            row["evidence_id"] = evidence_id
            if self._shared is not None:
                if self._record_shared(row):
                    written += 1
                else:
                    skipped += 1
                if evidence_id not in evidence_ids:
                    evidence_ids.append(evidence_id)
                continue
            with self.path.open("a+", encoding="utf8") as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                try:
                    current_size = self.path.stat().st_size if self.path.exists() else 0
                    if current_size != self._file_size:
                        self._load_index()
                    if evidence_id in self._ids:
                        skipped += 1
                        continue
                    f.seek(0, 2)
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    self._ids.add(evidence_id)
                    self._file_size = self.path.stat().st_size
                    written += 1
                finally:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        result = {"written": written, "skipped_existing": skipped, "status": status}
        if self._shared is not None:
            result["evidence_ids"] = evidence_ids
        return result
