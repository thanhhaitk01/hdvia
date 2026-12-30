"""Offline, review-only triage of development failures in the rollover checkpoint.

One example per family. Keep the smallest family hashes as a deterministic,
bounded sample, independent of page order. Never infer results from acceptance
totals or from cumulative progress masks. No work is dispatched by this module.
"""
from collections import Counter, defaultdict
from online_adaptive_review import HEX64, SHA
from online_training_campaign import PROVINCES

MAX_FAMILIES = 512
MAX_ITEMS = 64
ISSUES = ("UNMATCHED_VERIFIED", "GAP", "PARTIAL")
CODES = PROVINCES | {"UNMAPPED"}


def _example(row):
    """Highest-risk result first, then canonical or lowest numbered spelling."""
    for result in ISSUES:
        mask = row[result]
        if mask:
            return result, (mask & -mask).bit_length() - 1
    raise ValueError("empty development family")


def validate_review(s):
    if "development_review" not in s:  # Existing checkpoints remain usable.
        return
    q = s["development_review"]
    if (not isinstance(q, dict) or set(q) != {"sha", "snapshot", "families", "truncated"}
            or q["sha"] != s["scope_sha"] or q["snapshot"] != s["snapshot"]
            or not isinstance(q["sha"], str) or not SHA.fullmatch(q["sha"])
            or not isinstance(q["snapshot"], str) or not HEX64.fullmatch(q["snapshot"])
            or not isinstance(q["families"], dict) or len(q["families"]) > MAX_FAMILIES
            or type(q["truncated"]) is not bool
            or (q["truncated"] and len(q["families"]) != MAX_FAMILIES)):
        raise ValueError("invalid development review scope or bounds")
    examples = set()
    for family, row in q["families"].items():
        if (not isinstance(family, str) or not HEX64.fullmatch(family)
                or not isinstance(row, dict) or set(row) != {"province_code", "case_id", *ISSUES}
                or not isinstance(row["province_code"], str) or row["province_code"] not in CODES
                or not isinstance(row["case_id"], str) or not HEX64.fullmatch(row["case_id"])
                or row["case_id"] in examples):
            raise ValueError("invalid development example")
        examples.add(row["case_id"])
        seen = 0
        for result in ISSUES:
            mask = row[result]
            if type(mask) is not int or not 0 <= mask < (1 << 24) or mask & seen:
                raise ValueError("invalid development result masks")
            seen |= mask
        if not seen or seen & ~s["masks"].get(family, 0):
            raise ValueError("unrecorded development example")


def prepare_review(s, wanted, receipt):
    """Join a validated plan prefix and validated receipt before committing progress.

    Stage changes separately so a mismatch cannot partially update the queue.
    """
    sha, snapshot = s["scope_sha"], s["snapshot"]
    if (receipt["sha"] != sha or receipt["snapshot_sha256"] != snapshot
            or not 1 <= len(receipt["cases"]) <= len(wanted)):
        raise ValueError("development receipt outside plan")
    prior = s.get("development_review", {})
    families = dict(prior.get("families", {}))
    truncated = prior.get("truncated", False)
    for c, case in zip(wanted, receipt["cases"]):
        if (any(case[k] != c[k] for k in ("case_id", "split", "province_code"))
                or case["canonical"] is not (c["bit"] == 0)):
            raise ValueError("development receipt does not match plan")
        if not case["countable"]:
            break  # Same committed prefix as the worker.
        if c["split"] != "development":
            continue
        result = case["development_result"]
        if result == "PASS":
            continue
        if result not in ISSUES:
            raise ValueError("invalid countable development result")
        family, bit = c["family"], 1 << c["bit"]
        if family not in families and len(families) == MAX_FAMILIES:
            truncated = True
            largest = max(families)
            if family > largest:
                continue
            del families[largest]
        row = dict(families.get(family, dict.fromkeys(ISSUES, 0)))
        if (row.get("province_code", c["province_code"]) != c["province_code"]
                or any(row[k] & bit for k in ISSUES if k != result)):
            raise ValueError("conflicting development observations")
        row[result] |= bit
        row["province_code"] = c["province_code"]
        if _example(row) == (result, c["bit"]):
            row["case_id"] = c["case_id"]
        families[family] = row
    return {"sha": sha, "snapshot": snapshot, "families": families, "truncated": truncated}


def review_summary(s, limit=8):
    """Sort by risk, then alternate provinces within each risk tier."""
    if type(limit) is not int or not 0 <= limit <= MAX_ITEMS:
        raise ValueError("invalid review limit")
    validate_review(s)
    q = s.get("development_review", {})
    tiers = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    variants = 0
    for family, row in q.get("families", {}).items():
        result, bit = _example(row)
        n = sum(row[k].bit_count() for k in ISSUES)
        variants += n
        if result == "UNMATCHED_VERIFIED":
            route = "CHECK_EVIDENCE_MATCH"
        elif bit == 0:
            route = "CHECK_BASE_RETRIEVAL" if result == "GAP" else "CHECK_BASE_COMPLETENESS"
        else:
            route = "COMPARE_VARIANT_TO_BASE"
        counts[route] += 1
        tiers[ISSUES.index(result)][row["province_code"]].append(
            {"family": family, "case_id": row["case_id"], "province_code": row["province_code"],
             "result": result, "bit": bit, "variants": n, "route": route})
    items = []
    for risk in sorted(tiers):
        ranked = []
        for rows in tiers[risk].values():
            for index, row in enumerate(sorted(rows, key=lambda r: (r["bit"] != 0, -r["variants"], r["family"]))):
                ranked.append((index, row["bit"] != 0, -row["variants"], row["family"], row))
        items.extend(x[-1] for x in sorted(ranked))
    return {"available": bool(q), "families_retained": len(items), "variants_retained": variants,
            "truncated": q.get("truncated", False), "by_route": dict(sorted(counts.items())),
            "priorities": items[:limit]}


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path
    from event_relay import load_checkpoint
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args()
    state = load_checkpoint(args.checkpoint)
    print(json.dumps({"sha": state["scope_sha"], "snapshot": state["snapshot"],
                      **review_summary(state, args.limit)}, sort_keys=True))
