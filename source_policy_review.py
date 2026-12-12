"""Policy classification for held references, never a network authorization."""
import json
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from source_reference_catalog import reference_locator

POLICY_PATH = Path(__file__).resolve().parent / "data/acquisition/source_policy_review_v1.json"
CLASSES = {"OPEN_DATA_IMPORT_CANDIDATE", "LIMITED_SERVICE_NOT_BULK",
           "NONCOMMERCIAL_SERVICE_ONLY", "ASSET_LEVEL_REVIEW_REQUIRED"}

@lru_cache(maxsize=1)
def policy_snapshot():
    try:
        doc = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
        if doc.get("publication_authorized") is not False:
            return {}, None
        reviewed = date.fromisoformat(doc["reviewed_on"])
        due = date.fromisoformat(doc["review_due"])
        if reviewed >= due:
            return {}, None
        rows = {}
        for row in doc["rows"]:
            parsed = reference_locator(row.get("locator"))
            if (parsed is None or parsed[0] != row["locator"] or row["locator"] in rows
                    or row.get("classification") not in CLASSES
                    or not row.get("policy_urls")
                    or any(not isinstance(u, str) or not u.startswith("https://") for u in row["policy_urls"])):
                return {}, None
            rows[row["locator"]] = dict(row)
        return rows, (reviewed, due)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}, None

def classify_reference(locator, *, today=None):
    from source_registry import BLOCKED_AUTO_HOSTS
    parsed = reference_locator(locator)
    result = {"classification": "REFERENCE_ONLY_UNREVIEWED", "policy_urls": [],
              "policy_reviewed": False, "free_collection_authorized": False,
              "automatic_collection": False, "claim_verified": False,
              "publication_authorized": False}
    if parsed is None:
        return {**result, "classification": "REJECT_INVALID_LOCATOR"}
    canonical, host, stripped = parsed
    if any(host == d or host.endswith("." + d) for d in BLOCKED_AUTO_HOSTS):
        return {**result, "classification": "REFERENCE_ONLY_NO_AUTO_COLLECTION"}
    if stripped or not canonical.startswith("https://"):
        return {**result, "classification": "HOLD_EXACT_DOCUMENT_REVIEW"}
    rows, dates = policy_snapshot()
    now = today or datetime.now(timezone.utc).date()
    if dates and dates[0] <= now <= dates[1] and canonical in rows:
        row = rows[canonical]
        return {**result, "classification": row["classification"],
                "policy_reviewed": True, "policy_urls": list(row["policy_urls"]),
                "license": row["license"], "source_family_hint": row["family"],
                "reviewed_on": dates[0].isoformat(), "review_due": dates[1].isoformat(),
                "scope_note": row["notes"]}
    if canonical in rows:
        result["classification"] = "HOLD_POLICY_RECHECK"
    return result

def reviewed_reference_rows(domains=()):
    rows, _ = policy_snapshot()
    wanted = {str(d).upper() for d in domains}
    return [r["locator"] for r in rows.values()
            if not wanted or wanted.intersection(r["domains"])]
