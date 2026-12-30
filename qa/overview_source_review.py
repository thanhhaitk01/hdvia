"""Offline index of held Library pointers for the existing overview review lane.

Run python -m qa.overview_source_review SNAPSHOT SHA PACK... --output PRIVATE_FILE
from a clean checkout. Supply the actual private files, never paths from a pack.
Positions in each JSON array are zero based. Check the file digest before opening
a pointer. A document count is not an independence or approval decision.
"""
import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

from on_demand_guide_research import _canonical
from qa.overview_gap_inventory import inventory, save_private
from source_independence_engine import _document_key

_HOLD = dict(review_only=True, publication_policy="REVIEW_REQUIRED", status="HOLD_REVIEW",
             publication_authorized=False, source_read_authorized=False,
             curator_approved_for_publication=False, execution_authorized=False,
             release_authorized=False)
_PACK = "HDVIA-95-research-handoff-v1"
_EXTRA = "HDVIA-95-supplement-handoff-v1"


def _require(condition):
    if not condition:
        raise ValueError("Expected held source pointers for the current development scope")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _held(row, *, optional=False):
    _require(isinstance(row, dict))
    for field, expected in _HOLD.items():
        if optional and field not in row:
            continue
        actual = row.get(field)
        _require(type(actual) is type(expected) and actual == expected)
    for field in ("import_authorized", "claim_verified", "approved", "verified",
                  "published", "publication_approved", "automatic_collection"):
        _require(row.get(field, False) is False)


def _key(row):
    key = row.get("entity_id"), row.get("topic_id")
    _require(all(isinstance(part, str) and part for part in key))
    return key


def _hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def draft_key(row):
    """Match the existing handoff key. It is not a signature or a scope check."""
    def fold(text):
        _require(isinstance(text, str) and text.strip())
        text = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
        return " ".join(re.findall("[a-z0-9]+", text.encode("ascii", "ignore").decode()))
    return _hash("|".join((*_key(row), fold(row.get("question")), fold(row.get("value")))))


def _same_scope(subject, draft, *, recheck=False):
    _require(isinstance(subject, dict))
    fields = ("entity_id", "entity", "domain", "topic_id", "draft_sha256", "required_claim_scopes")
    if not recheck:
        fields += ("scope",)
    for key in fields:
        _require(key not in subject or subject[key] == draft[key])
    _require(not any(subject.get(k) for k in ("related_entity_id", "national_scope_id", "claim_slot")))


def _pointer(pack, section, index, position, ref, draft):
    _same_scope(ref, draft)
    _held(ref, optional=True)
    _require(all(isinstance(ref.get(k), str) and ref[k].strip()
                 for k in ("source", "locator", "summary", "accessed_at")))
    day = date.fromisoformat(ref["accessed_at"])
    _require(day.isoformat() == ref["accessed_at"] and day <= date.today())
    # Registry locators intentionally strip query strings. Use the document
    # identity instead, retaining item selectors but never returning raw URLs.
    identity = _document_key(ref.get("url"))
    _require(identity is not None)
    return dict(pack_sha256=pack, section=section, index=index, source_index=position,
                document_sha256=_hash(json.dumps(identity, separators=(",", ":"))),
                excerpt_only=ref.get("read_scope") == "INDEXED_EXCERPT_ONLY")


def _sources(pack, section, index, row, draft):
    refs = row.get("provenance")
    _require(isinstance(refs, list) and refs)
    return [_pointer(pack, section, index, i, ref, draft) for i, ref in enumerate(refs)]


def _draft(row, key, slot, name):
    _held(row)
    _require(row.get("draft_sha256") == draft_key(row)
             and row.get("entity") == name and not row.get("related_entity_id")
             and not row.get("national_scope_id") and not row.get("claim_slot")
             and isinstance(row.get("scope"), str) and row["scope"].strip()
             and row.get("required_claim_scopes") == slot["required_claim_scopes"])
    expected_domain = "DESTINATION" if key[1] == "overview" else slot.get("domain")
    _require(row.get("domain") and row["domain"] == expected_domain)
    _require(slot["action"] in ("RESEARCH_MISSING", "REVIEW_SCOPE"))
    # Recreate the public job identity from the native gap, never the draft.
    # Existing records (including domain mismatches) must go back to review.
    if slot["action"] == "RESEARCH_MISSING":
        canonical = _canonical([slot])
        _require(len(canonical) == 1 and canonical[0]["entity"] == name)
        return _hash(canonical[0]["job_question"])
    return None


