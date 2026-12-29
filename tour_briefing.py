"""Read-only briefing projection for supplied tours; never infer corridor crossings."""
import unicodedata
from datetime import date


def _key(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).casefold().split())


def _texts(rows):
    return list(dict.fromkeys(x.strip() for x in rows if isinstance(x, str) and x.strip()))


def incomplete_forecast_plan(day):
    return {"day": day, "trigger": "Chưa đủ dữ liệu dự báo theo ngày.",
            "action": "Xác nhận điều kiện thực tế và dịch vụ trước khi thực hiện.",
            "plan_c": "Thống nhất phương án thay thế với điều hành nếu hoạt động không thể thực hiện."}


def day_operational_guidance(result, day):
    """Single read-only decision for both guide briefing and chat.

    Preserve upstream day scoping. A partial/misaligned forecast never
    becomes a low-risk conclusion; official alerts outrank normal options.
    """
    n = day.get("day")
    forecasts = [x for x in result.get("weather_impact", []) if isinstance(x, dict) and x.get("day") == n]
    official = _texts(m for x in forecasts for m in x.get("official_messages", []))
    official_present = bool(official or any(x.get("official_alerts") for x in forecasts))
    target = day.get("date")
    try:
        valid_date = isinstance(target, str) and date.fromisoformat(target).isoformat() == target
    except ValueError:
        valid_date = False
    exact = [x for x in forecasts if valid_date and isinstance(x.get("forecast_dates"), list)
             and x["forecast_dates"] and all(d == target for d in x["forecast_dates"])]
    complete = bool(exact and len(exact) == len(forecasts) and not any(
        x.get("forecast_missing_places") or x.get("incomplete_metric_places")
        or x.get("level") not in {"LOW", "MEDIUM", "HIGH"} for x in exact))
    risky = any(x.get("level") in {"HIGH", "MEDIUM"} for x in exact)
    forecast_contingency = not complete and any(x.get("level") in {"UNKNOWN", "LOW", "MEDIUM", "HIGH"}
                                                for x in forecasts)
    plans = [x for x in result.get("plan_b", []) if isinstance(x, dict) and x.get("day") == n]
    if official_present:
        if not official:
            official = ["Có cảnh báo chính thức theo dữ liệu ngày tour; cần đối chiếu nội dung với đơn vị có thẩm quyền."]
        backups = _texts(v for x in plans if x.get("official_alerts") for v in (x.get("action"), x.get("plan_c")))
        if not backups:
            backups = ["Đối chiếu cảnh báo với điều hành và đơn vị vận hành trước khi tiếp tục hoặc đổi lịch."]
    elif risky:
        levels = {row["level"] for row in exact if row.get("level") in {"HIGH", "MEDIUM"}}
        backups = _texts(v for x in plans if x.get("forecast_level") in levels
                         and x.get("forecast_dates") == [target] and not x.get("official_alerts")
                         for v in (x.get("action"), x.get("plan_c")))
        if not backups:
            backups = ["Xác nhận điều kiện thực tế và thống nhất phương án thay thế với điều hành trước khi tiếp tục hoạt động bị ảnh hưởng."]
    elif forecast_contingency:
        plan = incomplete_forecast_plan(n)
        backups = [plan["action"], plan["plan_c"]]
    else:
        backups = _texts(v for x in (day.get("operational_profile") or {}).get("alternatives", []) for v in (x.get("plan_b"), x.get("plan_c")))
    actions = _texts(x.get("action") for x in exact if complete or x.get("level") in {"HIGH", "MEDIUM"}) if not official_present else []
    if valid_date and not official_present:
        from journey_risk_evidence import risk_evidence_messages
        actions = _texts([*actions, *(message for forecast in forecasts
                                      for message in risk_evidence_messages(forecast, target))])
    return {"official": official, "complete": complete, "actions": actions,
            "backups": backups, "review": not complete or official_present or risky, "risky": risky,
            "forecast_contingency": forecast_contingency}


