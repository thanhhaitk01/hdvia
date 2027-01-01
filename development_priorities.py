"""Resolve development diagnostics against the current production reader.

No user text, new evidence, publication, model updates, or credit. A campaign
checkpoint can only affect the order of checks on already eligible revisions.
"""
from campaign_rollover import CONTRACT, descriptor
from development_review_queue import ISSUES
from online_adaptive_review import HEX64, SHA, eligible_rows
from qa.adaptive_training import Manifest, digest, grade
from provider_budget import provider_budget
from time import monotonic


def valid_targets(targets, sha):
    if (not isinstance(sha, str) or not SHA.fullmatch(sha)
            or not isinstance(targets, dict) or set(targets) != {"sha", "snapshot", "items"}
            or targets["sha"] != sha or not isinstance(targets["snapshot"], str)
            or not HEX64.fullmatch(targets["snapshot"]) or not isinstance(targets["items"], list)
            or not 1 <= len(targets["items"]) <= 3):
        return False
    items = targets["items"]
    for item in items:
        if (not isinstance(item, dict) or set(item) != {"family", "case_id", "bit", "result"}
                or any(not isinstance(item[k], str) or not HEX64.fullmatch(item[k])
                       for k in ("family", "case_id"))
                or type(item["bit"]) is not int or not 0 <= item["bit"] < 24
                or not isinstance(item["result"], str) or item["result"] not in ISSUES):
            return False
    return all(len({item[k] for item in items}) == len(items) for k in ("family", "case_id"))


def _resolve(approved, targets, sha):
    # Use the same campaign eligibility, question uniqueness, split and snapshot
    # as the evaluator. Materialize variants only for the requested families.
    eligible = eligible_rows(approved)
    if digest(eligible) != targets["snapshot"]:
        return None
    wanted = {item["family"]: item for item in targets["items"]}
    claims = {}
    for row in eligible:
        family = digest([CONTRACT, row["knowledge_id"], row["revision"], row["question"]])
        if family not in wanted:
            continue
        if Manifest.split(row["entity_id"]) != "development":
            raise ValueError("not a development family")
        m = Manifest([row], sha)
        item = wanted[family]
        case = next((c for c in m.cases() if c.spelling != "punctuation"
                     and c.case_id == item["case_id"]), None)
        if (case is None or descriptor(case, m, {case.claim_id: "UNMAPPED"})["bit"] != item["bit"]):
            raise ValueError("wrong development example")
        claims[family] = (row, case)
    if claims.keys() != wanted.keys():
        raise ValueError("unresolved development family")
    return claims


def _replay(answer, case, row):
    # Identical budget to the live campaign step. 50 ms is the minimum
    # reserved by bounded_timeout: no provider may start an external call.
    try:
        with provider_budget(0.05):
            return grade(answer(case.prompt), row)
    except Exception:
        return "ERROR"


def prioritize_claims(approved, window, targets, sha, *, answer=None, enabled=None):
    """Spend existing slots only. The normal scan always advances by at least one."""
    if not valid_targets(targets, sha):
        raise ValueError("invalid development priorities")
    selected = list(window)
    report = {"status": "REVIEW_ONLY", "inserted": 0, "checked": 0, "tasks": [],
              "replayed": 0, "recovered": 0, "training_credit": False}
    claims = _resolve(approved, targets, sha)
    if claims is None:
        return selected, {**report, "status": "STALE_SNAPSHOT"}
    # Keep every targeted row already in the window. Trim the suffix only
    # when it is not itself targeted. The scan resumes at the first omission.
    in_window = {r["knowledge_id"] for r in window}
    protected = {r["knowledge_id"] for r, _ in claims.values()}
    end = len(window)
    deadline = monotonic() + 1.5
    for item in targets["items"]:
        row, case = claims[item["family"]]
        if row["knowledge_id"] not in in_window:
            if end <= 1 or window[end - 1]["knowledge_id"] in protected:
                continue
            end -= 1
            selected[end] = row
            report["inserted"] += 1
        if item["result"] == "UNMATCHED_VERIFIED":
            route = "CHECK_EVIDENCE_MATCH"
        elif item["bit"]:
            route = "COMPARE_VARIANT_TO_BASE"
        elif item["result"] == "PARTIAL":
            route = "CHECK_BASE_COMPLETENESS"
        else:
            route = "CHECK_BASE_RETRIEVAL"
        outcome = "NOT_RUN"
        if answer is not None and enabled is not None and monotonic() < deadline:
            if not enabled():
                raise ValueError("review stopped")
            outcome = _replay(answer, case, row)
            report["replayed"] += 1
            if outcome == "PASS":
                report["recovered"] += 1
                route = "RESOLVED_ON_RECHECK"
            elif outcome == "ERROR":
                route = "HOLD_RECHECK_ERROR"
            elif outcome == "UNMATCHED_VERIFIED":
                route = "CHECK_EVIDENCE_MATCH"
        report["tasks"].append({"case_id": item["case_id"], "route": route,
                                "observed": item["result"], "recheck": outcome,
                                "revision_hash": digest([row["knowledge_id"], row["revision"]])})
        report["checked"] += 1
    return selected, report
