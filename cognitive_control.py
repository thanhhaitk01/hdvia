"""HDVIA cognitive control: bounded planning and evidence-coverage review.

A model may propose a plan, never a fact or a permission. The optional preview
review sends only allowlisted metadata. No query persistence or knowledge promotion.
Coverage is NOT truth.
"""
from __future__ import annotations
import json
import re
import math
import os
from cognitive_evidence_bridge import typed_review, guide_evidence_scope_traceable
from deep_intelligence_review import PARENT_DIMENSION, mapped_typed_coverage, quality_review

VERSION = "1.4"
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
    # A domain is recognized even when there is no trusted evidence for it.
    # Do not use truthy generic service/media fields as verified coverage.
    "tourist_profile": (), "shopping": (), "sustainability": (),
    "accommodation": (), "accessibility": (), "entry": (), "service": (),
    "tourism_management": (), "transport": (), "relationships": (), "media": (),
    "current_events": (), "general_qa": (), "knowledge_gap": (), "sovereignty": (),
}
ALIASES = {"guide_script": "script", "current_status": "current",
           "tourism": "destination",
           "plan_b": "plan_b", "food": "food"}
UNTRUSTED = {"UNKNOWN", "CANDIDATE", "UNVERIFIED", "CANDIDATE_REVIEW",
             "DISCOVERY", "NOT_CONFIGURED", "PARTIAL", "REFERENCE", "ESTIMATE",
             "CONFLICT", "STALE", "ERROR", "UNAVAILABLE"}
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

# Bounded first Cognitive Core upgrade: scenario decomposition, not a model
# or a new fact source. Never reinterpret a condition as a verified fact.
_SCENARIO_DIMENSIONS = {
    "weather": ("thời tiết", "trời mưa", "nếu mưa", "mưa lớn", "trời bão"),
    "accessibility": ("khách lớn tuổi", "khách cao tuổi", "người cao tuổi", "xe lăn",
                      "hạn chế đi lại", "khó đi bộ"),
    "food": ("ăn chay", "suất chay", "dị ứng thực phẩm", "chế độ ăn"),
    "opening_hours": ("đóng cửa", "tạm đóng", "ngừng hoạt động", "giờ mở cửa"),
    "price": ("ngân sách", "chi phí tối đa", "giới hạn chi phí"),
    "transport": ("đổi xe", "đổi phương tiện", "hủy chuyến", "trễ chuyến"),
    "accommodation": ("đổi khách sạn", "hết phòng", "chưa có phòng"),
}
_SCENARIO_ACTIONS = ("điều chỉnh", "thay đổi", "phương án", "tối ưu", "lập lịch",
                     "lập tour", "lên lịch", "sắp xếp", "đổi lịch", "xử lý")
_OPERATION_ORDER = ("weather", "risk", "opening_hours", "accessibility", "transport",
                    "distance", "route", "food", "accommodation", "price",
                    "itinerary", "plan_b")


def _contains_phrase(text, phrase):
    # Shared accent-aware token matching, never substring-based intent.
    from answer_focus import request_phrase
    return request_phrase(text, phrase)


def scenario_requirements(query, requested):
    """Identify explicit scenario cues for review, not definitive semantics.

    Only journey/decision requests enter this lane. Phrases may be
    hypothetical or negated; the resulting tags are requirements to check,
    not assertions, bookings or changes to the supplied program.
    """
    import unicodedata
    q = " ".join(unicodedata.normalize("NFC", str(query or "")[:8192]).casefold().split())
    if not q or not set(requested).intersection({"itinerary", "route", "plan_b", "risk"}):
        return []
    if not any(_contains_phrase(q, phrase) for phrase in _SCENARIO_ACTIONS):
        return []
    return [dim for dim, phrases in _SCENARIO_DIMENSIONS.items()
            if any(_contains_phrase(q, phrase) for phrase in phrases)]


