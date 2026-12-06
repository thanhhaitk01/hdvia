"""HDVIA BETA 2.1 Knowledge Health metrics."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, Iterable

VERSION="2.4.2.3"


class KnowledgeHealth:
    VERSION=VERSION

    @staticmethod
    def normalize_records(rows: Iterable[Dict[str,Any]]) -> list[Dict[str,Any]]:
        """Normalize persisted active records without treating references as verified facts."""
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
            if status not in {"PUBLISHED", "ACTIVE", "ACTIVE_REFERENCE"}:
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

    @staticmethod
    def _verification_score(record: Dict[str, Any]) -> float:
        status = str(record.get("status") or "").upper()
        evidence_grade = str(record.get("evidence_grade") or "").upper()
        evidence_status = str(record.get("evidence_status") or "").upper()
        policy = str(record.get("publication_policy") or "").upper()
        if status in {"VERIFIED", "PUBLISHED"}:
            return 0.75 if evidence_grade in {"SINGLE_FAMILY", "SINGLE_SOURCE"} else 1.0
        if status in {"ACTIVE", "ACTIVE_REFERENCE"}:
            if status == "ACTIVE_REFERENCE" or evidence_status == "AUTO_SELECTED_OPEN_SOURCE" or "REFERENCE" in policy:
                return 0.5
            return 1.0
        return 0.5 if record.get("source") or record.get("source_url") else 0.0

    @staticmethod
    def _freshness_score(record: Dict[str, Any]) -> float:
        explicit = record.get("freshness_score")
        if isinstance(explicit, (int, float)):
            return max(0.0, min(1.0, float(explicit)))
        updated = record.get("updated_at") or record.get("collected_at") or record.get("validated_at")
        if not updated:
            return 0.5
        try:
            parsed = datetime.fromisoformat(str(updated).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds() / 86400)
        except (TypeError, ValueError, OverflowError):
            return 0.5
        if age_days <= 30:
            return 1.0
        if age_days <= 180:
            return 0.9
        if age_days <= 365:
            return 0.75
        return 0.55

    def score(self, records: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(records); n=len(rows)
        if not n:
            return {"version":VERSION,"records":0,"coverage":0.0,"verification":0.0,"freshness":0.0,"provenance":0.0,"overall":0.0}
        def avg(fn): return round(sum(fn(r) for r in rows)/n,3)
        verification=avg(self._verification_score)
        provenance=avg(lambda r: 1.0 if r.get("source") or r.get("source_url") else 0.0)
        freshness=avg(self._freshness_score)
        coverage=avg(lambda r: 1.0 if r.get("entity_id") and (r.get("answer") or r.get("content") or r.get("value")) else .25)
        overall=round(verification*.35+provenance*.2+freshness*.2+coverage*.25,3)
        return {"version":VERSION,"records":n,"coverage":coverage,"verification":verification,"freshness":freshness,"provenance":provenance,"overall":overall,"updated_at":datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")}
