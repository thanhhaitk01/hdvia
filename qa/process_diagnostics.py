"""Read-only diagnostics for detached HDVIA observations.

Accept externally collected counters and metadata only. A reported check is
never an execution receipt, independent attestation, or release decision.
No network, DB, environment, clocks, checkpoints, or filesystem writes.
"""
from collections import Counter
from graphlib import CycleError, TopologicalSorter
import re

from hdvia_process_registry import PROCESS_IDS, ROUTES, owner_for


_SHA = re.compile(r"[0-9a-f]{40}")
_EVIDENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")
_OUTCOMES = ("success", "failure", "skipped", "cancelled", "unknown")
_JOBS = ("campaign", "event-relay")
_BOUNDARY = {
    "mode": "DIAGNOSTIC_ONLY", "formal_acceptance": "LOCKED",
    "independent_monitor_verified": False, "accepted_process_count": 0,
    "release_authorized": False, "execution_authorized": False,
    "publication_authorized": False, "production_write": False,
}


def _timestamp(value):
    return type(value) is int and value >= 0


def _revision(value):
    return type(value) is str and _SHA.fullmatch(value) is not None


def _inputs(sha, now, max_age_seconds):
    if not _revision(sha):
        raise ValueError("exact commit required")
    if not _timestamp(now) or not _timestamp(max_age_seconds) or not max_age_seconds:
        raise ValueError("integer observation window required")


def _state(row, sha, now, max_age):
    if type(row) is not dict or set(row) != {"sha", "outcome", "evidence_id", "observed_at"}:
        return "INVALID"
    reference = row["evidence_id"]
    if (not _revision(row["sha"]) or row["outcome"] not in _OUTCOMES
            or type(reference) is not str or not _EVIDENCE.fullmatch(reference)
            or not _timestamp(row["observed_at"])):
        return "INVALID"
    age = now - row["observed_at"]
    if age < 0:
        return "FUTURE"
    if row["sha"] != sha:
        return "OTHER_REVISION"
    return "STALE" if age > max_age else "REPORTED_" + row["outcome"].upper()


def _dependencies(ids, requires):
    # Only explicit prerequisites. Owner affiliations and BRAIN_HANDOFFS are
    # not dependencies, and the latter deliberately include feedback cycles.
    if type(requires) is not dict or not requires.keys() <= set(ids):
        raise ValueError("unknown dependency scope")
    for parents in requires.values():
        if (type(parents) not in (tuple, list) or len(parents) > len(ids)
                or any(type(p) is not str or p not in ids for p in parents)
                or len(set(parents)) != len(parents)):
            raise ValueError("invalid dependency")
    try:
        order = tuple(TopologicalSorter(requires).static_order())
    except CycleError:
        raise ValueError("cyclic dependency") from None
    upstream = {pid: set() for pid in ids}
    for pid in order:
        for parent in requires.get(pid, ()):
            upstream[pid].add(parent)
            upstream[pid].update(upstream[parent])
    return upstream


def diagnose(sha, *, now, max_age_seconds, observations=None, requires=None):
    """Report per-process evidence, constraints and transitive gaps.

    observations maps process ID to the capability_review observation fields
    plus observed_at (UTC epoch seconds of the original observation).
    The time window is supplied by the observer, not a new release policy.
    requires maps each process to its direct prerequisites for this review.
    An explicit empty list means no prerequisites were declared for that ID.
    Omitted keys remain unspecified. No graph is inferred from the registry.
    """
    _inputs(sha, now, max_age_seconds)
    observations = {} if observations is None else observations
    requires = {} if requires is None else requires
    ids = PROCESS_IDS
    if (ids != tuple(f"{i:02d}" for i in range(1, 29)) or set(ids) != set(ROUTES)
            or {p for p in ids if ROUTES[p][0] == "PLAN_ONLY"} != {"27", "28"}):
        raise ValueError("registry mismatch")
    if type(observations) is not dict or not observations.keys() <= set(ids):
        raise ValueError("invalid observation scope")
    upstream = _dependencies(ids, requires)
    states = {p: _state(observations[p], sha, now, max_age_seconds)
              if p in observations else "MISSING" for p in ids}
    # A single shared CI or weather reference cannot stand for several
    # independent observations. Do not print raw evidence IDs or input fields.
    refs = Counter(observations[p]["evidence_id"] for p in ids
                   if states[p].startswith("REPORTED_"))
    for pid in ids:
        if (states[pid].startswith("REPORTED_")
                and refs[observations[pid]["evidence_id"]] > 1):
            states[pid] = "SHARED_REFERENCE"
    held = {p for p in ids if ROUTES[p][0] in ("HOLD_SHARED_LEDGER", "PLAN_ONLY")}
    failed = {p for p in ids if states[p] == "REPORTED_FAILURE"}
    unknown = {p for p in ids if states[p] not in ("REPORTED_SUCCESS", "REPORTED_FAILURE")}
    rows = []
    for pid in ids:
        ancestors = upstream[pid]
        route, trigger, _ = ROUTES[pid]
        rows.append({
            "id": pid, "responsibility": owner_for(pid)["responsibility"],
            "route": route, "trigger": trigger, "observation": states[pid],
            "acceptance": "NOT_VERIFIED",
            "upstream_policy_holds": sorted(ancestors & held),
            "upstream_reported_failures": sorted(ancestors & failed),
            "upstream_evidence_gaps": sorted(ancestors & unknown),
            "dependencies_unspecified": sorted((ancestors | {pid}) - requires.keys()),
        })
    return {**_BOUNDARY, "sha": sha, "as_of": now, "max_age_seconds": max_age_seconds,
            "processes": rows, "observation_counts": dict(Counter(states.values())),
            "route_counts": dict(Counter(r["route"] for r in rows)),
            "policy_constrained_ids": sorted(held),
            "runtime_verified": False, "dependency_graph_verified": False}


