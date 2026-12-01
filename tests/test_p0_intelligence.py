from decision_engine import DecisionEngine
from guide_route_decision import optimize_stop_order, select_concrete_plan_b, evaluate_route_time


def test_severe_risk_beats_conflict():
    result = DecisionEngine().decide(confidence=0.9, conflicts=1, risks=["SEVERE_STORM"])
    assert result["action"] == "SAFETY_FIRST"
    assert result["safety_priority"] is True


def test_route_optimizer_changes_order_using_travel_cost():
    stops = [
        {"name": "A", "priority": 1, "visit_minutes": 30, "travel_to": {"B": 60, "C": 10}},
        {"name": "B", "priority": 1, "visit_minutes": 30, "travel_to": {"A": 60, "C": 10}},
        {"name": "C", "priority": 3, "visit_minutes": 30, "travel_to": {"A": 10, "B": 10}},
    ]
    result = optimize_stop_order(stops, available_minutes=120)
    assert result["status"] == "OPTIMIZED"
    assert set(result["order"]) == {"A", "B", "C"}
    assert result["within_time"] is True


def test_concrete_plan_b_selects_indoor_alternative_in_heavy_rain():
    result = select_concrete_plan_b(
        [
            {"name": "Ngoài trời", "travel_minutes": 10, "priority": 3, "indoor": False, "rain_probability": 80},
            {"name": "Bảo tàng", "travel_minutes": 15, "priority": 2, "indoor": True, "rain_probability": 20},
        ],
        current_name="Ngoài trời",
        max_travel_minutes=30,
        rain_probability=80,
    )
    assert result["status"] == "PLAN_B_READY"
    assert result["alternative"]["name"] == "Bảo tàng"

def test_route_decision_wires_concrete_plan_b():
    result = evaluate_route_time(
        "ATTRACTION",
        {
            "time_remaining_minutes": 90,
            "travel_minutes": 20,
            "visit_minutes": 40,
            "buffer_minutes": 10,
            "current_name": "Ngoài trời",
            "alternatives": [
                {"name": "Ngoài trời", "travel_minutes": 5, "visit_minutes": 40, "priority": 3, "indoor": False, "rain_probability": 85},
                {"name": "Bảo tàng Huế", "travel_minutes": 15, "visit_minutes": 45, "priority": 2, "indoor": True, "rain_probability": 20},
            ],
        },
        {"max_rain_probability": 85},
        {},
    )
    assert result["plan_b_selection"]["status"] == "PLAN_B_READY"
    assert result["plan_b_selection"]["alternative"]["name"] == "Bảo tàng Huế"
    assert any("Bảo tàng Huế" in item for item in result["plan_b"])


def test_verified_knowledge_sync_materializes_all_downstream_targets(tmp_path):
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine

    event_bus = KnowledgeEventBus(tmp_path)
    event_bus.publish(
        "KNOWLEDGE_VERIFIED",
        {
            "knowledge_id": "k:test-p0-5",
            "entity": "Huế",
            "domain": "history",
            "value": "Huế là một trung tâm lịch sử và văn hóa của Việt Nam.",
            "status": "VERIFIED",
            "confidence": 0.92,
            "sources": ["source-a", "source-b"],
        },
    )
    result = KnowledgeSyncEngine(tmp_path).sync()
    assert result["propagated"] == 1
    for target in ("knowledge_graph", "rag", "journey", "media", "conversation"):
        path = tmp_path / "data" / "warehouse" / "downstream_indexes" / (target + "_knowledge.jsonl")
        assert path.exists()
        assert "k:test-p0-5" in path.read_text(encoding="utf-8")
    receipt = tmp_path / "data" / "warehouse" / "downstream_propagation_receipts.jsonl"
    assert receipt.exists()
    assert '"status": "PROPAGATED"' in receipt.read_text(encoding="utf-8")
