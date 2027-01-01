"""Presentation-only English summaries of screened journey data. No model or I/O."""
import math
import re
from datetime import date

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
    "DUPLICATE_DAY_REVIEW": "Some day numbers repeat. Confirm the order.",
    "DAY_ORDER_REVIEW": "The day numbers are out of order. Check the original itinerary.",
    "DAY_COVERAGE_REVIEW": "The analysis may not cover every day. Check the original itinerary.",
    "DECLARED_DURATION_REVIEW": "The day count differs from the stated trip length.",
    "AIR_CONFIRM": "Confirm flight times, airports, check-in deadlines and connections.",
    "MARINE_CONFIRM": "Confirm tickets, sailing times and operating conditions with the operator.",
    "INLAND_WATER_CONFIRM": "Confirm the pier, operating times and weather with the boat operator.",
    "RAIL_CONFIRM": "Check train times, stations, tickets and pickup arrangements.",
    "CABLE_CONFIRM": "Verify cable car hours, tickets and operating status.",
    "TRANSFER_CONNECTION_REVIEW": "Confirm the transfer between the listed endpoints.",
    "INTERDAY_CONNECTION_REVIEW": "Confirm the connection from the previous day.",
    "TRANSFER_NO_WINDOW_GAP": "No separate time is shown for the connection. Check the transfer.",
    "CONNECTED_DELAY_REVIEW": "A delay on the first leg could affect later transfers.",
    "PASS_CONFIRM": "Check mountain pass conditions and allow extra travel time.",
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


_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_PART = {"sáng": "Morning", "trưa": "Noon", "chiều": "Afternoon", "tối": "Evening"}
_MODE = {"ROAD": "Road transfer", "AIR": "Flight", "RAIL": "Train", "SEA": "Sea transfer",
         "INLAND_WATER": "Inland waterway", "CABLE": "Cable car"}
_ACTIVITIES = {
    "tham quan": "Visit", "ghé thăm": "Visit", "ăn sáng": "Breakfast", "ăn trưa": "Lunch",
    "ăn tối": "Dinner", "nhận phòng": "Check in", "trả phòng": "Check out",
    "nhận phòng khách sạn": "Hotel check-in", "trả phòng khách sạn": "Hotel check-out",
    "tập trung": "Meet the group", "tập hợp": "Meet the group", "nghỉ ngơi": "Rest",
    "tự do": "Free time", "mua sắm": "Shopping", "đón đoàn": "Group pickup",
}
_CANCELLED = re.compile(r"\b(?:không|hủy|huỷ|bỏ|cancelled|canceled|skip|do not|no transfer)\b", re.I)


def _iso_date(value):
    try:
        return value if isinstance(value, str) and date.fromisoformat(value).isoformat() == value else None
    except ValueError:
        return None


def _calendar_match(departure, day):
    target = _iso_date(day.get("date"))
    number = day.get("day")
    return bool(departure and target and type(number) is int and number > 0
                and (date.fromisoformat(target) - date.fromisoformat(departure)).days == number - 1)


def _window(row):
    start, end = row.get("start"), row.get("end")
    if row.get("time_ambiguous"):
        return "Confirm time · "
    if isinstance(start, str) and _CLOCK.fullmatch(start):
        if end is None:
            return start + " · "
        if isinstance(end, str) and _CLOCK.fullmatch(end) and end > start:
            return f"{start}–{end} · "
        return "Confirm the date and time · "
    part = str(row.get("part") or "").strip()
    return _PART.get(part.casefold(), part) + " · " if part else ""


