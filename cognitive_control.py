"""HDVIA cognitive control: bounded planning and evidence-coverage review.

A model may propose a plan, never a fact or a permission. This module does not
call providers, persist queries or promote knowledge. Coverage is NOT truth.
"""
from __future__ import annotations
import json
import re

VERSION = "1.0"
DIMENSIONS = {
    "weather": ("weather", "weather_impact"),
    "distance": ("route", "routes", "route_segments", "transfer_segments"),
    "risk": ("risks", "risk_map"),
    "plan_b": ("plan_b",),
    "history": (), "culture": (), "food": (), "script": (),
    "current": (), "destination": (), "geography": (), "religion": (),
    "architecture": (), "nature": (), "people": (), "economy": (),
    "festival": (), "admin": (), "opening_hours": (), "price": (),
    "itinerary": ("days",), "route": ("route", "routes", "route_segments"),
}
ALIASES = {"guide_script": "script", "current_status": "current",
           "current_events": "current", "tourism": "destination",
           "plan_b": "plan_b", "food": "food"}
UNTRUSTED = {"UNKNOWN", "CANDIDATE", "UNVERIFIED", "CANDIDATE_REVIEW",
             "DISCOVERY", "NOT_CONFIGURED"}
GAP_TEXT = ("chưa có đủ", "chưa đủ thông tin", "thiếu dữ liệu",
            "chưa có dữ liệu", "chưa xác định được", "không đủ bằng chứng",
            "chưa tìm thấy", "chưa thể xác nhận")

def _dimension(value):
    key = str(value or "").strip().lower()
    key = ALIASES.get(key, key)
    return key if key in DIMENSIONS else ""

def _rows(value):
    return value if isinstance(value, list) else []

def _dict(value):
    return value if isinstance(value, dict) else {}

def _unique(values):
    return list(dict.fromkeys(x for x in values if x))

def _has_gap(value):
    text = str(value or "").casefold()
    return any(marker in text for marker in GAP_TEXT)

def plan(query, primary, intents, places):
    """Plan from the existing recognizer without inventing subjects."""
    q = str(query or "")
    subjects = _unique(str(p.get("name") or "").strip()[:160]
                       for p in _rows(places) if isinstance(p, dict))[:32]
    requested = _unique([_dimension(primary)] +
                        [_dimension(i) for i in _rows(intents)])
    # Distinguish requested day labels from duration; a day number is not a date.
    days = sorted({int(v) for v in re.findall(r"(?<!\w)ngày\s+([1-9]\d?)\b", q, re.I)})
    return {"version": VERSION, "primary": _dimension(primary),
            "requested": requested, "subjects": subjects, "day_refs": days,
            "strategy": "SPECIALIST_EVIDENCE_FIRST",
            "model_mode": "NOT_REQUESTED"}

def validate_model_plan(raw, baseline):
    """Validate a model's closed-schema proposal; no text/facts are accepted.

    An approved caller may provide its model output. The proposal can reorder
    known dimensions, not add facts, entities, tools or side effects.
    """
    try:
        if isinstance(raw, str) and len(raw) <= 4096:
            raw = json.loads(raw)
        if not isinstance(raw, dict) or set(raw) != {"order", "clarify"}:
            return None
        order = raw["order"]
        allowed = baseline.get("requested") or []
        if (not isinstance(order, list) or not all(isinstance(x, str) for x in order)
                or len(order) != len(allowed) or len(set(order)) != len(order)
                or set(order) != set(allowed)
                or not isinstance(raw["clarify"], bool)):
            return None
        return {"order": order, "clarify": raw["clarify"],
                "status": "ADVISORY_ONLY"}
    except (ValueError, TypeError):
        return None

def review(baseline, result):
    """Inspect actual specialist output. Missing support is never called false."""
    result = _dict(result)
    contract = _dict(result.get("query_contract"))
    requested = _unique(baseline.get("requested", []) +
                        [_dimension(x) for x in _rows(contract.get("requested_dimensions"))])
    evidence = _rows(result.get("knowledge_evidence"))
    supported = set()
    for row in evidence:
        if not isinstance(row, dict):
            continue
        # Explicit VERIFIED status and a source are required for this audit.
        if (str(row.get("status") or "").upper() == "VERIFIED"
                and row.get("source") and row.get("fact") and not _has_gap(row["fact"])):
            dim = _dimension(row.get("claim_key") or row.get("domain"))
            if dim:
                supported.add(dim)
    present, missing = [], []
    for dim in requested:
        keys = DIMENSIONS.get(dim, ())
        found = dim in supported or any(bool(result.get(key)) for key in keys)
        (present if found else missing).append(dim)
    known = set(baseline.get("subjects", []))
    actual = {str(p.get("name") or "").strip() for p in _rows(result.get("places"))
              if isinstance(p, dict)}
    missing_subjects = len(known - actual)
    status = str(result.get("data_status") or "").upper()
    explicit_gap = status in UNTRUSTED or _has_gap(result.get("answer"))
    answer_empty = not str(result.get("answer") or "").strip()
    # A populated weather object or route alone is not proof of freshness/accuracy.
    needs_review = bool(missing or missing_subjects or explicit_gap or answer_empty)
    return {"version": VERSION, "status": "NEEDS_REVIEW" if needs_review else "COVERAGE_PRESENT",
            "requested": requested, "coverage_present": present, "coverage_unknown": missing,
            "missing_subject_count": missing_subjects, "explicit_gap": explicit_gap,
            "answer_empty": answer_empty, "verified_truth": False,
            "next_action": "CHECK_MISSING_EVIDENCE" if needs_review else "NORMAL_VALIDATION",
            "provider_calls": 0}

def attach(cns, query, primary, intents, places, result):
    """Add audit metadata only, preserving existing response and UI contracts."""
    baseline = plan(query, primary, intents, places)
    cns["cognitive_control"] = review(baseline, result)
    return cns
