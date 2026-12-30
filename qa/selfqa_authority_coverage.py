"""Summarize observed ledger availability without altering evaluation or authority."""
from collections import Counter

_STATES = ("NOT_REQUESTED", "LEDGER_UNAVAILABLE", "LEDGER_VIEW_AVAILABLE")


def summarize(observations):
    counts = Counter()
    for item in observations:
        state = item.get("state") if isinstance(item, dict) else None
        counts[state if isinstance(state, str) and state in _STATES else "UNOBSERVED"] += 1
    return {
        "scope": "CLEAN_PACKAGE_DIAGNOSTIC",
        "policy": "OBSERVE_EXISTING_ANSWERS_ONLY",
        "observed_answers": sum(counts.values()),
        "states": {state: counts[state] for state in (*_STATES, "UNOBSERVED")},
        "runtime_content_assessment": "NOT_ASSESSED",
        "publication_authorized": False,
        "added_calls": 0,
    }