def _activity(row):
    """Only translate whole recognized activities, never arbitrary prose or qualifiers."""
    text = " ".join(str(row.get("text") or "").split())
    if not text:
        return "Confirm activity."
    key = text.rstrip(".").casefold()
    if key in _ACTIVITIES:
        return _ACTIVITIES[key]
    # A place label must occur exactly as given in this event. Do not infer a
    # visit from a header, a comparison, a negation or the day-level place list.
    for mention in _rows(row.get("source_mentions")):
        name = mention.get("label")
        if not mention.get("resolved_name") or not isinstance(name, str) or not name:
            continue
        for phrase, translation in _ACTIVITIES.items():
            if key == f"{phrase} tại {name.casefold()}":
                return f"{translation} at {name}"
            if phrase in ("tham quan", "ghé thăm") and key == f"{phrase} {name.casefold()}":
                return f"Visit {name}"
    if re.match(r"^(visit|lunch|breakfast|dinner|meet|check[- ](?:in|out)|free time|guided tour)\b", text, re.I):
        return text
    return "Original activity — " + text


def _leg_label(leg):
    if leg.get("choice"):
        return "Transfer options or costs require confirmation."
    source = leg.get("source_text")
    if isinstance(source, str) and _CANCELLED.search(source):
        return "Confirm transfer status. Original — " + source
    modes = leg.get("modes")
    mode = _MODE.get(str(modes[0])) if isinstance(modes, list) and len(modes) == 1 else None
    origin, destination = leg.get("origin"), leg.get("destination")
    if not (origin and destination) or leg.get("status") == "ENDPOINTS_REQUIRED":
        detail = (mode + " · " if mode else "") + "Confirm transfer endpoints and duration."
        return detail + (" Original — " + source if isinstance(source, str) and source else "")
    detail = _estimate(leg, True) or ("confirm duration" if mode else "confirm transport and duration")
    return " · ".join(s for s in (f"{origin} → {destination}", mode, detail) if s)


def _schedule(day):
    """One programme window per event, with any transfers in source order."""
    events = _rows(day.get("events"))
    legs = _rows(day.get("transfer_segments"))
    linked, separate = {}, []
    for leg in legs:
        index = leg.get("event_index")
        if (type(index) is int and 0 <= index < len(events)
                and leg.get("source_activity") in (None, events[index].get("text"))):
            linked.setdefault(index, []).append(leg)
        else:
            separate.append(leg)
    for index, event in enumerate(events[:24]):
        window = _window(event)
        optional = event.get("choice") or event.get("extra")
        group = linked.get(index, [])
        if not group or optional or _CANCELLED.search(str(event.get("text") or "")):
            flag = "Confirm choice or extra cost · " if optional else ""
            yield f"• {window}{flag}{_activity(event)}"
        elif len(group) == 1 and group[0].get("time_scope") != "SHARED_EVENT_WINDOW":
            yield f"• {window}{_leg_label(group[0])}"
        else:
            yield f"• {window}Shared transfer window. Confirm individual times."
            for leg in group[:12]:
                yield "  • " + _leg_label(leg)
    # Older records can have verified segments without the event index.
    for leg in separate[:12]:
        window = _window(leg) if leg.get("time_scope") == "EVENT_WINDOW" else ""
        yield f"• {window}{_leg_label(leg)}"
    if len(events) > 24 or len(separate) > 12 or any(len(group) > 12 for group in linked.values()):
        yield "See the original for additional activities and transfers."


def _forecast_numbers(impact):
    from weather_tour_analysis import planning_metric
    fields = (("max_rain_probability", "rain", "rain probability", "%"),
              ("max_wind_kmh", "wind", "wind", " km/h"),
              ("max_temperature_c", "tmax", "temperature", "°C"))
    metrics = []
    for field, key, label, unit in fields:
        number = planning_metric({key: impact.get(field)}, key)
        if number is not None:
            metrics.append(f"{label} {number:g}{unit}")
    return ", ".join(metrics)


