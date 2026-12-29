"""Evidence-bound impact screening; not official warnings or safety clearance.

Daily forecast indicators retain their specific place/date and measurement.
An endpoint observation never establishes weather along a route corridor.
"""
from weather_tour_analysis import PLANNING_METRICS, planning_metric

LEVELS = ("LOW", "UNKNOWN", "MEDIUM", "HIGH")
SEVERE_CODES = frozenset({65, 67, 75, 82, 86, 95, 96, 99})


def forecast_risk_evidence(rows):
    """Reuse existing planning thresholds without introducing new hazard cutoffs."""
    rows = rows if isinstance(rows, list) else []
    signals, missing = [], []
    for row in rows:
        values = {key: planning_metric(row, key) for key in PLANNING_METRICS}
        day = row.get("date") if isinstance(row, dict) else None
        gaps = [key for key, value in values.items() if value is None]
        if gaps:
            missing.append({"date": day, "metrics": gaps})
        for key, value in values.items():
            if value is None:
                continue
            severity = None
            if key == "code" and value in SEVERE_CODES:
                severity = "HIGH"
            elif key == "rain":
                severity = "HIGH" if value >= 70 else "MEDIUM" if value >= 45 else None
            elif key == "wind":
                severity = "HIGH" if value >= 45 else "MEDIUM" if value >= 30 else None
            elif key == "tmax" and value >= 35:
                severity = "MEDIUM"
            if severity:
                signals.append({"date": day, "metric": key, "value": value, "level": severity,
                                "provider_state": row.get("provider_state", "UNSPECIFIED"),
                                "provider": row.get("provider"),"source_url": row.get("source_url"),
                                "fetched_at": row.get("fetched_at")})
    incomplete = not rows or bool(missing)
    level = max((s["level"] for s in signals), key=LEVELS.index,
                default="UNKNOWN" if incomplete else "LOW")
    return {"level": level, "incomplete": incomplete, "signals": signals, "missing": missing,
            "basis": "DAILY_PLANNING_INDICATORS", "hourly_overlap_verified": False,
            "official_warning": False, "safety_clearance": False}


def transfer_endpoint_review(segments, points, target_date, *, official_alerts=()):
    """Attach exact identity/date endpoint evidence; never extrapolate to a road."""
    if len(segments) > 256:
        return {"state": "SCOPE_LIMIT", "legs": [], "corridor_coverage_verified": False}
    indexed = {}
    ambiguous = set()
    for point in points:
        eid = point.get("entity_id")
        if not isinstance(eid, str) or not eid:
            continue
        if eid in indexed and indexed[eid] != point:
            ambiguous.add(eid)
        indexed[eid] = point
    from journey_alert_overlap import review_alert_windows
    legs = []
    for segment in segments:
        ends = []
        for role in ("origin", "destination"):
            eid, name = segment.get(role + "_entity_id"), segment.get(role)
            point = indexed.get(eid) if isinstance(eid, str) and eid not in ambiguous else None
            valid = bool(target_date and point and point["name"] == name and point["date"] == target_date)
            ends.append({"role": role, "name": name, "entity_id": eid,
                         "level": point["level"] if valid else "UNKNOWN",
                         "incomplete": point["incomplete"] if valid else True,
                         "signals": point["signals"] if valid else [],
                         "official_bulletin_ids": point["official_bulletin_ids"] if valid else []})
        levels = [x["level"] for x in ends]
        # Shared or alternative travel windows are never assigned exact hours.
        legs.append({"event_index": segment.get("event_index"), "segment_index": segment.get("segment_index"),
                     "date": target_date, "modes": segment.get("modes", []),
                     "choice": bool(segment.get("choice")), "endpoints": ends,
                     "screening_level": max(levels, key=LEVELS.index),
                     "official_window_matches": review_alert_windows(segment,target_date,official_alerts,
                         {x["entity_id"] for x in ends if x["entity_id"] and x["official_bulletin_ids"]}),
                     "endpoint_scope_complete": not any(x["incomplete"] for x in ends),
                     "corridor_coverage_verified": False, "hourly_overlap_verified": False,
                     "service_availability_verified": False, "safety_clearance": False})
    return {"state": "ENDPOINT_SCREENING_ONLY" if legs else "NOT_APPLICABLE", "legs": legs,
            "corridor_coverage_verified": False, "safety_clearance": False}


def risk_evidence_messages(impact, target_date):
    """Concise user-facing explanations from exact-day validated evidence only."""
    if not target_date:
        return []
    labels = {"rain": "xác suất mưa tối đa", "wind": "gió tối đa",
              "tmax": "nhiệt độ cao nhất", "code": "mã hiện tượng dự báo"}
    units = {"rain": "%", "wind": " km/h", "tmax": "°C", "code": ""}
    messages = []
    for point in impact.get("point_risk_evidence", []):
        if point.get("date") != target_date or not point.get("name"):
            continue
        bits = [f"{labels[s['metric']]} {s['value']:g}{units[s['metric']]}"
                for s in point.get("signals", []) if s.get("date") == target_date
                and s.get("metric") in labels and type(s.get("value")) in (int, float)]
        if bits:
            messages.append(f"{point['name']}: " + ", ".join(dict.fromkeys(bits))
                            + " (chỉ báo dự báo ngày, không xác định giờ xảy ra).")
    review = impact.get("transfer_weather_review") or {}
    if review.get("state") == "SCOPE_LIMIT":
        messages.append("Chưa đánh giá đủ các chặng; cần chia lịch trình để rà soát.")
    for leg in review.get("legs", []):
        if leg.get("date") != target_date:
            continue
        ends = leg.get("endpoints", [])
        if len(ends) != 2 or not all(x.get("name") for x in ends):
            continue
        if leg.get("screening_level") in {"MEDIUM", "HIGH"} or not leg.get("endpoint_scope_complete"):
            messages.append(f"Chặng {ends[0]['name']} → {ends[1]['name']}: cần kiểm tra điều kiện dọc tuyến"
                            " và tình trạng vận hành; dự báo hai đầu chặng không xác nhận toàn tuyến hoặc giờ di chuyển.")
    return list(dict.fromkeys(messages))[:12]
