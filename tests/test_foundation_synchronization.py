from intelligence_orchestrator import IntelligenceOrchestrator, request_route
from vercel_process_routing import routing_report
from hdvia_evolution_control import extension_inventory
from hdvia_process_registry import owner_for, ABILITY_GROUPS

def test_shared_route_policy_preserves_stable_and_compound_paths(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    for primary, intents, stable, journey in [
        ("HISTORY", ["HISTORY"], True, False),
        ("HISTORY", ["HISTORY", "WEATHER"], False, False),
        ("ITINERARY", ["ITINERARY"], False, True),
        ("GENERAL_QA", [], False, False),
    ]:
        result = orch.plan_user_query("Điểm mẫu", primary_intent=primary, intents=intents)
        assert result["request_route"] == request_route(primary, intents)
        assert result["request_route"]["stable_fast_path"] is stable
        assert result["request_route"]["journey_like"] is journey

def test_health_is_not_inferred_from_instantiation(tmp_path):
    report = IntelligenceOrchestrator(tmp_path).health()
    assert report["runtime_verified"] is False
    assert set(report["brains"].values()) == {"NOT_OBSERVED"}

def test_groups_and_missing_tick_are_counted_without_acceptance():
    env = {"VERCEL_ENV":"production","HDVIA_NATIVE_CRON_ENABLED":"1","CRON_SECRET":"x"*32}
    report = routing_report(env, {"state":"NO_TICK_RECEIPT","latest":None})
    review = report["supervision"]
    ids = sum((review[k] for k in ("held_processes","partial_processes","unobserved_processes","plan_only_processes")), [])
    assert sorted(ids) == [f"{i:02}" for i in range(1,29)]
    assert not report["all_processes_running"]
    assert set(report["group_runtime_states"]) == set(ABILITY_GROUPS)
    for name, processes in ABILITY_GROUPS.items():
        assert sum(report["group_runtime_states"][name].values()) == len(processes)
    for row in extension_inventory():
        assert all(row[k] == v for k,v in owner_for(row["id"]).items())


def test_reasoning_strategy_preserves_existing_execution_boundary():
    for primary,intents,strategy,fast in (
        ("HISTORY",["HISTORY"],"DIRECT_EVIDENCE_REVIEW",True),
        ("HISTORY",["CULTURE"],"COMPOUND_EVIDENCE_REVIEW",True),
        ("HISTORY",["WEATHER"],"OPERATIONAL_REVIEW",False),
        ("ITINERARY",[],"OPERATIONAL_REVIEW",False),
        ("GENERAL_QA",[],"SCOPE_REVIEW",False),
    ):
        route=request_route(primary,iter(intents))
        assert route["reasoning_strategy"]==strategy
        assert route["stable_fast_path"] is fast
