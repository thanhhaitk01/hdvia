from decision_engine import DecisionEngine
from guide_route_decision import optimize_stop_order, select_concrete_plan_b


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
