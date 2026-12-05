"""HDVIA BETA 2.1 Knowledge Health metrics."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, Iterable
VERSION="2.4.2.3"
class KnowledgeHealth:
    VERSION=VERSION

    @staticmethod
    def normalize_records(rows: Iterable[Dict[str,Any]]) -> list[Dict[str,Any]]:
        """Normalize active warehouse rows for evidence-based health scoring."""
        import json
        normalized = []
        for source_row in rows or []:
            try:
                row = dict(source_row)
                raw = row.get("payload_json")
                payload = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue
            status = str(row.get("status") or payload.get("status") or "").upper()
            if status not in {"PUBLISHED", "ACTIVE"}:
                continue
            content = next((str(payload.get(key) or "").strip() for key in
                            ("answer", "content", "overview", "guide_notes", "summary", "history", "culture", "food")
                            if str(payload.get(key) or "").strip()), "")
            if not content:
                continue
            entity_id = next((str(payload.get(key) or "").strip() for key in
                              ("entity_id", "destination_id", "admin_id", "entity", "place", "name", "slug", "title")
                              if str(payload.get(key) or "").strip()), "")
            if not entity_id:
                continue
            normalized.append({
                **payload,
                "kind": row.get("kind") or payload.get("kind") or "knowledge",
                "entity_id": entity_id,
                "answer": content,
                "status": status,
                "source": payload.get("source") or payload.get("source_url") or "",
                "updated_at": payload.get("updated_at") or row.get("updated_at") or row.get("created_at") or "",
            })
        return normalized

    def score(self, records: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(records); n=len(rows)
        if not n: return {"version":VERSION,"records":0,"coverage":0.0,"verification":0.0,"freshness":0.0,"provenance":0.0,"overall":0.0}
        def avg(fn): return round(sum(fn(r) for r in rows)/n,3)
        verification=avg(lambda r: 1.0 if str(r.get("status","")).upper() in {"VERIFIED","ACTIVE","ACTIVE_REFERENCE"} else .5 if r.get("source") else 0)
        provenance=avg(lambda r: 1.0 if r.get("source") or r.get("source_url") else 0)
        freshness=avg(lambda r: float(r.get("freshness_score",1.0 if r.get("updated_at") else .5)))
        coverage=avg(lambda r: 1.0 if r.get("entity_id") and (r.get("answer") or r.get("content") or r.get("value")) else .25)
        overall=round(verification*.35+provenance*.2+freshness*.2+coverage*.25,3)
        return {"version":VERSION,"records":n,"coverage":coverage,"verification":verification,"freshness":freshness,"provenance":provenance,"overall":overall,"updated_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")}
