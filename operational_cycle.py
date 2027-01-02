"""Work and aggregate observations from the two existing authenticated schedulers.

A receipt describes a bounded operation, never independent acceptance. No new
credentials, source acquisition, provider call, publication, or release grant.
"""
from __future__ import annotations

import json
import re
import subprocess


def watch_impact(forecast):
    """Compute planning alternatives before the watch refresh is committed."""
    from weather_tour_analysis import (FORECAST_DAYS, complete_planning_metrics,
                                       describe_impact, impact_groups)
    if (len(forecast) != FORECAST_DAYS or
            not all(complete_planning_metrics(row) for row in forecast)):
        raise ValueError("incomplete forecast")
    dates = {r["date"] for group in impact_groups(forecast) for r in group}
    return {"attention_days": len(dates), "advice": describe_impact(forecast)}


def emit(sha, run_id, lane, processes):
    if (not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha) or
            type(run_id) is not int or run_id <= 0):
        raise ValueError("invalid workflow identity")
    record = {"sha": sha, "run_id": run_id, "lane": lane, "processes": processes,
              "acceptance": "NOT_VERIFIED", "publication_authorized": False,
              "release_authorized": False}
    # Advisory failures must never interrupt the native worker/checkpoint.
    try:
        from support_agents import operational_need
        advice = operational_need(sha, lane, processes)
        if advice is not None:
            record["support_advisory"] = advice
    except Exception:
        record["support_advisory_status"] = "HOLD_SUPPORT_UNAVAILABLE"
    print("HDVIA_OPERATIONAL_CYCLE " + json.dumps(record, separators=(",", ":")), flush=True)


def weather_observations(payload, limit, *, verified):
    """No places, dates or free-form provider fields in the public workflow."""
    from capacity_control import LIMITS
    from workflow_resilience import valid_weather_refresh
    within_cap = type(limit) is int and 1 <= limit <= LIMITS["weather"]
    ok = (verified is True and within_cap and isinstance(payload, dict)
          and payload.get("ok") is True and valid_weather_refresh(payload)
          and payload["count"] <= limit)
    evidence = {
        "09": {"status": "HOLD_REFRESH_OR_VERSION"},
        "23": {"status": "LIMIT_APPLIED" if within_cap else "HOLD_LIMIT",
               "limit": limit if within_cap else 0},
        "26": {"status": "CHECKED_AUTHENTICATED_REFRESH" if ok else "HOLD_RECONCILE"},
    }
    if ok:
        impacts = [row.get("impact") for row in payload["updated"]]
        if any(not isinstance(v, dict) or type(v.get("attention_days")) is not int
               or not 0 <= v["attention_days"] <= 7
               or not isinstance(v.get("advice"), list) or not v["advice"] for v in impacts):
            evidence["09"] = {"status": "HOLD_MISSING_IMPACT"}
        else:
            evidence["09"] = {
                "status": "IMPACT_REVIEWED" if impacts else "NO_POINTS_REFRESHED",
                "points": len(impacts),
                "point_days_for_review": sum(v["attention_days"] for v in impacts),
            }
    return evidence


def resume_checkpoint(restore, run_id):
    """Only the pre-work, read-only artifact restore may retry once on timeout.

    Never retry an ambiguous POST, an integrity failure, or a rejected credential.
    The retried read is subjected to all original provenance checks.
    """
    retried = False
    try:
        state = restore(run_id)
    except subprocess.TimeoutExpired:
        retried = True
        state = restore(run_id)
    if type(state["last_run"]) is not int or not 0 <= state["last_run"] < run_id:
        raise ValueError("checkpoint must precede this run")
    return state, retried


def development_batch(state, proposed):
    """Slow the remaining sweep after regression of a paired development control.

    Do not inspect acceptance results or authorize any change to scoring, level
    promotion, weights, or execution caps. The cap expires with the paired sweep.
    """
    from development_review_queue import recheck_summary
    if recheck_summary(state).get("regressed", 0):
        return min(proposed, 4)
    return proposed


def campaign_observations(state, sha, previous_run, retried, budget, steps, status):
    from development_review_queue import review_summary
    from hdvia_evolution_control import plan

    waiting = status == "WATCHDOG_WAIT"
    cause = state["status"] if waiting else status
    responses = {
        "HOLD_BACKPRESSURE": "DEFER_UNTIL_CAPACITY_RECOVERS",
        "HOLD_CAPACITY_PROBE": "DEFER_UNTIL_CAPACITY_RECOVERS",
        "HOLD_RECONCILE_REMOTE_OR_VERSION": "RECHECK_VERSION_AND_SNAPSHOT",
        "HOLD_QUALITY_GATE_OR_NEW_EVIDENCE": "REVIEW_DEVELOPMENT_GAPS",
        "HOLD_WAITING_FOR_NEW_APPROVED_CASES": "AWAIT_APPROVED_CASES",
        "RESUME_NEXT_WATCHDOG": "RESUME_FROM_CHECKPOINT",
    }
    if cause not in responses:
        cause = "HOLD_UNKNOWN"
    current = state["scope_sha"] == sha
    review = review_summary(state, limit=0) if current else {}
    paired = review.get("paired_recheck", {})
    # These are development signals. Project 180 activation remains supervised.
    regression = paired.get("regressed", 0)
    learning = "failure" if regression else "unknown"
    boundary = plan(sha, learning=learning)["project_180"]["state"]
    return {
        "21": {"status": "WATCHDOG_WAIT" if waiting else cause,
               "reason": cause, "steps": steps},
        "23": {"status": budget["pressure"], "step_limit": budget["caps"]["training_steps"],
               "batch_limit": budget["caps"]["training_batch"]},
        "24": {"status": "RUNNER_CHECKPOINT_READ_BACK", "previous_run": previous_run,
               "current_scope": current},
        "26": {"status": "HOLD_RECONCILE" if cause in {
                   "HOLD_UNKNOWN", "HOLD_CAPACITY_PROBE", "HOLD_RECONCILE_REMOTE_OR_VERSION"}
               else "GUARDED_NO_PUBLICATION"},
        "27": {"status": ("HOLD_OTHER_RELEASE" if not current else
                          "REDUCE_DEVELOPMENT_BATCH" if regression else
                          "DEVELOPMENT_REVIEW" if review.get("available") else "AWAIT_DEVELOPMENT"),
               "project_180": boundary, "regressed": regression,
               "recovered": paired.get("recovered", 0), "by_route": review.get("by_route", {}),
               "truncated": review.get("truncated", False)},
        "28": {"status": responses.get(cause, "HOLD_REVIEW"), "timeout_retry": retried,
               "prior_checkpoint_restored": previous_run > 0},
    }