def campaign_diagnostics(sha, *, run_id, now, max_age_seconds, jobs):
    """Explain the actual GitHub dependency for a campaign-triggered run.

    A single snapshot, bound to run_id and revision. Do not call this for
    the daily self-update job. Other workflow conditions remain unobserved.
    Each job record has sha, run_id, observed_at, evidence_id and outcome.
    """
    _inputs(sha, now, max_age_seconds)
    if (type(run_id) is not int or run_id < 1 or type(jobs) is not dict
            or not jobs.keys() <= set(_JOBS)):
        raise ValueError("invalid campaign scope")
    states = {}
    for name in _JOBS:
        if name not in jobs:
            states[name] = "MISSING"
            continue
        row = jobs[name]
        if type(row) is not dict or type(row.get("run_id")) is not int:
            states[name] = "INVALID"
        elif row["run_id"] != run_id:
            states[name] = "OTHER_RUN"
        else:
            states[name] = _state({k:v for k,v in row.items() if k != "run_id"},
                                  sha, now, max_age_seconds)
    campaign, relay = (states[k] for k in _JOBS)
    if (all(x.startswith("REPORTED_") for x in states.values())
            and jobs["campaign"]["evidence_id"] == jobs["event-relay"]["evidence_id"]):
        dependency = "SHARED_REFERENCE"
    elif campaign == "REPORTED_SUCCESS":
        dependency = "PARENT_SUCCESS_REPORTED"
    elif campaign in ("REPORTED_FAILURE", "REPORTED_CANCELLED", "REPORTED_SKIPPED"):
        dependency = ("INCONSISTENT_PARENT_RESULT" if relay == "REPORTED_SUCCESS"
                      else "PARENT_CONDITION_UNMET")
    else:
        dependency = "PARENT_EVIDENCE_GAP"
    return {**_BOUNDARY, "sha": sha, "run_id": run_id, "jobs": states,
            "relay_dependency": dependency, "other_conditions_verified": False,
            "runtime_verified": False}


def run_diagnostics(stream, output):
    """python -m qa.process_diagnostics < snapshot.json

    Require sha, now, max_age_seconds. Optional observations and requires
    are as for diagnose(). Optional campaign contains only run_id and jobs.
    Never copy input evidence references into the output or errors.
    """
    import json

    def unique(items):
        if len(dict(items)) != len(items):
            raise ValueError("duplicate field")
        return dict(items)

    data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("observation limit exceeded")
    try:
        snapshot = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("invalid snapshot") from None
    required = {"sha", "now", "max_age_seconds"}
    if (type(snapshot) is not dict or not required <= snapshot.keys()
            or snapshot.keys() - required - {"observations", "requires", "campaign"}):
        raise ValueError("invalid observation fields")
    common = {k: snapshot[k] for k in required}
    report = diagnose(**common, observations=snapshot.get("observations"),
                      requires=snapshot.get("requires"))
    if "campaign" in snapshot:
        campaign = snapshot["campaign"]
        if type(campaign) is not dict or campaign.keys() != {"run_id", "jobs"}:
            raise ValueError("invalid campaign fields")
        report["campaign"] = campaign_diagnostics(**common, **campaign)
    json.dump(report, output, ensure_ascii=False, sort_keys=True)
    output.write("\n")


if __name__ == "__main__":
    import sys
    try:
        run_diagnostics(sys.stdin.buffer, sys.stdout)
    except ValueError:
        raise SystemExit("Invalid diagnostic snapshot.") from None
