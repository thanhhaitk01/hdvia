"""HDVIA BETA 2.1 Knowledge Health metrics."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, Iterable
VERSION="2.4.2.3"
class KnowledgeHealth:
    VERSION=VERSION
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