def problem_structure(baseline, audit):
    """Decompose review into bounded evidence tasks and a decision boundary.

    No tool calls, side effects, factual claims or permission changes.
    The specialist answer remains authoritative only within its existing
    evidence contract; this is a review plan, not an executed solution.
    """
    required = _unique(baseline.get("scenario_requirements", []))
    requested = _unique(audit.get("requested", []) + required)
    missing = set(audit.get("coverage_unknown", []))
    confirmed_coverage = set(audit.get("coverage_present", []))
    pending = missing | (set(required) - confirmed_coverage)
    order = [d for d in _OPERATION_ORDER if d in pending]
    order += [d for d in requested if d in pending and d not in order]
    if audit.get("identity_scope_unresolved"):
        # Keep coverage gaps visible, but only plan after clarification.
        order = []
    scenario = bool(required) or len(requested) > 1
    blocked = bool(pending or audit.get("identity_scope_unresolved") or audit.get("explicit_gap") or audit.get("answer_empty")
                   or audit.get("missing_subject_count") or audit.get("unmapped_intent_count")
                   or audit.get("status") != "COVERAGE_PRESENT")
    editorial_only = set(audit.get("editorial_only_dimensions", []))
    return {"strategy": "DECOMPOSE_AND_COMPARE" if scenario else "DIRECT_EVIDENCE_REVIEW",
            "scenario_requirements": required,
            "review_order": order,
            "tasks": [{"dimension": d, "state": ("EDITORIAL_REVIEW_REQUIRED"
                       if d in editorial_only else "EVIDENCE_REVIEW_REQUIRED")}
                      for d in order],
            "decision_state": "HOLD_FOR_EVIDENCE_REVIEW" if blocked else "NORMAL_VALIDATION",
            "solution_executed": False, "verified_truth": False,
            "execution_authorized": False, "publication_authorized": False}