def _plan_checkpoint(day, backups):
    """Only expand a checkpoint selected by the upstream weather planner."""
    events = _rows(day.get("events"))
    for leg in _rows(day.get("transfer_segments")):
        start, origin, destination = leg.get("start"), leg.get("origin"), leg.get("destination")
        if (leg.get("choice") or leg.get("time_scope") != "EVENT_WINDOW" or leg.get("modes") != ["ROAD"]
                or not origin or not destination or not isinstance(start, str) or not _CLOCK.fullmatch(start)):
            continue
        if any(line.startswith(f"Chặng {origin} → {destination} ") and
               f"Trước {start}, hỏi lái xe về tình trạng đường và giờ đến dự kiến." in line for line in backups):
            yield f"Before {start}, ask the driver about road conditions and the expected arrival time."
            break
    for event in events:
        start = event.get("start")
        if (event.get("choice") or event.get("extra") or not isinstance(start, str)
                or not _CLOCK.fullmatch(start) or _CANCELLED.search(str(event.get("text") or ""))):
            continue
        mentions = _rows(event.get("source_mentions"))
        place = mentions[0].get("resolved_name") if len(mentions) == 1 else None
        if not place:
            continue
        if any(line.startswith(f"Xác nhận điều kiện thực tế tại {place} trước giờ tham quan {start}.")
               for line in backups):
            yield f"Check conditions at {place} before the {start} visit."
            return
        if any(line.startswith("Nếu xe trễ, ") and line.endswith(f"lượt tham quan {place} lúc {start}.")
               for line in backups):
            yield f"If delayed, ask the operator about moving or shortening the {start} visit to {place}."
            return


def _day_weather(day, impacts, guidance, *, alert, conflict, departure):
    if alert:
        yield "Official alert · Follow the bulletin and confirm any route change with the operator."
        return
    current = [row for row in impacts if row.get("day") == day.get("day")]
    impact = current[0] if len(current) == 1 else {}
    if not impacts:
        return
    aligned = (_calendar_match(departure, day) and impact.get("forecast_basis") == "calendar_date"
               and impact.get("forecast_dates") == [day.get("date")])
    if not aligned or not guidance["complete"] or impact.get("forecast_status") != "AVAILABLE":
        yield "Forecast coverage is incomplete. Check the date, each stop and the route before departure."
        if aligned and impact.get("forecast_status") == "PARTIAL" and guidance["risky"]:
            yield "Some forecasts indicate elevated risk. Recheck affected activities with the operator."
        yield "Backup plan · If an activity cannot go ahead, agree on an alternative with the operator."
        return
    level = _RISK[impact["level"]]
    yield f"Weather · {level} forecast risk."
    if numbers := _forecast_numbers(impact):
        yield f"Daily maxima across stops · {numbers}. Check the hourly forecast for activity times."
    if any(r.get("date") == day.get("date") and not r.get("official_coverage_complete")
           for r in _rows(day.get("route_hazard_reviews"))):
        yield "Official coverage along the route is incomplete. Check conditions with the operator."
    if guidance["risky"]:
        yield "Backup plan · Ask the operator about shortening or moving outdoor activities."
        if not conflict:
            yield from _plan_checkpoint(day, guidance["backups"])
    else:
        yield "Recheck local conditions and service availability before departure."


