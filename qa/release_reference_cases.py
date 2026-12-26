"""Fixed review cases independent of the 300 generated Self-QA questions."""
from collections import Counter
from dataclasses import dataclass
from unittest.mock import patch

from chat_context import contextualize, operational_followup
from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER

TOUR = """Ngày 1: Huế
08:30: Tập trung.
Ngày 2: Hội An
09:00: Tham quan.
Ngày 3: Đà Nẵng
10:00: Nghỉ ngơi."""

BRIDGE_SOURCE = "https://khamphadisan.com.vn/cau-ngoi-thanh-toan-doc-dao-kien-truc-thuong-gia-ha-kieu/"
FESTIVAL_SOURCE = "https://svhttdl.hue.gov.vn/tin-chuyen-trang-phong-trao/cac-le-hoi-van-hoa-tren-dia-ban-thanh-pho-hue.html"
COASTAL_SOURCE = "https://vietnam.travel/things-to-do/da-nang-itinerary/"


@dataclass(frozen=True)
class ReferenceCase:
    question: str
    intent: str
    terms: tuple[str, ...]
    names: tuple[str, ...] | None = None
    forbidden: tuple[str, ...] = ()
    source: str = ""
    context_question: str = ""
    unknown_data: bool = False


CASES = {
    "duplicate-son-tra": ReferenceCase(
        "Sơn Trà ở đâu vậy?", "GEOGRAPHY", ("nhiều cách hiểu", "bán đảo sơn trà"), ()),
    "cat-ba-location": ReferenceCase(
        "Quần đảo Cát Bà ở đâu?", "GEOGRAPHY", ("hải phòng",), ("Đảo Cát Bà",)),
    "destination-introduction": ReferenceCase(
        "Hãy giới thiệu Hội An", "DESTINATION", ("hội an",), ("Hội An",)),
    "hue-festival-culture": ReferenceCase(
        "Huế có những lễ hội địa phương nào tiêu biểu?", "FESTIVAL", ("huệ nam", "thai dương"),
        ("Huế",), source=FESTIVAL_SOURCE),
    "bridge-overview": ReferenceCase(
        "Cầu ngói Thanh Toàn có nét gì nổi bật?", "DESTINATION", ("cầu gỗ lợp ngói", "thượng gia"),
        ("Cầu ngói Thanh Toàn",), ("kinh thành",), BRIDGE_SOURCE),
    "bridge-locality-architecture": ReferenceCase(
        "Kiến trúc cầu ngói Thanh Toàn ở Huế đặc sắc thế nào?", "ARCHITECTURE", ("cầu gỗ lợp ngói",),
        ("Cầu ngói Thanh Toàn",), ("kinh thành",), BRIDGE_SOURCE),
    "coastal-community-evidence": ReferenceCase(
        "Có thể tìm hiểu cộng đồng dân cư ven biển nào ở Đà Nẵng?", "PEOPLE", ("làng chài", "cư dân ven biển"),
        ("Đà Nẵng",), source=COASTAL_SOURCE),
    "explicit-topic-switch": ReferenceCase(
        "Ẩm thực Đà Nẵng có món nào đặc trưng?", "FOOD", ("đà nẵng",),
        ("Đà Nẵng",), ("ninh bình",), context_question="Ninh Bình ở đâu?"),
    "implicit-followup": ReferenceCase(
        "Ẩm thực thì sao?", "FOOD", ("ninh bình", "cơm cháy"), ("Ninh Bình",),
        context_question="Ninh Bình ở đâu?"),
    "missing-opening-hours": ReferenceCase(
        "Nhà Trưng bày Bách Điểu Lam mở cửa lúc mấy giờ hôm nay?", "CURRENT_STATUS", ("chưa",), (),
        unknown_data=True),
}

TOUR_CASES = {
    "source-itinerary-order": TOUR,
    "itinerary-day-followup": "Ngày 2 đi đâu?",
}


def _observe_answer(result):
    evidence = []
    for row in result.get("knowledge_evidence") or []:
        if isinstance(row, dict):
            evidence.append({key: row.get(key) for key in
                             ("subject", "fact", "status", "source_urls", "valid_to")})
    answer = result.get("answer")
    return {
        "answer": answer[:1200] if isinstance(answer, str) else answer,
        "ok": result.get("ok", True),
        "intent": result.get("intent"),
        "data_status": result.get("data_status"),
        "names": [row["name"] for row in result.get("subjects") or result.get("places") or []],
        "evidence": evidence,
    }


