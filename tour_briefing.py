"""Read-only briefing projection for supplied tours; never infer corridor crossings."""
import unicodedata


def _key(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).casefold().split())


def attach_tour_briefing(result, curated_by_name):
    ops = result.get("operations") or {}
    if ops.get("kind") != "SUPPLIED_TOUR":
        return result
    catalog = {}
    for card in curated_by_name.values():
        if isinstance(card, dict) and card.get("name"):
            catalog.setdefault(_key(card["name"]), []).append(card)
    # A journey with unresolved entity ambiguity must not promote name-only facts.
    ambiguous = bool(result.get("pending_clarification"))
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
            routes.append({"origin": a, "destination": b, "mode": leg.get("mode_label"),
                           "endpoint_topics": endpoints,
                           "corridor_status": ("NEEDS_REVIEWED_ADMIN_CROSSINGS"
                                               if leg.get("route_geometry_status") in {"OSRM_LIVE_GEOMETRY", "OSRM_CACHE_GEOMETRY"}
                                               and not ambiguous and not leg.get("choice")
                                               else "NEEDS_ROUTE_GEOMETRY_AND_ADMIN_CROSSINGS")})
        day["guide_briefing"] = {"sites": sites, "routes": routes,
                                 "note": "Tư liệu biên tập để chuẩn bị bài nói; chưa phải bài thuyết minh đã kiểm chứng độc lập.",
                                 "corridor_note": "Chưa có danh sách xã/phường đi qua được xác minh theo từng chặng; nội dung đầu/cuối không đại diện cho toàn tuyến."}
    return result
