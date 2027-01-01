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


def _ranked(s):
    """Sort by risk, then alternate provinces within each risk tier."""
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
    return q, items, variants, counts


def review_summary(s, limit=8):
    if type(limit) is not int or not 0 <= limit <= MAX_ITEMS:
        raise ValueError("invalid review limit")
    q, items, variants, counts = _ranked(s)
    return {"available": bool(q), "families_retained": len(items), "variants_retained": variants,
            "truncated": q.get("truncated", False), "by_route": dict(sorted(counts.items())),
            "priorities": items[:limit], "paired_recheck": recheck_summary(s)}


def development_targets(s, sha, run_id, slot):
    """Resolve at most three review priorities from this run, never from acceptance.

    Use one hourly slot for regressions or evidence mismatches when present.
    The rest walk the whole ranked queue, so later provinces are not starved.
    No text, revision, entity or content is exported from a checkpoint.
    """
    if s["last_run"] != run_id or type(slot) is not int or slot < 0:
        raise ValueError("stale campaign checkpoint")
    if (s["scope_sha"] != sha or s["status"] not in {
            "RESUME_NEXT_WATCHDOG", "HOLD_QUALITY_GATE_OR_NEW_EVIDENCE",
            "HOLD_WAITING_FOR_NEW_APPROVED_CASES"}):
        return None
    validate_recheck(s)
    q, rows, _, _ = _ranked(s)
    if not rows:
        return None
    prev = s.get("development_recheck", {})
    regressed = {prev["targets"][cid][0] for cid, result in prev.get("observed", {}).items()
                 if result != "PASS" and prev["targets"][cid][3] == "PASS"}
    hot = [r for r in rows if r["family"] in regressed or r["result"] == "UNMATCHED_VERIFIED"]
    chosen = [hot[slot % len(hot)]] if hot else []
    stride = 3 - len(chosen)
    for i in range(min(3, len(rows))):
        row = rows[(stride * slot + i) % len(rows)]
        if row not in chosen:
            chosen.append(row)
        if len(chosen) == 3:
            break
    return {"sha": sha, "snapshot": q["snapshot"],
            "items": [{key: r[key] for key in ("family", "case_id", "bit", "result")}
                      for r in chosen]}


def start_recheck(s):
    """Pin one failed example per family and separate canonical PASS controls.

    Run only at a sweep boundary, before discarding the previous review queue.
    Legacy checkpoints have no explicit PASS controls. Never infer them from a
    missing issue, the distinct masks, or aggregate acceptance totals.
    """
    validate_review(s)
    targets = {}
    for family, row in s.get("development_review", {}).get("families", {}).items():
        result, bit = _example(row)
        targets[row["case_id"]] = [family, bit, row["province_code"], result]
    for cid, control in s.get("development_controls", {}).items():
        if cid in targets:
            raise ValueError("conflicting recheck baseline")
        targets[cid] = [*control, "PASS"]
    s.pop("development_controls", None)
    s.pop("development_recheck", None)
    if targets:
        s["development_recheck"] = {
            "from_sha": s["scope_sha"], "from_snapshot": s["snapshot"],
            "from_round": s.get("calibration_round", 1),
            "targets": targets, "observed": {},
        }


def validate_recheck(s):
    """Fail closed on unbounded or mismatched historical references."""
    def valid_member(cid, meta):
        return (isinstance(cid, str) and HEX64.fullmatch(cid)
                and isinstance(meta, list) and len(meta) in (3, 4)
                and isinstance(meta[0], str) and HEX64.fullmatch(meta[0])
                and type(meta[1]) is int and 0 <= meta[1] < 24
                and s["masks"].get(meta[0], 0) & (1 << meta[1])
                and isinstance(meta[2], str) and meta[2] in CODES)

    controls = s.get("development_controls", {})
    if (not isinstance(controls, dict) or len(controls) > MAX_FAMILIES
            or any(not valid_member(cid, meta) or len(meta) != 3 or meta[1] != 0
                   for cid, meta in controls.items())
            or len({meta[0] for meta in controls.values()}) != len(controls)):
        raise ValueError("invalid development controls")
    if "development_recheck" not in s:
        return
    q = s["development_recheck"]
    if (not isinstance(q, dict)
            or set(q) != {"from_sha", "from_snapshot", "from_round", "targets", "observed"}
            or not isinstance(q["from_sha"], str) or not SHA.fullmatch(q["from_sha"])
            or not isinstance(q["from_snapshot"], str) or not HEX64.fullmatch(q["from_snapshot"])
            or type(q["from_round"]) is not int or q["from_round"] < 1
            or s["scope_sha"] is None
            or ((q["from_sha"], q["from_snapshot"]) == (s["scope_sha"], s["snapshot"])
                and q["from_round"] + 1 != s.get("calibration_round", 1))
            or not isinstance(q["targets"], dict) or not 0 < len(q["targets"]) <= 2 * MAX_FAMILIES
            or any(not valid_member(cid, meta) or len(meta) != 4
                   or meta[3] not in ("PASS", *ISSUES) or (meta[3] == "PASS" and meta[1] != 0)
                   for cid, meta in q["targets"].items())
            or not isinstance(q["observed"], dict)
            or not q["observed"].keys() <= q["targets"].keys()
            or any(result not in ("PASS", *ISSUES) for result in q["observed"].values())):
        raise ValueError("invalid development recheck")


def prepare_recheck(s, wanted, receipt):
    """Join the same validated development prefix, without scheduling extra calls.

    A revised or removed claim, changed split, or different variant cannot earn
    a recovery. The first paired observation is final for this sweep.
    """
    controls = dict(s.get("development_controls", {}))
    pending = s.get("development_recheck", {})
    observed = dict(pending.get("observed", {}))
    for c, case in zip(wanted, receipt["cases"]):
        if not case["countable"]:
            break
        if c["split"] != "development" or case["split"] != "development":
            continue
        cid, result = c["case_id"], case["development_result"]
        meta = [c["family"], c["bit"], c["province_code"]]
        if result == "PASS" and c["bit"] == 0:
            controls[cid] = meta
            if len(controls) > MAX_FAMILIES:
                del controls[max(controls)]
        before = pending.get("targets", {}).get(cid)
        if before and before[:3] == meta:
            if cid in observed and observed[cid] != result:
                raise ValueError("conflicting development recheck")
            observed[cid] = result
    changes = {"development_controls": controls}
    if pending:
        changes["development_recheck"] = {**pending, "observed": observed}
    return changes


def recheck_summary(s):
    """Only paired, development-only transitions. Never grant release or stage credit."""
    validate_recheck(s)
    q = s.get("development_recheck")
    if not q:
        return {"available": False}
    transitions = Counter()
    for cid, result in q["observed"].items():
        transitions[(q["targets"][cid][3], result)] += 1
    return {"available": True, "from_sha": q["from_sha"], "from_snapshot": q["from_snapshot"],
            "from_round": q["from_round"], "to_sha": s["scope_sha"], "to_snapshot": s["snapshot"],
            "to_round": s["calibration_round"], "targets": len(q["targets"]),
            "controls": sum(meta[3] == "PASS" for meta in q["targets"].values()),
            "paired": len(q["observed"]), "unpaired": len(q["targets"]) - len(q["observed"]),
            "recovered": sum(n for (a, b), n in transitions.items() if a != "PASS" and b == "PASS"),
            "regressed": sum(n for (a, b), n in transitions.items() if a == "PASS" and b != "PASS"),
            "transitions": {f"{a}->{b}": n for (a, b), n in sorted(transitions.items())}}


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