def _day_handoff(result, day, sites, routes):
    """Guide-facing preparation/operation/debrief from existing specialists.

    Tasks are proposals, never completed work or new destination facts.
    Keep date, day scope, optional services and official-alert priority intact.
    """
    n = day.get("day")
    ops = result.get("operations") or {}
    brief = result.get("pre_tour_brief") or {}
    profile = day.get("operational_profile") or {}
    texts = _texts
    issues = [i for i in ops.get("issues", []) if i.get("day") == n or i.get("day") is None]
    urgent = texts(i.get("message") for i in issues if i.get("severity") == "HIGH")
    before = ["Xác nhận số khách, giờ và điểm tập trung với điều hành."]
    before += texts(i.get("message") for i in issues if i.get("severity") != "HIGH")
    before += texts(("Dịch vụ tùy chọn — " if x.get("optional") else "") + str(x.get("task") or "")
                    for x in profile.get("services", []) if x.get("task"))
    before += texts(x.get("task") for x in brief.get("guest_requirements", []) if x.get("status") == "NEEDS_CONFIRMATION")
    for key in ("guest_pace_review", "guest_accessibility_review"):
        before += texts(x.get("task") for x in brief.get(key, []) if x.get("day") == n)
    missing_sites = [s["name"] for s in sites if s["status"] == "NEEDS_RESEARCH"]
    if missing_sites:
        before.append("Xác minh tư liệu đúng điểm: " + ", ".join(missing_sites) + ".")
    if routes and any(r["corridor_status"] != "VERIFIED_ADMIN_CROSSINGS" for r in routes):
        before.append("Xác minh các địa danh trên tuyến; không dùng điểm đầu/cuối thay cho toàn tuyến.")
    guidance = day_operational_guidance(result, day)
    urgent = guidance["official"] + urgent
    if not guidance["complete"]:
        before.append("Kiểm tra lại dự báo đúng ngày và từng điểm; chưa đủ căn cứ cho toàn bộ ngày tour.")
    before += guidance["actions"]
    during = ["Thông báo lịch trong ngày, thời gian và điểm tập kết; kiểm đếm khách trước khi di chuyển.",
              "Điều chỉnh nhịp tham quan theo nhu cầu thực tế; xác nhận với điều hành trước khi đổi dịch vụ."]
    if sites:
        during.append("Thuyết minh theo từng điểm đã xác minh; tách sự kiện, truyền thuyết và nội dung còn thiếu nguồn.")
    backup = guidance["backups"]
    return {"status": "REVIEW_REQUIRED", "priority_checks": texts(urgent),
            "before": texts(before), "during": texts(during), "conditional_backup": texts(backup),
            "after": ["Ghi nhận giờ và dịch vụ thực tế, phản hồi khách, phát sinh và việc cần bàn giao cho ngày tiếp theo.",
                      "Đưa thông tin cần xác minh vào vòng học; không coi ghi nhận chưa kiểm duyệt là dữ kiện chính thức."],
            "note": "Đề xuất tác nghiệp để HDV và điều hành xác nhận; không phải xác nhận tour khả thi hoặc đã đặt dịch vụ."}


def _route_endpoints(leg, places):
    """Resolve the oriented leg from exact endpoint IDs and names."""
    pair=[]
    for role in ("origin","destination"):
        entity_id=leg.get(role+"_entity_id")
        matches=[p for p in places if isinstance(p,dict) and _key(p.get("name"))==_key(leg.get(role))
                 and p.get("entity_id")==entity_id and p.get("resolution_status") not in {"UNRESOLVED","AMBIGUOUS"}]
        if not entity_id or len(matches)!=1:
            return ()
        pair.append(matches[0])
    return tuple(pair)


def _route_references(geometry, pair, catalog):
    """Read-only nearby references, separate from administrative crossings."""
    from geo_temporal_intelligence import route_geometry_candidates
    candidates=[rows[0] for rows in catalog.values() if len(rows)==1]
    data={"routes":[{"geometry":geometry}]}
    refs,status=route_geometry_candidates(data,*pair,candidates)
    return [{"name":r["name"],"entity_id":r.get("entity_id"),
             "route_fraction":r["route_fraction"],"status":"CANDIDATE_ONLY"} for r in refs[:12]],status


def _route_review_projection(review):
    if not isinstance(review, dict):
        return {}
    crossings = review.get("crossings")
    notices = review.get("notices")
    output = {}
    if (crossings and review.get("admin_level") in {"province", "commune"}
            and review.get("crossing_source") and review.get("boundary_sha256")):
        output.update(crossings=crossings, admin_level=review["admin_level"],
                      crossing_source=review["crossing_source"], boundary_sha256=review["boundary_sha256"])
    if notices:
        output["notices"] = notices
    if output and review.get("route_sha256"):
        return {**output, "route_sha256": review["route_sha256"]}
    return {}