def evaluate(case_id, observation):
    if not isinstance(observation, dict):
        return "INSUFFICIENT_DATA"
    if case_id == "source-itinerary-order":
        if not observation.get("days"):
            return "INSUFFICIENT_DATA"
        expected = [[1, ["Huế"]], [2, ["Hội An"]], [3, ["Đà Nẵng"]]]
        return ("PASS" if observation.get("source") == TOUR and observation["days"] == expected
                and observation.get("kind") == "SUPPLIED_TOUR" else "FACT_MISMATCH")
    answer = observation.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        return "INSUFFICIENT_DATA"
    lowered = answer.casefold()
    if case_id == "itinerary-day-followup":
        return ("PASS" if observation.get("intent") == "ITINERARY" and "ngày 2" in lowered
                and "hội an" in lowered and "09:00" in lowered
                and not any(name in lowered for name in ("huế", "đà nẵng", "10:00")) else "FACT_MISMATCH")

    case = CASES[case_id]
    if (observation.get("intent") != case.intent or
            (case.names is not None and observation.get("names") != list(case.names)) or
            any(term in lowered for term in case.forbidden)):
        return "FACT_MISMATCH"
    if not all(term in lowered for term in case.terms):
        return "INSUFFICIENT_DATA"
    evidence = observation.get("evidence")
    if not isinstance(evidence, list) or any(not isinstance(row, dict) for row in evidence):
        return "EVIDENCE_GAP"
    if case.unknown_data and (observation.get("data_status") != "UNKNOWN" or evidence):
        return "FACT_MISMATCH"
    if case.source and not any(
        row.get("status") == "VERIFIED" and not row.get("valid_to")
        and row.get("subject") in (case.names or ())
        and isinstance(row.get("source_urls"), list) and case.source in row["source_urls"]
        and all(term in str(row.get("fact") or "").casefold() for term in case.terms)
        for row in evidence
    ):
        return "EVIDENCE_GAP"
    return "PASS"


def reference_followup(question, prior):
    from knowledge_recognition import recognize

    context = {"subjects": prior["names"], "intent": prior["intent"]}
    resolution = recognize(question)
    explicit = bool(resolution.get("entities") or resolution.get("ambiguities")
                    or resolution.get("unresolved_specific"))
    effective, _, _ = contextualize(question, context, explicit)
    return effective


def run_independent_checks(engine):
    rows = []
    for case_id, case in CASES.items():
        effective = case.question
        receipt = {}
        if case.context_question:
            prior = engine.answer(case.context_question, allow_inline_research=False)
            prior_observed = _observe_answer(prior)
            effective = reference_followup(case.question, prior_observed)
            receipt = {"context_question": case.context_question, "context_observed": prior_observed,
                       "effective_question": effective}
        observed = _observe_answer(engine.answer(effective, allow_inline_research=False))
        rows.append({"case_id": case_id, "question": case.question,
                     "observed": observed, "status": evaluate(case_id, observed), **receipt})

    journey = JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: None)
    with patch.object(OPEN_API_ADAPTER, "route", return_value={"ok": False}):
        result = journey.analyze("Chương trình đối chứng", TOUR)
    operations = result.get("operations") or {}
    observations = {
        "source-itinerary-order": {
            "source": result.get("itinerary"),
            "days": [[day["day"], day["places"]] for day in operations.get("days", [])],
            "kind": operations.get("kind"),
            "ok": result.get("ok", True),
        },
        "itinerary-day-followup": operational_followup(TOUR_CASES["itinerary-day-followup"], result),
    }
    for case_id, question in TOUR_CASES.items():
        observed = observations[case_id]
        rows.append({"case_id": case_id, "question": question,
                     "observed": observed, "status": evaluate(case_id, observed)})
    return {"cases": rows, "outcomes": dict(Counter(row["status"] for row in rows))}


def independent_gate_failures(report):
    rows = report.get("cases") if isinstance(report, dict) else None
    expected = {**{key: case.question for key, case in CASES.items()}, **TOUR_CASES}
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return ["INDEPENDENT_SET_INVALID"]
    ids = [row.get("case_id") for row in rows]
    if (any(not isinstance(key, str) for key in ids)
            or len(ids) != len(expected) or set(ids) != set(expected)):
        return ["INDEPENDENT_SET_INVALID"]
    failures = []
    for row in rows:
        case_id = row["case_id"]
        observed_status = evaluate(case_id, row.get("observed"))
        if row.get("question") != expected[case_id] or row.get("status") != observed_status:
            failures.append(f"{case_id}:INVALID_INDEPENDENT_REPORT")
        elif observed_status != "PASS":
            failures.append(f"{case_id}:{observed_status}")
    return failures
