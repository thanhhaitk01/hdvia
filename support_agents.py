"""Bounded on-demand advisory support for HDVIA IAI; no model, network, jobs or writes.

This is a public, deterministic first-pass adapter, not the private V3
simulation engines. The trusted HDVIA caller owns the exact-release, STOP
and evidence checks. No user-facing endpoint or automatic publication.
"""
from hashlib import sha256
import json
import re
from agent import ToolRegistry, AgentPermissionError

ROLES = {
    1: ("technology", "BENCHMARK_REGRESSION", "regressed_benchmarks", "Compare exact-release paired measurements; retain the existing engine until independent improvement is demonstrated."),
    2: ("developer", "RETRIEVAL_DEFECT", "retrieval_gaps", "Reproduce the verified retrieval defect on development cases; prepare a minimal reviewed fix, never edit or deploy."),
    3: ("monitor", "OPERATIONAL_ERRORS", "confirmed_errors", "Review verified error signals against baseline and isolate the affected lane; do not restart or change capacity."),
    4: ("quality", "DEVELOPMENT_REGRESSION", "regressed_cases", "Recheck paired development families; keep acceptance separate and require independent quality review."),
    5: ("catalog", "MISSING_SOURCE", "missing_sources", "Find independent official source candidates through the existing acquisition lane; hold until evidence and rights are checked."),
    6: ("knowledge", "INCOMPLETE_CLAIM", "incomplete_claims", "Check claim completeness with existing approved evidence; request missing source or revision through the existing review lane."),
    7: ("writer", "NARRATION_GAP", "unsupported_points", "Review the outline against approved facts; keep unsupported statements out of the draft."),
    8: ("weather", "MISSING_FORECAST_IMPACT", "missing_impacts", "Check existing forecast completeness and applicable dates; do not invent weather or issue safety assurances."),
    9: ("routes", "ITINERARY_CONFLICT", "route_conflicts", "Review time and route constraints with current verified data; return options for HDVIA to assess."),
    10: ("images", "IMAGE_EVIDENCE_GAP", "unverified_images", "Check identity, original source and usage rights; keep unverified images out of publication."),
}
POLICY = "HDVIA_SUPPORT_ON_DEMAND_V1"


def tool(number):
    if type(number) is not int or number not in ROLES:
        raise ValueError("unknown support role")
    return "support." + ROLES[number][0]


def _advice(number, request):
    slug, reason, metric, suggestion = ROLES[number]
    count = request["metrics"][metric]
    return {"policy": POLICY, "agent": number, "role": slug,
            "reason": reason, "metric": metric, "count": count,
            "release": request["release"], "scope": "DEVELOPMENT",
            "request_digest": sha256(json.dumps(request, sort_keys=True,
                separators=(",", ":")).encode()).hexdigest(),
            "status": "HOLD_REVIEW_REQUIRED", "suggestion": suggestion,
            "model_called": False, "provider_calls": 0, "database_writes": 0,
            "execution_authorized": False, "publication_authorized": False,
            "release_authorized": False}


def review(number, request, *, allowed, current_release, verified, stop):
    """One explicit role, one confirmed gap; reject all untrusted/free-form data."""
    name = tool(number)
    if not isinstance(allowed, (set, frozenset)) or name not in allowed:
        raise AgentPermissionError("support role not permitted")
    if verified is not True or stop is not False:
        raise AgentPermissionError("support requires verified release and active caller")
    if (not isinstance(current_release, str) or
            not re.fullmatch(r"[a-f0-9]{40}", current_release)):
        raise ValueError("exact release required")
    _, reason, metric, _ = ROLES[number]
    if (type(request) is not dict or
            set(request) != {"release", "scope", "reason", "metrics"} or
            request["release"] != current_release or
            request["scope"] != "DEVELOPMENT" or request["reason"] != reason or
            type(request["metrics"]) is not dict or set(request["metrics"]) != {metric}):
        raise ValueError("invalid support request")
    count = request["metrics"][metric]
    if type(count) is not int or not 1 <= count <= 1_000_000:
        raise ValueError("confirmed nonzero bounded need required")
    # Isolated registry. Nothing is available to the public Tour Agent.
    registry = ToolRegistry()
    registry.register(name, lambda: _advice(number, request))
    return registry.execute(name, allowed=allowed)


def operational_need(sha, lane, processes):
    """Choose at most one role from sanitized, existing verified worker evidence.

    The enclosing native worker has already enforced its exact SHA and STOP.
    WATCHDOG_WAIT, capacity holds, mismatches and routine passes do not call.
    """
    if type(processes) is not dict:
        return None
    if lane == "campaign":
        p21 = processes.get("21", {})
        p24 = processes.get("24", {})
        p27 = processes.get("27", {})
        if (p21.get("status") != "HOLD_QUALITY_GATE_OR_NEW_EVIDENCE" or
                p24.get("current_scope") is not True):
            return None
        routes = p27.get("by_route", {})
        if type(routes) is not dict:
            return None
        options = ((4, p27.get("regressed")),
                   (6, routes.get("CHECK_BASE_COMPLETENESS")),
                   (2, routes.get("CHECK_BASE_RETRIEVAL")))
    elif lane == "weather-watch":
        if (processes.get("26", {}).get("status") != "CHECKED_AUTHENTICATED_REFRESH" or
                processes.get("09", {}).get("status") != "HOLD_MISSING_IMPACT"):
            return None
        options = ((8, 1),)
    else:
        return None
    for number, count in options:
        if type(count) is not int or not 1 <= count <= 1_000_000:
            continue
        _, reason, metric, _ = ROLES[number]
        return review(number, {"release": sha, "scope": "DEVELOPMENT",
                              "reason": reason, "metrics": {metric: count}},
                      allowed={tool(number)}, current_release=sha,
                      verified=True, stop=False)
    return None
