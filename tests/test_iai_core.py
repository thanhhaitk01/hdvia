from unittest.mock import patch
from intelligence_orchestrator import IntelligenceOrchestrator, request_route, intent_review_roles


def test_iai_keeps_canonical_process_ownership():
    from iai_core import REGIONS, LAYERS, inventory
    from hdvia_process_registry import PROCESS_IDS, PROCESS_OWNER, ROUTES
    assert len(LAYERS) == 7 and len(REGIONS) == 6
    assert len({c for caps in REGIONS.values() for c in caps}) == 36
    rows = inventory()
    assert tuple(rows) == PROCESS_IDS
    for key, row in rows.items():
        assert row["owner"] == PROCESS_OWNER[key]
        assert row["route"] == ROUTES[key][0]
        assert row["regions"] or 11 <= int(key) <= 17
    assert rows["27"]["route"] == rows["28"]["route"] == "PLAN_ONLY"


def test_single_pass_route_and_independent_review(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    with patch("intelligence_orchestrator.request_route", wraps=request_route) as route, \
         patch("intelligence_orchestrator.intent_review_roles", wraps=intent_review_roles) as roles:
        plan = orch.begin_user_request("Tuyến qua chùa nếu trời mưa", [],
            primary_intent="ITINERARY", intents=iter(["RELIGION", "WEATHER", "ROUTE", "ROUTE"]),
            creates_itinerary=True)
        assert route.call_count == roles.call_count == 1
        assert plan["request_route"]["creates_itinerary"]
        assert plan["request_route"]["journey_like"]
    info = plan["iai"]
    assert {"religion","weather","routing","journeys","risk_alternatives"} <= set(info["capabilities"])
    assert info["requires_fresh_evidence"] and not info["dispatch_authorized"]
    assert info["review_processes"].count("09") == 1
    assert not {"27","28"}.intersection(info["review_processes"])
    assert "chùa" not in str(info)
    assert not orch.memory.data["tasks"]


def test_request_review_preserves_subject_and_operational_scope(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    for q in ("Tín ngưỡng ở Hội An", "tin nguong tho Mau", "Local folk beliefs"):
        cns = orch.begin_user_request(q, [], primary_intent="RELIGION", intents=[])
        assert {"beliefs","religion"} <= set(cns["iai"]["capabilities"])
        assert not cns["iai"]["requires_fresh_evidence"]
        assert cns["request_route"]["stable_fast_path"]
    with patch.object(orch, "plan_user_query", side_effect=ValueError):
        plan = orch.begin_user_request("tour cũ", [], primary_intent="ITINERARY",
                                       intents=[], creates_itinerary=False)
    assert plan["stage"] == "CNS_DEGRADED"
    assert not plan["request_route"]["journey_like"]
    assert not plan["iai"]["dispatch_authorized"]
