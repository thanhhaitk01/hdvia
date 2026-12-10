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


class ResearchEvidenceLedger:
    VERSION = "1.0.1"
    KEEP_KEYS = {
        "title", "label", "description", "extract", "snippet", "name", "id",
        "type", "lat", "lon", "address", "tags", "query", "search", "results",
        "entities", "pages", "elements", "claims", "statements", "sitelinks", "coordinates", "geometry", "properties", "wikidata", "url",
    }

    def __init__(self, root):
        self.path = Path(root) / "data" / "warehouse" / "research_evidence_candidates.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ids = set()
        self._file_size = -1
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
            self._file_size = self.path.stat().st_size if self.path.exists() else 0
        except OSError:
            self._file_size = -1
        self._ids = ids

    def record(self, task: Dict[str, Any], observations: Iterable[Dict[str, Any]], *, status: str = "CANDIDATE") -> Dict[str, Any]:
        written = skipped = 0
        for observation in observations or []:
            if not isinstance(observation, dict) or not observation.get("source"):
                continue
            compact = self.compact_value(observation.get("value"))
            if compact in (None, "", [], {}):
                continue
            identity = "|".join([
                str(task.get("candidate_id") or task.get("entity_id") or task.get("entity") or ""),
                str(task.get("domain") or "GENERAL"),
                str(task.get("question") or ""),
                str(observation.get("source") or ""),
                json.dumps(compact, ensure_ascii=False, sort_keys=True, default=str),
            ])
            evidence_id = "evc:" + hashlib.sha256(identity.encode("utf8")).hexdigest()[:28]
            row = {
                "evidence_id": evidence_id,
                "entity_id": task.get("entity_id"),
                "candidate_id": task.get("candidate_id"),
                "entity": task.get("entity"),
                "domain": task.get("domain"),
                "question": task.get("question"),
                "source": observation.get("source"),
                "source_url": observation.get("source_url"),
                "source_family": observation.get("source_family"),
                "accessed_at": observation.get("accessed_at"),
                "confidence": observation.get("confidence"),
                "attribution": observation.get("attribution"),
                "value_excerpt": compact,
                "evidence_status": status,
                "publication_status": "NOT_PUBLISHED",
                "version": self.VERSION,
            }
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
        return {"written": written, "skipped_existing": skipped, "status": status}
