        if name:
            place_names.append(name)
    c=db(); c.execute("INSERT INTO knowledge_update_jobs(question,place,domain,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
        (q, " – ".join(place_names), str((result or {}).get("intent") or "GENERAL_QA"), "PENDING", now(), now())); c.commit(); c.close()


def _load_journey_context_for_user(user, journey_id):
    """Load one persisted Journey as the explicit conversation anchor."""
    try:
        if not user or not journey_id:
            return None
        jid=int(str(journey_id))
        c=db()
        row=c.execute(
            "SELECT id,title,itinerary,result_json,created_at FROM journeys WHERE id=? AND user_id=?",
            (jid, user["id"]),
        ).fetchone()
        c.close()
        if not row:
            return None
        payload=json.loads(row["result_json"] or "{}")
        if not isinstance(payload, dict):
            return None
        payload["conversation_anchor_id"]=int(row["id"])
        payload["title"]=payload.get("title") or row["title"]
        payload["itinerary"]=payload.get("itinerary") or row["itinerary"]
        return payload
    except Exception:
        return None


def _ai_query_analyze(query, conversation_anchor_id=None):
    """Unified Hành Trình Thông Minh adapter with explicit conversation continuity.

    The conversation layer first identifies intent/place and predicts useful
    follow-up questions. Journey Intelligence is then used when live weather,
    risk, route or itinerary context is needed. Curated knowledge is used for
    destination/history/culture/food/script questions.
    """
    q = " ".join((query or "").strip().split())
    if not q:
        return None, "Hãy nhập địa điểm, câu hỏi hoặc lịch trình."

    intents = conversation_engine.detect_intents(q)
    places = conversation_engine.resolve_places(q)
    # Central nervous system gate: every user query is first interpreted and
    # routed through the 2.4 orchestrator before specialist paths execute.
    # This is intentionally planning-only here; live collection remains owned
    # by the specialist engines so existing latency/UI contracts stay intact.
    try:
        cns_entities = []
        for p in places:
            cns_entities.append({"entity": p.get("name"), "name": p.get("name"),
                                 "entity_type": p.get("entity_type") or p.get("type"),
                                 "question": q})
        cns = hdvia21_orchestrator.plan_user_query(q, cns_entities)
    except Exception as exc:
        cns = {"version": "2.4.0", "query": q, "stage": "CNS_DEGRADED",
               "mandatory": False, "error": type(exc).__name__}
    start_date = None
    for _pat in (r"(?:khởi hành|khoi hanh|bắt đầu|bat dau|ngày đi|ngay di)\s*(?:ngày)?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4})",
                  r"(?:từ|tu)\s*(\d{4}-\d{1,2}-\d{1,2})"):
        _m = re.search(_pat, q, re.I)
        if _m:
            start_date = _m.group(1)
            break
    weather_intent = "WEATHER" in intents or "CURRENT_STATUS" in intents
    def _attach_cns(payload):
        if isinstance(payload, dict):
            payload["central_nervous_system"] = cns
        return payload
    journey_like = any(x in intents for x in ("ITINERARY", "ROUTE", "RISK", "PLAN_B"))
    mutation_like = bool(re.search(r"\b(?:thêm|them|bỏ|bo|xóa|xoa|chuyển|chuyen|đổi|doi|sang|qua)\b", q.lower())) and bool(re.search(r"\bngày\s*\d+\b", q.lower()))

    # Journey Memory: when a follow-up omits the place name (e.g.
    # "Ngày 2 mưa thì làm sao?"), reuse the latest saved journey as context.
    remembered_journey = None
    active_anchor = None
    try:
        u = current_user()
        if u:
            active_anchor = _load_journey_context_for_user(u, conversation_anchor_id)
            if active_anchor:
                remembered_journey = active_anchor
            elif not places and (weather_intent or journey_like):
                remembered_journey = _load_latest_journey_for_user(u)
    except Exception:
        remembered_journey = None

    # An explicit anchor wins over heuristic "latest journey" recovery.
    # This prevents two browser tabs/tours from borrowing each other's context.
    anchored_followup = bool(active_anchor)

    if anchored_followup and active_anchor and not mutation_like:
        # A clicked suggestion continues the exact Journey currently on screen.
        # Refresh the anchored itinerary first so live weather/route/risk context
        # survives the turn instead of being replaced by a one-place answer.
        anchor_title = active_anchor.get("title") or "Hành Trình Thông Minh"
        anchor_itinerary = active_anchor.get("itinerary") or ""
        refreshed, refresh_error = _safe_journey_analyze(anchor_title, anchor_itinerary)
        context = refreshed or active_anchor
        answer = conversation_engine.answer(q, journey=context)
        result = _merge_conversation_result(context, answer)
        result["query"] = q
        result["title"] = anchor_title
        result["conversation_anchor_id"] = active_anchor.get("conversation_anchor_id")
        result["destination_context"] = _destination_context_for_places(result.get("places") or places)
        result["unified_intelligence"] = build_unified_view(result, q)
        return _attach_cns(result), refresh_error

    if weather_intent and places:
        # Weather is a multi-destination request when the user names several places.
        # Preserve every resolved place instead of silently collapsing to places[0].