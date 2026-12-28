"""Read-only, detached inputs for a stopped QA rehearsal.

A pin must come from a separate review. A digest is never permission to
publish, to modify the base ledger, or to run the worker.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import stat

from knowledge_claims import has_public_evidence, validate_ledger_record
from qa.operational_evidence import _isolated_serving_allowed
from qa.reviewed_inputs import MAX_BYTES, _unique
from qa.selfqa_technical import observation_digest

INPUTS = {"supplement": "HDVIA_QA_SUPPLEMENT", "receipts": "HDVIA_QA_RECEIPTS"}
ENV_KEYS = tuple(prefix + suffix for prefix in INPUTS.values() for suffix in ("_PATH", "_SHA256"))


def _check(ok):
    if not ok:
        raise ValueError("Invalid frozen QA evidence")


def read_inputs(env):
    """Load only paired, bounded regular files outside the repository."""
    result = {}
    for name, prefix in INPUTS.items():
        path, digest = (env.get(prefix + suffix) for suffix in ("_PATH", "_SHA256"))
        if path is None and digest is None:
            continue
        _check(path and digest and re.fullmatch("[0-9a-f]{64}", digest))
        source = Path(path)
        _check(source.is_absolute() and stat.S_ISREG(source.lstat().st_mode)
               and not source.resolve().is_relative_to(Path(__file__).resolve().parents[1]))
        with source.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        _check(0 < len(raw) <= MAX_BYTES and sha256(raw).hexdigest() == digest)
        result[name] = raw, digest
    return result


def baseline_digest(rows):
    return observation_digest(sorted(rows, key=validate_ledger_record))


def _scope(row):
    return row.get("entity_id"), row.get("topic_id")


def partition_candidates(base, candidates):
    """Partition *before* review by subject/topic, without questions or scores.

    Keep overlapping material out of the supplemental manifest. Preserve
    every member of an ambiguous group for a separate reconciliation.
    """
    occupied = {_scope(row) for row in base}
    counts = Counter(map(_scope, candidates))
    groups = {"separate": [], "existing": [], "ambiguous": []}
    for row in candidates:
        scope = _scope(row)
        key = "existing" if scope in occupied else "ambiguous" if counts[scope] > 1 else "separate"
        groups[key].append(row)
    return groups


def check_clock(rows, instant):
    # Do not mix current static claims with an earlier validity window.
    if instant is not None:
        for row in rows:
            _check(has_public_evidence(row) == has_public_evidence(row, now=instant))


def extend_snapshot(snapshot, supplement, *, target_sha, target_tree, instant=None):
    """Validate all new records before exposing a single extra claim."""
    raw, digest = supplement
    _check(_isolated_serving_allowed() and isinstance(snapshot, tuple)
           and type(raw) is bytes and 0 < len(raw) <= MAX_BYTES and sha256(raw).hexdigest() == digest
           and all(re.fullmatch("[0-9a-f]{40}", value) for value in (target_sha, target_tree)))
    base = [json.loads(value, object_pairs_hook=_unique) for value in snapshot]
    fixed = dict(schema="hdvia-approved-snapshot-v1", target_sha=target_sha, target_tree=target_tree,
                 baseline_sha256=baseline_digest(base), purpose="INTERNAL_QA_ONLY")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _check(isinstance(data, dict) and data.keys() == fixed.keys() | {
        "claims", "publication_authorized", "execution_authorized"}
        and all(data[k] == v for k, v in fixed.items())
        and data["publication_authorized"] is False and data["execution_authorized"] is False)
    extra = data["claims"]
    _check(isinstance(extra, list) and 0 < len(extra) <= 10000 - len(base))
    keys = {validate_ledger_record(row) for row in base}
    keys.update(row["record_id"] for row in base if row.get("record_id"))
    groups = partition_candidates(base, extra)
    _check(not groups["existing"] and not groups["ambiguous"])
    check_clock(base + extra, instant)
    additions = []
    for row in extra:
        key = validate_ledger_record(row)
        _check(key not in keys and "record_id" not in row and "revision" in row
               and all(isinstance(row.get(k), str) and row[k].strip()
                       for k in ("question", "entity", "entity_id", "topic_id", "value"))
               and row.get("publication_authorized") is True
               and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
               and row.get("sources") and row.get("provenance") and has_public_evidence(row))
        keys.add(key)
        encoded = json.dumps(row, sort_keys=True, allow_nan=False, ensure_ascii=False)
        encoded.encode("utf-8")
        additions.append(encoded)
    return snapshot + tuple(additions), dict(sha256=digest, baseline_sha256=fixed["baseline_sha256"],
                                            base_count=len(base), additional_count=len(extra),
                                            publication_authorized=False, execution_authorized=False)
