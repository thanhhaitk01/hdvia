"""Read-only event leads from public search, never verified schedules."""
import json
from pathlib import Path
from datetime import datetime, date
from zoneinfo import ZoneInfo
from functools import lru_cache
from urllib.parse import urlsplit

FILE = Path(__file__).resolve().parent / "data/acquisition/event_reference_leads_v1.json"

@lru_cache(maxsize=1)
def _load():
    try:
        if FILE.stat().st_size > 256000:
            return ()
        doc = json.loads(FILE.read_text(encoding="utf-8"))
        if doc.get("version") != 1 or doc.get("publication_authorized") is not False:
            return ()
        rows = []
        seen = set()
        for r in doc["records"]:
            if (r.get("publication_authorized") is not False
                    or r.get("status") != "HOLD_FULL_TEXT_REVIEW"
                    or r.get("evidence_level") != "SEARCH_SNIPPET_ONLY"):
                return ()
            start, end, seen_on, due = (date.fromisoformat(r[k]) for k in
                                        ("start", "end", "observed_on", "review_due"))
            if not start <= end or not seen_on <= due <= end:
                return ()
            key = (r["entity_id"], r["title"], r["start"])
            if key in seen:
                return ()
            seen.add(key)
            urls = r["source_urls"]
            if not isinstance(urls, list) or not urls or len(urls) > 5:
                return ()
            for url in urls:
                p = urlsplit(url)
                if p.scheme != "https" or not p.hostname or p.username or p.password:
                    return ()
            rows.append({k:r[k] for k in ("entity_id","subject","title","start","end",
                                         "scope","source_urls","observed_on","review_due")})
        return tuple(rows)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ()

def event_leads_for_task(task, *, today=None):
    """Exact entity and domain only. Dates gate research leads, not truth."""
    if (str(task.get("domain") or "").upper() not in {"CURRENT", "FESTIVAL", "EVENT"}
            or str(task.get("identity_resolution_status") or "").startswith("HOLD_")
            or str(task.get("candidate_status") or "").startswith("HOLD_")):
        return []
    today = today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    out = []
    for row in _load():
        if row["entity_id"] != task.get("entity_id"):
            continue
        if not date.fromisoformat(row["observed_on"]) <= today <= date.fromisoformat(row["end"]):
            continue
        out.append({**row, "source_urls": list(row["source_urls"]),
                    "status": ("HOLD_FULL_TEXT_REVIEW" if today <= date.fromisoformat(row["review_due"])
                               else "HOLD_RECHECK_AND_FULL_TEXT_REVIEW"),
                    "evidence_level": "SEARCH_SNIPPET_ONLY", "verified": False,
                    "live_confirmed": False, "publication_authorized": False,
                    "additional_external_calls": 0})
    return out