def _english_lines(result, workspace, archived):
    from tour_briefing import day_operational_guidance

    ops = result.get("operations") or {}
    supplied = ops.get("kind") == "SUPPLIED_TOUR"
    days = _rows(ops.get("days") if supplied else workspace.get("days"))
    risks = workspace.get("risk_map") or {}
    impacts = _rows(result.get("weather_impact"))
    plans = _rows(workspace.get("plan_b"))
    departure = _iso_date(ops.get("start_date"))
    issues = _rows(ops.get("issues"))
    urgent = [i for i in issues if i.get("severity") in ("HIGH", "CRITICAL")]
    alerts = impacts + plans + [v for v in risks.values() if isinstance(v, dict)]
    has_alert = any(r.get("official_alerts") or r.get("official_messages") for r in alerts)
    if supplied:
        has_alert |= any(_iso_date(day.get("date")) and r.get("date") == day["date"]
                         and (r.get("messages") or r.get("official_alerts"))
                         for day in days for r in _rows(day.get("route_hazard_reviews")))
    if archived:
        yield "Saved analysis. Check current alerts, weather and travel times before departure."
    if has_alert:
        yield ("The saved analysis includes official alerts." if archived else
               "Official alerts are present. Check the original bulletin and follow official instructions.")
    if result.get("pending_clarification"):
        yield "Please confirm the missing details before using this itinerary."
        return
    if not archived:
        if supplied:
            yield (f"Departure date · {departure}" if departure else
                   "Departure date unconfirmed. Confirm it before relying on a forecast.")
            if days and not impacts:
                yield "Forecast coverage is incomplete. Check each stop and route before departure."
                if not has_alert:
                    yield "Backup plan · Agree on alternatives with the operator before changing the schedule."
        if days and not risks and not has_alert and not supplied:
            yield "Risk information is incomplete. Check current conditions before departure."
        for place, risk in list(risks.items())[:12]:
            if isinstance(risk, dict):
                level = _RISK.get(str(risk.get("level")), "not assessed")
                # A place-wide score cannot establish a low-risk day for a supplied tour.
                if not (has_alert or supplied) or level in ("high", "very high", "critical"):
                    yield f"Risk at {place} — {level}."
        for impact in impacts + plans:
            if not supplied and (impact.get("forecast_missing_places") or impact.get("incomplete_metric_places")):
                yield f"{_day_label(impact)} · Forecast coverage is incomplete."
            messages = impact.get("official_messages")
            if not isinstance(messages, list):
                continue
            for message in messages[:3]:
                if isinstance(message, str):
                    yield f"{_day_label(impact)} · Official notice in the original language — {message}"
        other = [i for i in issues if i.get("severity") not in ("HIGH", "CRITICAL")]
        for issue in (urgent + other)[:12]:
            if supplied and issue.get("code") == "DEPARTURE_REQUIRED":
                continue
            explanation = _ISSUE.get(str(issue.get("code")))
            if not explanation and issue.get("severity") in ("HIGH", "CRITICAL"):
                original = issue.get("message")
                if isinstance(original, str) and original.strip():
                    explanation = "Original warning — " + original
            if explanation or issue.get("severity") in ("HIGH", "CRITICAL"):
                yield _day_label(issue) + " · " + (explanation or "Check the warning in the original analysis.")
        if len(issues) > 12:
            yield "Check the original for the full list of warnings."
    if days:
        yield ("Stops identified in the supplied itinerary. Confirm connections separately."
               if supplied else "Proposed itinerary. Confirm the routes and travel times.")
    for day in days[:14]:
        names = day.get("places")
        places = [p for p in names if isinstance(p, str)] if isinstance(names, list) else []
        label = _day_label(day)
        if supplied and _iso_date(day.get("date")):
            label += f" ({day['date']})"
        yield label + (" — " + (" · " if supplied else " → ").join(places) if places else "")
        if archived:
            continue
        if supplied:
            # Reuse the same day-specific decision as the guide handoff. This
            # includes reviewed corridor alerts, not just the place risk map.
            guidance = day_operational_guidance(result, day)
            n = day.get("day")
            # Place-wide risk records are not scoped to a visit date. They
            # cannot make an alert for one day apply to every day of a tour.
            alert = bool(guidance["official"]) or any(
                row.get("day") == n and row.get("official_alerts") for row in plans)
            direct = {m for row in impacts if row.get("day") == n
                      for m in (row.get("official_messages") or [])[:3] if isinstance(m, str)}
            for message in guidance["official"]:
                if message not in direct:
                    yield "Official alert review in the original language — " + message
            conflict = any(i.get("day") in (None, n) for i in urgent)
            if conflict:
                yield "Confirm the flagged schedule with the operator before making changes."
            yield from _day_weather(day, impacts, guidance, alert=alert, conflict=conflict, departure=departure)
            yield from _schedule(day)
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
