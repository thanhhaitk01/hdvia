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

# Each reviewed shard is small; the number of shards is not a source limit.
# Do not read arbitrary directories, remote URLs or user-provided paths at runtime.
SHARDS = EXTRACT.parent / "wikidata_reference_batches"
MAX_BATCH_BYTES = 256000

def parse_reference_batch(path):
    """Validate one packaged, candidate-only batch. No network or publication."""
    path = Path(path)
    if path.stat().st_size > MAX_BATCH_BYTES:
        raise ValueError("Reference batch exceeds per-file limit")
    raw = path.read_bytes()
    if len(raw) > MAX_BATCH_BYTES:
        raise ValueError("Reference batch exceeds per-file limit")
    doc = json.loads(raw)
    if (not isinstance(doc, dict) or doc.get("source") != "wikidata"
            or type(doc.get("version")) is not int or doc["version"] != 1
            or doc.get("publication_authorized") is not False
            or not isinstance(doc.get("records"), list)):
        raise ValueError("Invalid reference batch envelope")
    rows = []
    for row in doc["records"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid reference record")
        qid, rev = row["qid"], row["revision"]
        ids = row["local_entity_ids"]
        if (not isinstance(qid, str) or not re.fullmatch(r"Q[1-9][0-9]{0,15}", qid)
                or type(rev) is not int or rev < 1
                or not isinstance(ids, list) or qid not in ids
                or any(not isinstance(e, str) or not re.fullmatch(r"(?:Q[1-9][0-9]{0,15}|dst:[a-z0-9-]{1,80})", e) for e in ids)
                or len(set(ids)) != len(ids)
                or any(e.startswith("Q") and e != qid for e in ids)
                or row.get("source_url") != f"https://www.wikidata.org/w/index.php?title={qid}&oldid={rev}"
                or row.get("license") != "CC0"
                or row.get("status") != "REFERENCE_ONLY_REVIEW_REQUIRED"
                or row.get("publication_authorized") is not False):
            raise ValueError("Invalid held identity or revision")
        for key in ("name", "english_name"):
            v = row[key]
            if (not isinstance(v, str) or not 0 < len(v) <= 180
                    or any(ord(c) < 32 for c in v) or "://" in v):
                raise ValueError("Invalid label")
        for key in ("aliases", "media_filenames"):
            if (not isinstance(row[key], list) or len(row[key]) > 10
                    or any(not isinstance(v, str) or not 0 < len(v) <= 300
                           or any(ord(c) < 32 for c in v) or "://" in v for v in row[key])):
                raise ValueError("Invalid candidate metadata")
        rows.append({"qid": qid, "revision": rev, "local_entity_ids": tuple(sorted(ids)),
                     "name": row["name"], "english_name": row["english_name"],
                     "aliases": tuple(sorted(set(row["aliases"]))),
                     "media_filenames": tuple(sorted(set(row["media_filenames"]))),
                     "source_url": row["source_url"], "license": "CC0"})
    return rows

def merge_reference_batches(paths):
    """Deduplicate exact records; conflicting revisions/mappings remain held.

    No automatic newest-revision selection. Malformed batches are excluded;
    conflicting identities are quarantined across ALL valid shards.
    """
    from collections import defaultdict
    versions = defaultdict(list)
    invalid_batches = duplicates = valid_batches = 0
    for path in paths:
        try:
            batch = parse_reference_batch(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            invalid_batches += 1
            continue
        valid_batches += 1
        for row in batch:
            group = versions[row["qid"]]
            if row in group:
                duplicates += 1
            else:
                group.append(row)
    # Include all revisions, even conflicting ones, in the alias-owner index.
    # Otherwise an unresolved mapping could incorrectly clear another QID.
    owners = defaultdict(set)
    for qid, group in versions.items():
        for row in group:
            for eid in row["local_entity_ids"]:
                owners[eid].add(qid)
    held = {qid for qid, group in versions.items() if len(group) != 1}
    for qids in owners.values():
        if len(qids) > 1:
            held.update(qids)
    rows = tuple(versions[qid][0] for qid in sorted(versions) if qid not in held)
    return {"rows": rows, "valid_batches": valid_batches, "invalid_batches": invalid_batches,
            "duplicates": duplicates, "conflicting_qids": sorted(held),
            "publication_authorized": False, "additional_external_calls": 0}

@lru_cache(maxsize=1)
def _inventory():
    paths = [EXTRACT]
    if SHARDS.is_dir() and not SHARDS.is_symlink():
        paths.extend(sorted(p for p in SHARDS.glob("batch-*.json")
                            if p.is_file() and not p.is_symlink()))
    return merge_reference_batches(paths)

def _read():
    return _inventory()["rows"]

@lru_cache(maxsize=1)
def _entity_index():
    return {eid: row for row in _read() for eid in row["local_entity_ids"]}

def reference_batch_status():
    """Diagnostics only, not an acceptance result."""
    return {k: v for k, v in _inventory().items() if k != "rows"}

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
            for row in ([_entity_index()[eid]] if eid in _entity_index() else [])]

def reference_extract_status():
    rows = _read()
    return {"records": len(rows), "media_leads": sum(len(r["media_filenames"]) for r in rows),
            "additional_external_calls": 0, "verified_claims": 0, "published": 0}
