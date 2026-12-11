"""Packaged, scoped CC0 identity/media reference extract, not verified facts.

A local data read does not authorize a request to any provider. No raw image,
HTML, descriptions, private data, coordinates, or factual publication.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

EXTRACT = Path(__file__).resolve().parent / "data/acquisition/wikidata_reference_extract_v1.json"
DOMAINS = {"GEOGRAPHY", "HISTORY", "CULTURE", "TOURISM", "GUIDE", "MEDIA", "ENTITY_DISCOVERY"}

@lru_cache(maxsize=1)
def _read():
    try:
        if EXTRACT.stat().st_size > 256000:
            return ()
        doc = json.loads(EXTRACT.read_text(encoding="utf-8"))
        if (doc.get("source") != "wikidata" or doc.get("version") != 1
                or doc.get("publication_authorized") is not False):
            return ()
        rows = []
        qids, local_ids = set(), set()
        for row in doc["records"]:
            qid, rev = row["qid"], row["revision"]
            ids = row["local_entity_ids"]
            if (not isinstance(qid, str) or not re.fullmatch(r"Q[1-9][0-9]{0,15}", qid)
                    or qid in qids or type(rev) is not int or rev < 1
                    or not isinstance(ids, list) or qid not in ids
                    or any(not isinstance(e, str) or not re.fullmatch(r"(?:Q[1-9][0-9]{0,15}|dst:[a-z0-9-]{1,80})", e) for e in ids)
                    or set(ids) & local_ids
                    or row.get("source_url") != f"https://www.wikidata.org/w/index.php?title={qid}&oldid={rev}"
                    or row.get("license") != "CC0"
                    or row.get("status") != "REFERENCE_ONLY_REVIEW_REQUIRED"
                    or row.get("publication_authorized") is not False):
                return ()
            for key in ("name", "english_name"):
                if not isinstance(row[key], str) or not 0 < len(row[key]) <= 180:
                    return ()
            for key in ("aliases", "media_filenames"):
                if (not isinstance(row[key], list) or len(row[key]) > 10
                        or any(not isinstance(v, str) or not 0 < len(v) <= 300
                               or any(ord(c) < 32 for c in v)
                               or "://" in v for v in row[key])):
                    return ()
            qids.add(qid)
            local_ids.update(ids)
            rows.append({"qid": qid, "revision": rev, "local_entity_ids": tuple(ids),
                         "name": row["name"], "english_name": row["english_name"],
                         "aliases": tuple(row["aliases"]), "media_filenames": tuple(row["media_filenames"]),
                         "source_url": row["source_url"], "license": "CC0"})
        return tuple(rows)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ()

def reference_extract_for_task(task):
    """Only exact scoped entity IDs; no name fuzzy match or network access."""
    if (not isinstance(task, dict) or str(task.get("domain") or "").upper() not in DOMAINS
            or str(task.get("identity_resolution_status") or "").startswith("HOLD_")
            or str(task.get("candidate_status") or "").startswith("HOLD_")):
        return []
    eid = task.get("entity_id")
    if not isinstance(eid, str):
        return []
    return [{"qid": row["qid"], "revision": row["revision"], "name": row["name"],
             "english_name": row["english_name"], "aliases": list(row["aliases"]),
             "media_filenames": list(row["media_filenames"]),
             "source_url": row["source_url"], "license": row["license"],
             "status": "REFERENCE_ONLY_REVIEW_REQUIRED",
             "identity_verified": False, "pixel_verified": False,
             "latest_verified": False, "claim_verified": False,
             "publication_authorized": False, "additional_external_calls": 0}
            for row in _read() if eid in row["local_entity_ids"]]

def reference_extract_status():
    rows = _read()
    return {"records": len(rows), "media_leads": sum(len(r["media_filenames"]) for r in rows),
            "additional_external_calls": 0, "verified_claims": 0, "published": 0}