def attach_tour_briefing(result, curated_by_name, *, route_evidence=None):
    """Attach guide preparation using only the current server route verifier.

    Saved or provider-supplied crossing flags are never used as approval.
    """
    from geo_temporal_intelligence import geometry_matches_endpoints
    ops = result.get("operations") or {}
    if ops.get("kind") != "SUPPLIED_TOUR":
        return result
    catalog = {}
    for card in curated_by_name.values():
        if isinstance(card, dict) and card.get("name"):
            catalog.setdefault(_key(card["name"]), []).append(card)
    # A journey with unresolved entity ambiguity must not promote name-only facts.
    ambiguous = bool(result.get("pending_clarification"))
    route_budget=4
    for day in ops.get("days", []):
        sites = []
        by_name = {}
        for name in day.get("places", []):
            key = _key(name)
            if not key or key in by_name:
                continue
            matches = catalog.get(key, [])
            card = matches[0] if len(matches) == 1 and not ambiguous else {}
            topics = []
            for field, label in (("overview", "Giới thiệu"), ("history", "Lịch sử"),
                                 ("culture", "Văn hóa"), ("food", "Ẩm thực")):
                value = card.get(field)
                if isinstance(value, str) and value.strip():
                    topics.append({"topic": label, "text": value.strip()[:1200]})
            site = {"name": name, "topics": topics,
                    "status": "CURATED_REFERENCE" if topics else "NEEDS_RESEARCH"}
            sites.append(site)
            by_name[key] = site
        routes = []
        for leg in day.get("transfer_segments", []):
            a, b = leg.get("origin"), leg.get("destination")
            endpoints = []
            for name in (a, b):
                site = by_name.get(_key(name))
                if site and site["topics"] and not leg.get("choice"):
                    endpoints.append({"name": name, "topics": site["topics"][:2]})
            references, reference_status = [], "GEOMETRY_UNAVAILABLE"
            corridor_status = "NEEDS_ROUTE_GEOMETRY_AND_ADMIN_CROSSINGS"
            review = {}
            eligible = (not ambiguous and not leg.get("choice") and leg.get("modes") == ["ROAD"]
                        and leg.get("route_geometry_status") in {"OSRM_LIVE_GEOMETRY", "OSRM_CACHE_GEOMETRY"})
            if eligible and route_budget > 0:
                route_budget -= 1
                geometry = leg.get("route_geometry")
                pair = _route_endpoints(leg, result.get("places") or [])
                if not pair:
                    reference_status = "ENDPOINT_IDENTITY_REQUIRED"
                elif geometry_matches_endpoints(geometry, *pair):
                    references, reference_status = _route_references(geometry, pair, catalog)
                    corridor_status = "NEEDS_REVIEWED_ADMIN_CROSSINGS"
                    if route_evidence is not None:
                        review = _route_review_projection(route_evidence(geometry, *pair, travel_date=day.get("date")))
                        if review.get("crossings"):
                            corridor_status = "VERIFIED_ADMIN_CROSSINGS"
            elif eligible:
                reference_status = "REFERENCE_BUDGET_EXCEEDED"
            routes.append({"origin": a, "destination": b, "mode": leg.get("mode_label"),
                           "endpoint_topics": endpoints, "route_references": references,
                           "reference_status": reference_status, "corridor_status": corridor_status,
                           **({"route_evidence": review} if review else {})})
        corridor_note = "Nội dung điểm đầu và cuối không đại diện cho toàn tuyến."
        if any(r["corridor_status"] == "VERIFIED_ADMIN_CROSSINGS" for r in routes):
            corridor_note += " Địa giới đã đối chiếu chỉ áp dụng cho chặng có ghi nguồn."
        if any(r["corridor_status"] != "VERIFIED_ADMIN_CROSSINGS" for r in routes):
            corridor_note += " Cần xác minh thêm các chặng chưa có địa giới đã đối chiếu."
        day["guide_briefing"] = {"sites": sites, "routes": routes,
                                 "handoff": _day_handoff(result, day, sites, routes),
                                 "note": "Tư liệu biên tập để chuẩn bị bài nói; chưa phải bài thuyết minh đã kiểm chứng độc lập.",
                                 "corridor_note": corridor_note}
    return result