def plan(query, primary, intents, places):
    """Plan from the existing recognizer without inventing subjects."""
    q = str(query or "")
    subject_scopes=list(dict.fromkeys(
        (str(p.get("name") or "").strip()[:160],
         p["entity_id"] if isinstance(p.get("entity_id"),str) and p["entity_id"].strip() else None)
        for p in _rows(places) if isinstance(p,dict) and str(p.get("name") or "").strip()))[:32]
    subjects = _unique(name for name,_ in subject_scopes)
    raw_intents = [primary] + _rows(intents)
    requested = _unique(_dimension(i) for i in raw_intents)
    scenario = scenario_requirements(q, requested)
    requested = _unique(requested + scenario)
    unmapped = len({str(i).strip().casefold() for i in raw_intents if str(i or "").strip() and not _dimension(i)})
    # Reuse the itinerary grammar: calendar dates are not ordinal days.
    from journey_operations import ORDINAL_DAY_NUMBER
    days = sorted({int(v) for v in re.findall(r"(?<!\w)(?:ngày|ngay|day)[ \t]+" + ORDINAL_DAY_NUMBER, q, re.I)})
    from answer_focus import operational_focus
    return {"version": VERSION, "primary": _dimension(primary),
            "requested": requested, "subjects": subjects, "subject_scopes": subject_scopes, "day_refs": days,
            "requested_focuses": operational_focus(q, str(primary or "").upper(), places=places),
            "scenario_requirements": scenario,
            "unmapped_intent_count": unmapped,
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

def _numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

def _day_row(rows, number):
    matches = [row for row in _rows(rows) if isinstance(row, dict)
               and type(row.get("day")) is int and row["day"] == number]
    return matches[0] if len(matches) == 1 else None


def _scoped_operational_coverage(dim, result, baseline):
    """Check explicit tour days; never infer a date from forecast position."""
    from datetime import date
    refs = baseline["day_refs"]
    subjects = set(baseline.get("subjects") or [])
    days = result.get("days")
    operations = _dict(result.get("operations"))
    weather = _dict(result.get("weather"))
    covered = set()
    for number in refs:
        row = _day_row(days, number)
        if row is None:
            return False
        if dim == "itinerary":
            continue
        names = {n for n in _rows(row.get("places")) if isinstance(n, str) and n.strip()}
        if not names:
            return False
        covered.update(names)
        if dim in {"route", "distance"}:
            distance = row.get("distance_km")
            if (not _numeric(distance) or distance < 0
                    or row.get("routing_confidence") not in {"LIVE", "ESTIMATE"}
                    or row.get("interday_transfer_unknown")):
                return False
        elif dim == "weather":
            op = _day_row(operations.get("days"), number)
            target = row.get("date") or (op or {}).get("date")
            if row.get("date") and (op or {}).get("date") and row["date"] != op["date"]:
                return False
            try:
                if not isinstance(target, str) or date.fromisoformat(target).isoformat() != target:
                    return False
            except ValueError:
                return False
            for name in names:
                matches = [f for f in _rows(weather.get(name)) if isinstance(f, dict)
                           and f.get("date") == target]
                if len(matches) != 1 or not any(_numeric(matches[0].get(k))
                                               for k in ("rain", "wind", "tmin", "tmax")):
                    return False
    return dim == "itinerary" or subjects.issubset(covered)


def _operational_coverage(dim, result, baseline):
    if baseline.get("day_refs") and dim in {"weather", "route", "distance", "itinerary"}:
        return _scoped_operational_coverage(dim, result, baseline)
    if dim == "weather":
        weather = _dict(result.get("weather"))
        names = baseline.get("subjects") or list(weather)
        return bool(names) and all(
            any(isinstance(row, dict) and any(_numeric(row.get(k)) for k in ("rain", "wind", "tmin", "tmax"))
                for row in _rows(weather.get(name))) for name in names)
    if dim in {"route", "distance"}:
        days = _rows(result.get("days"))
        return bool(days) and all(isinstance(row, dict) and _numeric(row.get("distance_km"))
                                  and row["distance_km"]>=0
                                  and row.get("routing_confidence") in {"LIVE", "ESTIMATE"}
                                  and not row.get("interday_transfer_unknown")
                                  for row in days)
    return any(bool(result.get(key)) for key in DIMENSIONS.get(dim, ()))

def review(baseline, result):
    """Inspect actual specialist output. Missing support is never called false."""
    result = _dict(result)
    contract = _dict(result.get("query_contract"))
    contract_intents = _rows(contract.get("requested_dimensions"))
    requested = _unique(baseline.get("requested", []) +
                        [_dimension(x) for x in contract_intents])
    unmapped = baseline.get("unmapped_intent_count", 0) + len({str(x).strip().casefold() for x in contract_intents if str(x or "").strip() and not _dimension(x)})
    evidence = _rows(result.get("knowledge_evidence"))
    supported = {}
    known = set(baseline.get("subjects", []))
    scopes=baseline.get("subject_scopes") or [(name,None) for name in known]
    for row in evidence:
        if not isinstance(row, dict) or row.get("background_only") or row.get("regional_context_only"):
            continue
        # Explicit VERIFIED status and a source are required for this audit.
        if (str(row.get("status") or "").upper() == "VERIFIED"
                and str(row.get("source") or "").strip().upper() not in {"", "UNKNOWN", "UNVERIFIED", "NONE"}
                and isinstance(row.get("fact"), str) and row["fact"].strip() and not _has_gap(row["fact"])):
            dim = _dimension(row.get("claim_key") or row.get("domain"))
            if dim:
                subject = str(row.get("subject") or "").strip()
                if not scopes:
                    supported.setdefault(dim,set()).add((subject,None))
                for name,eid in scopes:
                    if subject==name and (eid is None or row.get("entity_id")==eid):
                        supported.setdefault(dim,set()).add((name,eid))
    present, missing = [], []
    for dim in requested:
        evidence_present = dim in supported and (not scopes or set(scopes).issubset(supported[dim]))
        # Unscoped legacy claims cannot satisfy an explicit operational day.
        if baseline.get("day_refs") and dim in {"weather", "route", "distance", "itinerary"}:
            evidence_present = False
        found = evidence_present or _operational_coverage(dim, result, baseline)
        (present if found else missing).append(dim)
    actual = [(str(p.get("name") or "").strip(),p.get("entity_id"))
              for p in _rows(result.get("places")) + _rows(result.get("subjects")) if isinstance(p,dict)]
    missing_subjects=sum(not any(name==aname and (eid is None or eid==aid)
                                for aname,aid in actual) for name,eid in scopes)
    status = str(result.get("data_status") or "").upper()
    expected_focuses = baseline.get("requested_focuses", [])
    actual_focuses = contract.get("requested_focuses")
    focus_mismatch = bool(expected_focuses and isinstance(actual_focuses, list)
                          and expected_focuses != actual_focuses)
    # A same-name place and province can both be in the catalog. Until the
    # user disambiguates, a successful ID lookup is not proof of intent.
    unresolved = _dict(result.get("scope_resolution")).get("state") == "UNRESOLVED_IDENTITY"
    explicit_gap = (unresolved or focus_mismatch or status in UNTRUSTED or _has_gap(result.get("answer"))
                    or result.get("scope_incomplete") is True
                    or bool(result.get("answer_scope_gaps"))
                    or _dict(result.get("cognition")).get("complete") is False)
    answer_empty = not str(result.get("answer") or "").strip()
    # A populated weather object or route alone is not proof of freshness/accuracy.
    needs_review = bool(missing or missing_subjects or unmapped or not requested or explicit_gap or answer_empty)
    return {"version": VERSION, "status": "NEEDS_REVIEW" if needs_review else "COVERAGE_PRESENT",
            "requested": requested, "coverage_present": present, "coverage_unknown": missing,
            "missing_subject_count": missing_subjects, "unmapped_intent_count": unmapped,
            "explicit_gap": explicit_gap,
            "reported_data_conflict": status == "CONFLICT",
            "identity_scope_unresolved": unresolved,
            "requested_focuses": expected_focuses,
            "focus_mismatch": focus_mismatch,
            "answer_empty": answer_empty, "verified_truth": False,
            "next_action": "RESOLVE_SCOPE" if unresolved else
                           "CHECK_MISSING_EVIDENCE" if needs_review else "NORMAL_VALIDATION",
            "provider_calls": 0}

def model_review(gateway, audit):
    """Optional shadow review, never sends raw queries, names, or evidence text.

    Preview only, explicit budget approval and provider required. The output
    is advisory metadata, not a new source, executable plan or user answer.
    """
    if (os.environ.get("VERCEL_ENV") != "preview"
            or os.environ.get("HDVIA_COGNITIVE_PREVIEW") != "1"
            or os.environ.get("HDVIA_COGNITIVE_BUDGET_APPROVED") != "1"):
        return {"status": "DISABLED", "provider_calls": 0}
    provider = os.environ.get("HDVIA_COGNITIVE_PROVIDER", "").strip()
    if not provider or gateway is None:
        return {"status": "NOT_CONFIGURED", "provider_calls": 0}
    allowed = _unique(_dimension(d) for d in audit.get("coverage_unknown", []))
    if not allowed or audit.get("identity_scope_unresolved"):
        return {"status": "NOT_NEEDED", "provider_calls": 0}
    # Never include user input, entity names, account information, or factual text.
    prompt = json.dumps({"missing_dimensions": allowed,
                         "missing_subject_count": min(32, max(0, int(audit.get("missing_subject_count", 0)))),
                         "explicit_gap": bool(audit.get("explicit_gap"))},
                        ensure_ascii=False)
    try:
        response = gateway.ask_cognitive(prompt, provider=provider,
            system='Prioritize the missing tourism evidence dimensions. Return JSON only: {"order": ["dimension"], "clarify": false}. Order must contain each missing dimension exactly once. No facts, names or additional keys.')
    except Exception:
        return {"status": "UNAVAILABLE", "provider_calls": 1}
    if not isinstance(response, dict):
        return {"status": "UNAVAILABLE", "provider_calls": 1}
    calls = int(bool(response.get("attempted")))
    if not response.get("ok"):
        return {"status": "UNAVAILABLE", "provider_calls": calls}
    proposal = validate_model_plan(response.get("text"), {"requested": allowed})
    if proposal is None:
        return {"status": "REJECTED", "provider_calls": calls}
    return {"status": "ADVISORY_ONLY", "provider_calls": calls,
            "review_order": proposal["order"], "clarify": proposal["clarify"]}


def reconcile_model_review(structure, advisory):
    """Combine symbolic and model review plans without delegating authority.

    Operational dependencies retain the deterministic order. An accepted
    model proposal may only reorder the independent remaining review tasks.
    It cannot remove tasks, alter evidence, or authorize action.
    """
    order = structure["review_order"]
    if advisory.get("status") != "ADVISORY_ONLY":
        return {**structure, "planning_mode": "SYMBOLIC_ONLY"}
    proposal = validate_model_plan({"order": advisory.get("review_order"),
                                    "clarify": advisory.get("clarify")},
                                   {"requested": order})
    if proposal is None:
        return {**structure, "planning_mode": "SYMBOLIC_FALLBACK"}
    fixed = [d for d in order if d in _OPERATION_ORDER]
    flexible = [d for d in proposal["order"] if d not in fixed]
    combined = fixed + flexible
    tasks = {task["dimension"]: task for task in structure["tasks"]}
    return {**structure, "review_order": combined,
            "tasks": [tasks[d] for d in combined],
            "planning_mode": "BOUNDED_HYBRID_REVIEW",
            "model_clarification_suggested": proposal["clarify"],
            "operational_order_preserved": True,
            "execution_authorized": False, "publication_authorized": False}


def metacognitive_state(audit):
    """Distinguish demonstrated coverage, ambiguity and unknown knowledge.

    This is a decision-support receipt, not a truth score or a permission
    to research, publish or rewrite the answer. No private query is copied.
    """
    missing = _unique(_dimension(v) for v in audit.get("coverage_unknown", []))
    conflicts = _dict(audit.get("typed_review")).get("conflict_count", 0)
    if conflicts or audit.get("reported_data_conflict"):
        state, action = "CONFLICT", "RECONCILE_EVIDENCE"
    elif (audit.get("identity_scope_unresolved") or audit.get("missing_subject_count")
          or audit.get("unmapped_intent_count") or audit.get("focus_mismatch")):
        state, action = "SCOPE_UNCERTAIN", "RESOLVE_SCOPE"
    elif audit.get("answer_empty") or not audit.get("requested"):
        state, action = "INSUFFICIENT_OBSERVATION", "CHECK_REQUEST_AND_OUTPUT"
    elif (missing and set(missing) <= set(audit.get("editorial_only_dimensions", []))
          and not audit.get("evidence_review_required_before_delivery")):
        state, action = "EDITORIAL_GAP", "REVIEW_GUIDE_DELIVERY"
    elif missing or audit.get("explicit_gap") or audit.get("status") != "COVERAGE_PRESENT":
        state, action = "EVIDENCE_GAP", "REVIEW_MISSING_EVIDENCE"
    else:
        state, action = "COVERAGE_PRESENT_UNVERIFIED", "INDEPENDENT_VALIDATION"
    return {"state": state, "recommended_action": action,
            "missing_dimensions": missing,
            "truth_verified": False, "execution_authorized": False,
            "publication_authorized": False}


def attach(cns, query, primary, intents, places, result, *, gateway=None, feedback=None):
    """Add audit metadata only, preserving existing response and UI contracts."""
    from time import monotonic_ns
    start = monotonic_ns()
    baseline = plan(query, primary, intents, places)
    audit = review(baseline, result)
    scope_done = monotonic_ns()
    audit["day_scope_requested"] = bool(baseline.get("day_refs"))
    typed = typed_review(result)
    if typed["status"] != "NOT_APPLICABLE":
        # Public response contains only aggregate diagnostic counts, never
        # learning records or raw user text. Candidates are not persisted here.
        audit["typed_review"] = {"status": typed["status"],
            "scope_count": len(typed["matrix"]),
            "traceable_count": sum(row["state"] == "TRACEABLE" for row in typed["matrix"]),
            "conflict_count": sum(row["state"] == "CONFLICT" for row in typed["matrix"]),
            "learning_candidate_count": len(typed["learning_candidates"]),
            "verified_truth": False}
        if typed["status"] == "NEEDS_REVIEW":
            audit["status"] = "NEEDS_REVIEW"
            audit["next_action"] = "CHECK_MISSING_EVIDENCE"
    # Exact typed scopes are stronger than legacy domain labels. Incorporate
    # only dimensions with a fully traceable matrix and matching subject IDs.
    for dim in mapped_typed_coverage(typed, result, audit["coverage_unknown"], baseline["subjects"],
                                     subject_scopes=baseline["subject_scopes"]):
        audit["coverage_unknown"].remove(dim)
        audit["coverage_present"].append(dim)
    # An exact requested facet with missing evidence overrides coarse legacy
    # coverage for the same dimension. A background paragraph cannot discharge
    # a customs/craft request merely because it has a valid culture label.
    # Preserve the requested dimensions; do not invent extra work from an
    # unrelated regional reference or a broad editorial overview.
    blocked = {PARENT_DIMENSION.get(row["topic_id"].split("/", 1)[0])
               for row in typed.get("matrix", []) if row["state"] != "TRACEABLE"}
    blocked.intersection_update(audit["requested"])
    if blocked:
        audit["coverage_present"] = [dim for dim in audit["coverage_present"] if dim not in blocked]
        audit["coverage_unknown"] = [dim for dim in audit["requested"]
                                     if dim in blocked or dim in audit["coverage_unknown"]]
        audit["status"] = "NEEDS_REVIEW"
        audit["next_action"] = "CHECK_MISSING_EVIDENCE"
    if (typed["status"] == "TRACEABLE_SCOPE" and not audit["coverage_unknown"]
            and not audit["missing_subject_count"] and not audit["unmapped_intent_count"]
            and not audit["explicit_gap"] and not audit["answer_empty"] and audit["requested"]):
        audit["status"] = "COVERAGE_PRESENT"
        audit["next_action"] = "NORMAL_VALIDATION"
    # Preserve pre-delivery evidence state: presentation review must not
    # disguise a source gap or create a false research requirement.
    audit["evidence_review_required_before_delivery"] = bool(
        audit["coverage_unknown"] or audit["explicit_gap"] or typed["status"] == "NEEDS_REVIEW")
    audit["editorial_only_dimensions"] = []
    # A guide may have complete input evidence while its delivery still needs
    # editorial review. Keep the answer and typed status unchanged. Only the
    # script dimension can be reclassified, and only if all other requested
    # dimensions and recognized subject identities are supported.
    guide_scope=guide_evidence_scope_traceable(result,typed)
    actual_ids={r["entity_id"] for r in typed.get("matrix",[])}
    recognized_ids={eid for _,eid in baseline["subject_scopes"] if eid}
    guide_only_review=bool(guide_scope and not audit["identity_scope_unresolved"] and "script" in audit["requested"]
        and set(audit["coverage_unknown"]) <= {"script"}
        and recognized_ids and recognized_ids==actual_ids
        and all(eid for _,eid in baseline["subject_scopes"])
        and not audit["missing_subject_count"] and not audit["unmapped_intent_count"]
        and not audit["focus_mismatch"] and not audit["answer_empty"]
        and not _has_gap(result.get("answer")))
    audit["guide_evidence_scope_traceable"]=guide_scope
    if guide_only_review:
        audit["evidence_review_required_before_delivery"]=False
        audit["editorial_only_dimensions"].append("script")
        audit["coverage_present"]=[d for d in audit["coverage_present"] if d!="script"]
        audit["coverage_unknown"]=[d for d in audit["requested"]
                                   if d=="script" or d in audit["coverage_unknown"]]
        audit["status"]="NEEDS_REVIEW"
        audit["next_action"]="CHECK_GUIDE_DELIVERY"
        audit["explicit_gap"]=True
    from guide_structure import guide_delivery_review
    delivery = guide_delivery_review(query, audit["requested"], result)
    if delivery is not None:
        audit["guide_delivery"] = delivery
        if delivery["state"] == "DELIVERY_REVIEW_REQUIRED":
            # A structurally incomplete guide draft must never pass the
            # combined reasoning/evaluation handoff on coarse evidence alone.
            if ("script" in audit["coverage_present"] and not audit["evidence_review_required_before_delivery"]
                    and "script" not in audit["editorial_only_dimensions"]):
                audit["editorial_only_dimensions"].append("script")
            audit["coverage_present"] = [d for d in audit["coverage_present"] if d != "script"]
            audit["coverage_unknown"] = [d for d in audit["requested"]
                                         if d == "script" or d in audit["coverage_unknown"]]
            audit["status"] = "NEEDS_REVIEW"
            audit["next_action"] = "CHECK_GUIDE_DELIVERY"
            audit["explicit_gap"] = True
    if audit["identity_scope_unresolved"]:
        # A coverage or editing gap must not turn clarification into a
        # request for more evidence about either candidate.
        audit["next_action"] = "RESOLVE_SCOPE"
    evidence_done = monotonic_ns()
    audit["problem_structure"] = problem_structure(baseline, audit)
    audit["quality_review"] = quality_review(audit, typed, result)
    audit["metacognition"] = metacognitive_state(audit)
    review_done = monotonic_ns()
    advisory = model_review(gateway, audit)
    audit["model_review"] = advisory
    audit["problem_structure"] = reconcile_model_review(audit["problem_structure"], advisory)
    audit["provider_calls"] = advisory["provider_calls"]
    advisory_done = monotonic_ns()
    if feedback is not None:
        # A failed handoff must not erase the answer or its evaluation.
        try:
            audit["research_feedback"] = feedback(typed, audit, places)
        except Exception:
            audit["research_feedback"] = {"state":"HOLD_FEEDBACK_UNAVAILABLE",
                                          "execution_authorized":False,"publication_authorized":False}
    end = monotonic_ns()
    audit["local_stage_metrics"] = {"unit":"ms","scope":"LOCAL_REQUEST_ONLY",
        "stages":{key:(b-a)//1000000 for key,a,b in (
            ("scope_review",start,scope_done), ("evidence_review",scope_done,evidence_done),
            ("decision_review",evidence_done,review_done), ("advisory_review",review_done,advisory_done),
            ("research_feedback",advisory_done,end))},
        "external_export":False,"independent_monitor_verified":False}
    cns["cognitive_control"] = audit
    return cns

