"""Presentation-only English summaries of screened journey data. No model or I/O."""
import math
import re

_RISK = {"LOW": "low", "MEDIUM": "moderate", "HIGH": "high",
         "VERY_HIGH": "very high", "CRITICAL": "critical"}
_ROUTE = {"LIVE": "road estimate", "CACHE": "cached road estimate",
          "ESTIMATE": "rough estimate from straight-line distance"}
_ISSUE = {
    "ROAD_WINDOW_REVIEW": "Estimated driving time exceeds the available time.",
    "TIME_OVERLAP": "Activities overlap. Check which ones are required.",
    "TIME_RANGE_REVIEW": "Confirm the end date and time.",
    "TIME_SEQUENCE_REVIEW": "Check the order of the scheduled times.",
    "TRANSFER_GAP_OCCUPIED": "Scheduled activities fill the gap between transfers.",
    "DEPARTURE_REQUIRED": "Confirm the departure date before using a forecast.",
    "TRANSFER_TIME_OVERLAP": "Transfer windows overlap.",
    "DAY_SEQUENCE_REVIEW": "Check for missing days in the itinerary.",
}


def _rows(value):
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _metric(value):
    return type(value) in (int, float) and 0 < value <= 1_000_000 and math.isfinite(value)


def _estimate(row, supplied):
    if supplied:
        if (row.get("modes") != ["ROAD"] or row.get("choice")
                or row.get("status") != "ROAD_ESTIMATE_AVAILABLE"):
            return ""
        source = row.get("provider_state")
        if source not in ("LIVE", "CACHE"):
            return ""
        duration = row.get("duration_minutes")
    else:
        if row.get("interday_transfer_unknown"):
            return ""
        source = row.get("routing_confidence")
        duration = row.get("estimated_drive_minutes")
    km = row.get("distance_km")
    if not (_metric(duration) and _metric(km) and isinstance(source, str) and source in _ROUTE):
        return ""
    return f"{_ROUTE[source]}, {km} km, {duration} min"


def _day_label(row):
    day = row.get("day")
    return f"Day {day}" if type(day) is int and day > 0 else "Itinerary"


def _english_lines(result, workspace, archived):
    ops = result.get("operations") or {}
    supplied = ops.get("kind") == "SUPPLIED_TOUR"
    days = _rows(ops.get("days") if supplied else workspace.get("days"))
    risks = workspace.get("risk_map") or {}
    alerts = _rows(result.get("weather_impact")) + _rows(workspace.get("plan_b"))
    if archived:
        yield "Saved analysis. Check current alerts, weather and travel times before departure."
    has_alert = any(r.get("official_alerts") or r.get("official_messages")
                    for r in alerts + [v for v in risks.values() if isinstance(v, dict)])
    if has_alert:
        yield ("The saved analysis includes official alerts." if archived else
               "Official alerts are present. Check the original bulletin and follow official instructions.")
    if result.get("pending_clarification"):
        yield "Please confirm the missing details before using this itinerary."
        return
    if not archived:
        if days and not risks and not has_alert:
            yield "Risk information is incomplete. Check current conditions before departure."
        for place, risk in list(risks.items())[:12]:
            if isinstance(risk, dict):
                level = _RISK.get(str(risk.get("level")), "not assessed")
                # Never present a reassuring score beside an official alert.
                if not has_alert or level in ("high", "very high", "critical"):
                    yield f"Risk at {place} — {level}."
        for impact in alerts:
            if impact.get("forecast_missing_places") or impact.get("incomplete_metric_places"):
                yield f"{_day_label(impact)} · Forecast coverage is incomplete."
            messages = impact.get("official_messages")
            if not isinstance(messages, list):
                continue
            for message in messages[:3]:
                if isinstance(message, str):
                    yield f"{_day_label(impact)} · Official notice in the original language — {message}"
        for issue in _rows(ops.get("issues"))[:12]:
            explanation = _ISSUE.get(str(issue.get("code")))
            if explanation or issue.get("severity") in ("HIGH", "CRITICAL"):
                yield _day_label(issue) + " · " + (explanation or "Check the warning in the original analysis.")
    if days:
        yield ("Stops identified in the supplied itinerary. Confirm connections separately."
               if supplied else "Proposed itinerary. Confirm the routes and travel times.")
    for day in days[:14]:
        names = day.get("places")
        places = [p for p in names if isinstance(p, str)] if isinstance(names, list) else []
        label = _day_label(day)
        if supplied and day.get("date"):
            label += f" ({day['date']})"
        yield label + (" — " + (" · " if supplied else " → ").join(places) if places else "")
        if archived:
            continue
        if supplied:
            for leg in _rows(day.get("transfer_segments"))[:12]:
                if leg.get("choice"):
                    yield "• Transfer options or costs require confirmation."
                    continue
                start, end = leg.get("origin"), leg.get("destination")
                if not (start and end) or leg.get("status") == "ENDPOINTS_REQUIRED":
                    yield "• Confirm transfer endpoints and duration."
                    continue
                estimate = _estimate(leg, True) or "confirm transport and duration"
                window = ""
                times = leg.get("start"), leg.get("end")
                if (leg.get("time_scope") == "EVENT_WINDOW"
                        and all(isinstance(t, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t)
                                for t in times) and times[1] > times[0]):
                    window = f"{times[0]}–{times[1]} · "
                yield f"• {window}{start} → {end} · {estimate}"
        elif len(places) > 1 or day.get("interday_transfer_from") or day.get("interday_transfer_unknown"):
            yield "• " + (_estimate(day, False) or "Route and duration need confirmation.")
    if len(days) > 14:
        yield "See the original for the remaining days."


def english_summary(result, workspace, *, archived=False):
    """Keep factual prose, route evidence and source language in the original reply."""
    lines = list(_english_lines(result, workspace, archived))
    if not lines:
        return "English translation is unavailable for this response. The original follows."
    return "\n".join(["English summary · Partial translation", *lines,
                      "The original follows. Check the original wording of all warnings and source material."])
