from pathlib import Path
import json

from conversation_engine import ConversationIntelligenceEngine
from data_core import seed, graph_integrity_report
from data_core_bridge import DataCoreBridge
from copilot import CopilotEngine

ROOT = Path(__file__).resolve().parents[1]


def test_2423_tourism_intents_keep_the_explicit_user_task():
    engine = ConversationIntelligenceEngine()
    cases = [
        ("Bạc Liêu ở đâu?", "GEOGRAPHY"),
        ("Di sản là gì?", "GENERAL_QA"),
        ("Nếu Huế mưa thì HDV nên đưa khách đi đâu?", "PLAN_B"),
        ("Đà Nẵng đi Huế bao xa?", "ROUTE"),
        ("Huế có món gì đặc trưng?", "FOOD"),
        ("Hà Nội hôm nay có sự kiện gì đang diễn ra?", "CURRENT_EVENTS"),
    ]
    for question, expected in cases:
        result = engine.answer(question)
        assert result["ok"] is True
        assert result["intent"] == expected, (question, result["intent"], result["answer"])


def test_2423_user_facing_answers_keep_boundaries_and_hide_internal_discovery():
    engine = ConversationIntelligenceEngine()
    plan_b = engine.answer("Nếu trời mưa ở Huế thì Plan B là gì?")
    assert "Không tự bịa" in plan_b["answer"]
    unknown = engine.answer("Một địa điểm không có trong kho dữ liệu HDVIA")
    assert "chưa có nguồn dữ liệu đủ tin cậy" in unknown["answer"].lower()
    reference = engine.answer("Cầu ngói Thanh Toàn kiến trúc và thuyết minh")
    assert "discovery" not in reference["answer"].lower()


def test_2423_data_core_has_linked_reference_and_gap_nodes_not_fake_verified_facts():
    graph = seed()
    report = graph_integrity_report(graph)
    assert report["ok"] is True
    for kind in ("destinations", "knowledge", "experiences", "market"):
        assert report["counts"][kind] >= 10
    assert any(x.get("status") == "REFERENCE" for x in graph["knowledge"])
    for kind in ("experiences", "market"):
        gap_rows = [x for x in graph[kind] if x.get("source") == "HDVIA Coverage Gap Registry"]
        assert len(gap_rows) >= 10
        assert all(x.get("status") == "CANDIDATE" and x.get("confidence") == "UNASSESSED" for x in gap_rows)


def test_2423_data_core_bridge_links_runtime_weather_and_risk_as_reference():
    class Connection:
        def execute(self, _query, params):
            rows = [{"payload_json": json.dumps(row)} for row in seed().get(params[0], [])]
            class Result:
                def fetchall(self):
                    return rows
            return Result()
        def close(self):
            pass

    result = DataCoreBridge(lambda: Connection()).enrich_journey({
        "places": [{"name": "Đà Nẵng"}, {"name": "Hội An"}, {"name": "Huế"}],
        "weather": {
            "Đà Nẵng": [{"date": "2026-12-04", "condition": "Nắng", "rain": 10, "wind": 8}],
            "Hội An": [{"date": "2026-12-04", "condition": "Mưa", "rain": 70, "wind": 12}],
            "Huế": [{"date": "2026-12-04", "condition": "Mưa vừa", "rain": 65, "wind": 15}],
        },
        "risk_map": {
            "Đà Nẵng": {"level": "LOW", "reason": "Bình thường"},
            "Hội An": {"level": "MEDIUM", "reason": "Có mưa"},
            "Huế": {"level": "HIGH", "reason": "Mưa lớn"},
        },
    })
    rows = result["data_context"]["weather_risk"]
    assert result["data_core"]["runtime_weather_count"] == 3
    assert result["data_core"]["runtime_risk_count"] == 3
    assert any(x.get("forecast_type") == "JOURNEY_CONTEXT" and x.get("status") == "REFERENCE" for x in rows)
    assert any(x.get("forecast_type") == "JOURNEY_RISK_CONTEXT" and x.get("status") == "REFERENCE" for x in rows)


def test_2423_copilot_preserves_the_active_journey_title():
    graph = seed()
    result = CopilotEngine().compose(
        user={"role": "GUIDE"},
        journey={"title": "Đà Nẵng Hội An Huế"},
        question="Tôi cần chuẩn bị gì?",
        data_context=graph,
    )
    assert result["context"]["data_core_linked"] is True
    assert result["context"]["data_core_counts"]["destinations"] >= 10
    assert "Đà Nẵng Hội An Huế" in result["answer"]


def test_2423_destination_discovery_routes_through_the_unified_journey_module():
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    home = (ROOT / "templates" / "home.html").read_text(encoding="utf-8")
    journey = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert 'href="/destinations"' not in base
    assert "Hành Trình AI" in base
    assert 'href="/journey"' in home
    for anchor in ("#tong-quan", "#diem-den", "#thoi-tiet", "#canh-bao", "#lo-trinh", "#du-phong"):
        assert f'href="{anchor}"' in journey
