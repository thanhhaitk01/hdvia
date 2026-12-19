"""Allowlisted presentation model for the existing conversation API."""

from knowledge_claims import public_source_url

INTENT_KINDS = {
    "GUIDE_SCRIPT": "GUIDE_SCRIPT",
    "ITINERARY": "JOURNEY_WORKSPACE",
    "WEATHER": "WEATHER",
    "ROUTE": "ROUTE",
    "TRANSPORT": "TRANSPORT",
    "RISK": "RISK",
    "PLAN_B": "PLAN_B",
    "DESTINATION": "DESTINATION_PROFILE",
    "HISTORY": "HISTORY",
    "CULTURE": "CULTURE",
    "FOOD": "FOOD_PROFILE",
    "FESTIVAL": "EVENT_PROFILE",
    "CURRENT_EVENTS": "EVENT_PROFILE",
    "SERVICE": "SERVICE",
    "CURRENT_STATUS": "SERVICE",
    "ACCOMMODATION": "SERVICE",
    "PRICE": "SERVICE",
    "OPENING_HOURS": "SERVICE",
    "ACCESSIBILITY": "SERVICE",
}
SUBJECT_KINDS = {
    "PERSON": "PERSON_PROFILE",
    "FOOD": "FOOD_PROFILE",
    "EVENT": "EVENT_PROFILE",
    "PROVINCE": "DESTINATION_PROFILE",
    "COMMUNE": "DESTINATION_PROFILE",
    "DESTINATION": "DESTINATION_PROFILE",
    "PLACE": "DESTINATION_PROFILE",
}
COVERAGE_STATES = {
    "AVAILABLE": "VERIFIED",
    "PARTIAL": "PARTIAL",
    "REFERENCE": "REFERENCE",
    "MISSING": "MISSING",
    "CONFLICT": "CONFLICT",
    "PARTIAL_CONFLICT": "CONFLICT",
}
RESULT_STATES = frozenset({
    "VERIFIED", "PARTIAL", "REFERENCE", "ESTIMATE", "FORECAST", "STALE", "EXPIRED",
})
TOOLS = {
    "WEATHER": "weather",
    "ROUTE": "route",
    "TRANSPORT": "traffic",
    "RISK": "risk",
    "PLAN_B": "plan_b",
    "SERVICE": "services",
}


def adaptive_content(result, workspace, *, archived=False):
    cognition = result.get("cognition") or {}
    coverage = [row for row in cognition.get("coverage") or [] if isinstance(row, dict)]
    action = cognition.get("action")
    intents = result.get("intents") or []
    intent = result.get("intent")
    state = result.get("data_status")
    subjects = []
    subject_refs = {}
    for row in result.get("subjects") or result.get("places") or []:
        if not isinstance(row, dict):
            continue
        label, subject_type = row.get("name") or row.get("subject"), row.get("entity_type") or row.get("type")
        if isinstance(label, str) and label and isinstance(subject_type, str):
            subject_refs[row.get("entity_id")] = len(subjects)
            subjects.append({"label": label, "type": subject_type})
    by_subject = SUBJECT_KINDS.get(subjects[0]["type"]) if subjects else None
    facets = {row.get("topic_id") for row in coverage}
    kind = INTENT_KINDS.get(intent)
    if result.get("pending_clarification"):
        kind = "CLARIFICATION"
    elif action == "COMPARE":
        kind = "COMPARISON"
    elif action in {"EXPLAIN", "RELATION"}:
        kind = "EXPLANATION"
    elif kind == "FOOD_PROFILE" and {"topic:26/food_preparation", "topic:26/origin"}.intersection(facets):
        kind = "FOOD_PREPARATION" if "topic:26/food_preparation" in facets else "FOOD_HISTORY"
    kind = kind or by_subject or "EXPLANATION"
    data_state = "ARCHIVED" if archived else state if state in RESULT_STATES else "MISSING"

    sources = []
    evidence_by_scope = {}
    for row in result.get("knowledge_evidence") or []:
        if (not isinstance(row, dict) or archived or state not in {"VERIFIED", "PARTIAL"}
                or row.get("status") != "VERIFIED"):
            continue
        refs = []
        for url in row.get("source_urls") or []:
            if not public_source_url(url):
                continue
            source = {"url": url}
            if source not in sources:
                sources.append(source)
            refs.append(sources.index(source))
        if refs and isinstance(row.get("fact"), str):
            evidence_by_scope.setdefault((row.get("entity_id"), row.get("claim_key")), []).append({
                "text": row["fact"], "source_refs": list(dict.fromkeys(refs)),
            })

    sections = []
    for row in coverage:
        if not isinstance(row.get("label"), str):
            continue
        section = {"key": f"facet-{len(sections)}", "kind": "FACTS",
                   "title": row["label"], "state": "ARCHIVED" if archived else
                   COVERAGE_STATES.get(row.get("status"), "MISSING")}
        subject_ref = subject_refs.get(row.get("entity_id"))
        if subject_ref is not None:
            section["subject_ref"] = subject_ref
        facts = evidence_by_scope.get((row.get("entity_id"), row.get("topic_id")), [])
        if facts:
            section["facts"] = facts
        elif section["state"] == "VERIFIED":
            section["state"] = "MISSING"
        sections.append(section)

    guide = cognition.get("guide_quality") or {}
    if kind == "GUIDE_SCRIPT":
        script = {"key": "narration", "kind": "GUIDE_SCRIPT", "state": "MISSING"}
        if not archived and guide.get("synthesis_state") == "CONTROLLED_NARRATIVE" and guide.get("narrative"):
            script.update(state="DRAFT", paragraphs=guide["narrative"],
                          notes=guide.get("quick_notes", []))
        sections.insert(0, script)

    tool_kinds = dict.fromkeys([kind, *(INTENT_KINDS.get(item) for item in intents)])
    for tool_kind in tool_kinds:
        if tool_kind not in TOOLS:
            continue
        tool_state = data_state if tool_kind == kind else "MISSING"
        if tool_kind == "WEATHER" and workspace.get("weather") and not archived:
            tool_state = "FORECAST"
        sections.append({"key": TOOLS[tool_kind], "kind": tool_kind, "state": tool_state})

    scope = {}
    if action in {"LOOKUP", "GUIDE_SCRIPT", "COMPARE", "RELATION", "EXPLAIN"}:
        scope["action"] = action
    if isinstance(cognition.get("requested_year"), (str, int)):
        scope["year"] = cognition["requested_year"]
    if isinstance(result.get("start_date"), str):
        scope["date"] = result["start_date"]
    return {"schema_version": 1, "kind": kind, "subjects": subjects, "scope": scope,
            "state": data_state, "sections": sections, "sources": sources}
