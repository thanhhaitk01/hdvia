"""Bounded view of the existing road delay analysis. No storage or provider calls."""
from journey_operations import connected_delay_review, events, transfer_segments

_TIMING_GAPS = {"DAY_COVERAGE_REVIEW", "DAY_ORDER_REVIEW", "DUPLICATE_DAY_REVIEW",
                "DAY_SEQUENCE_REVIEW", "TIME_RANGE_REVIEW", "TIME_SEQUENCE_REVIEW",
                "TIME_OVERLAP", "DECLARED_DURATION_REVIEW"}


def sample_legs():
    """Fixed teaching exercise. The example durations are deliberately hypothetical."""
    labels = ("Đà Nẵng", "Hội An", "Mỹ Sơn")
    places = [{"name": name, "entity_id": f"example:{i}"} for i, name in enumerate(labels)]
    original = ("07:30–08:25: Xe từ Đà Nẵng đến Hội An\n"
                "08:30–09:30: Xe từ Hội An đến Mỹ Sơn\n"
                "09:35–10:55: Xe từ Mỹ Sơn đến Đà Nẵng")
    legs = transfer_segments(events(original), places)
    return [dict(leg, provider_state="EXAMPLE", duration_minutes=minutes, status="ROAD_ESTIMATE_AVAILABLE")
            for leg, minutes in zip(legs, (50, 60, 75), strict=True)]


def _clock(start, minutes):
    total = int(start[:2])*60 + int(start[3:]) + minutes
    return f"{total // 60 % 24:02d}:{total % 60:02d}" + (f" (+{total // 1440})" if total >= 1440 else "")


def _cards(number, legs, *, sample=False):
    if not isinstance(legs, list) or not 2 <= len(legs) <= 256:
        return
    # Invalid legs must break a chain, never disappear and join the two sides.
    clean = []
    for leg in legs:
        if not isinstance(leg, dict):
            return
        allowed = ("EXAMPLE",) if sample else ("LIVE", "CACHE")
        valid = (leg.get("provider_state") in allowed
                 and type(leg.get("duration_minutes")) is int and 0 < leg["duration_minutes"] <= 1440
                 and all(isinstance(leg.get(k), str) and leg[k].strip() and len(leg[k]) <= 160
                         for k in ("origin", "destination")))
        clean.append(leg if valid else {})
    for chain in connected_delay_review(clean)["chains"]:
        if len(chain["segment_indices"]) > 12:
            continue
        cases = []
        for case in chain["cases"]:
            first_delay = case["hypothetical_first_leg_delay_minutes"]
            rows = []
            for pos, impact in enumerate(case["segments"]):
                leg = clean[impact["segment_index"]]
                late = impact["start_delay_minutes"]
                # The first leg takes longer. The following starts move only
                # when the preceding arrival passes the planned start.
                extra = first_delay if pos == 0 else 0
                rows.append(dict(origin=leg["origin"], destination=leg["destination"],
                                 start=leg["start"], end=leg["end"], minutes=leg["duration_minutes"],
                                 arrival=_clock(leg["start"], late + leg["duration_minutes"] + extra),
                                 late_start=late, overrun=impact["window_overrun_minutes"]))
            cases.append({"delay":first_delay, "legs":rows})
        yield {"day":number, "sample":sample, "cases":cases}


def preview_scenario():
    return next(_cards(1, sample_legs(), sample=True))


def delay_cards(result):
    """Screened, active tours only. A compact display, never a feasibility decision."""
    if not isinstance(result, dict) or result.get("pending_clarification"):
        return []
    ops = result.get("operations")
    if not isinstance(ops, dict) or ops.get("kind") != "SUPPLIED_TOUR":
        return []
    issues, days = ops.get("issues"), ops.get("days")
    if not isinstance(issues, list) or not isinstance(days, list) or len(days) > 31:
        return []
    skip = set()
    for item in issues:
        if not isinstance(item, dict) or not isinstance(item.get("code"), str):
            return []
        if item["code"] in _TIMING_GAPS:
            if type(item.get("day")) is not int:
                return []
            skip.add(item["day"])
    cards = []
    for day in days:
        if not isinstance(day, dict) or type(day.get("day")) is not int or day["day"] < 1:
            return []
        if day["day"] in skip:
            continue
        for card in _cards(day["day"], day.get("transfer_segments")):
            cards.append(card)
            if len(cards) == 4:
                return cards
    return cards