def _load(packs, snapshot):
    result = {}
    for raw in packs:
        _require(isinstance(raw, bytes))
        key = sha256(raw).hexdigest()
        if key in result:
            continue
        pack = json.loads(raw, object_pairs_hook=_unique)
        _held(pack)
        _require(pack.get("private") is True)
        if pack.get("schema") == _PACK:
            _require(pack.get("development_snapshot") == snapshot and not pack.get("source_supplement"))
        else:
            _require(pack.get("schema") == _EXTRA and not pack.get("proposals")
                     and not pack.get("existing_source_recheck"))
        for field in ("proposals", "source_supplement", "existing_source_recheck"):
            _require(isinstance(pack.get(field, []), list))
        result[key] = pack
    return result


def review_index(rows, sha, packs):
    gaps = inventory(rows, sha)
    slots = {_key(s): (group["name"], s)
             for group in gaps["entities"] for s in group["requests"]}
    inputs = _load(packs, gaps["development_snapshot"])
    entries = {}
    for file_id, pack in sorted(inputs.items()):
        for i, row in enumerate(pack.get("proposals", [])):
            _require(isinstance(row, dict))
            key = _key(row)
            _require(key in slots and key not in entries)
            name, slot = slots[key]
            job = _draft(row, key, slot, name)
            entries[key] = dict(**_HOLD, entity_id=key[0], topic_id=key[1],
                                scope_action=slot["action"], draft_sha256=row["draft_sha256"],
                                job_sha256=job, pointers=_sources(file_id, "proposals", i, row, row))

    separate = 0
    for file_id, pack in sorted(inputs.items()):
        for section in ("source_supplement", "existing_source_recheck"):
            for i, row in enumerate(pack.get(section, [])):
                _held(row)
                if section == "existing_source_recheck" and "draft_sha256" not in row:
                    # Existing claims and conflicts have separate revision reviews.
                    separate += 1
                    continue
                key = _key(row)
                entry = entries.get(key)
                _require(entry and entry["draft_sha256"] == row.get("draft_sha256"))
                original = entry["pointers"][0]
                file_hash = original["pack_sha256"]
                draft = inputs[file_hash]["proposals"][original["index"]]
                _same_scope(row, draft, recheck=section == "existing_source_recheck")
                if section == "source_supplement":
                    base = pack.get("base_pack")
                    _require(isinstance(base, dict) and base.get("sha256") == file_hash)
                    entry["pointers"].append(_pointer(file_id, section, i, None, row, draft))
                else:
                    # A folded content key alone conflates names with different accents.
                    # Pin the original bytes. Never read a filename supplied in a pack.
                    ancestry = pack.get("prior_packs")
                    _require(isinstance(ancestry, list) and isinstance(row.get("original_pack"), str)
                             and row["original_pack"] and all(isinstance(p, dict) for p in ancestry))
                    _require([p.get("sha256") for p in ancestry if p.get("filename") == row["original_pack"]]
                             == [file_hash])
                    entry["pointers"].extend(_sources(file_id, section, i, row, draft))

    items = [entries[key] for key in sorted(entries)]
    for item in items:
        item["distinct_documents"] = len({p["document_sha256"] for p in item["pointers"]})
    pointers = [p for item in items for p in item["pointers"]]
    return dict(**_HOLD, private=True, split="development", target_sha=sha,
                schema="hdvia-overview-review-index-v1", development_snapshot=gaps["development_snapshot"],
                summary=dict(open_scopes=len(slots), drafts_linked=len(items),
                             scopes_without_draft=len(slots) - len(items),
                             by_action=dict(Counter(r["scope_action"] for r in items)),
                             separate_claim_reviews=separate, pointers=len(pointers),
                             distinct_documents=len({p["document_sha256"] for p in pointers}),
                             job_keys=sum(bool(r["job_sha256"]) for r in items)),
                items=items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("sha")
    parser.add_argument("packs", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = review_index(json.loads(args.snapshot.read_bytes(), object_pairs_hook=_unique),
                          args.sha, (path.read_bytes() for path in args.packs))
    save_private(report, args.output)
    print(json.dumps(report["summary"], sort_keys=True))
