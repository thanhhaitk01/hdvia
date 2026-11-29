import json
from knowledge_gap_engine import KnowledgeGapEngine
from knowledge_change_detector import KnowledgeChangeDetector
from learning_priority_engine import LearningPriorityEngine


def test_gap_engine_detects_time_sensitive_gap():
    r = KnowledgeGapEngine().detect("Đà Nẵng hôm nay có mưa không?", answer="", domain="WEATHER", place="Đà Nẵng")
    assert r["ok"] and r["gaps"]
    assert "UNANSWERED_OR_THIN" in r["gaps"][0]["reason"]
    assert r["gaps"][0]["required_freshness_hours"] == 24.0


def test_change_detector_persists_and_detects_change(tmp_path):
    p = tmp_path / "changes.json"
    d = KnowledgeChangeDetector(p)
    a = d.observe("weather:danang", {"rain": 20}, source="weather")
    b = d.observe("weather:danang", {"rain": 20}, source="weather")
    c = d.observe("weather:danang", {"rain": 80}, source="weather")
    assert a["status"] == "NEW"
    assert b["status"] == "UNCHANGED"
    assert c["status"] == "CHANGED"
    assert d.classify(c) == "MATERIAL_CHANGE"
    assert json.loads(p.read_text())['observations']['weather:danang']['status'] == 'CHANGED'


def test_priority_engine_puts_weather_change_first():
    tasks = [
        {"domain":"HISTORY", "freshness_need":.1, "user_demand":.5, "risk":.1, "change_rate":.1, "geo_relevance":.5, "source_availability":.8, "gap_severity":.3},
        {"domain":"WEATHER", "freshness_need":1, "user_demand":.7, "risk":.8, "change_rate":.9, "geo_relevance":.8, "source_availability":.9, "gap_severity":.7},
    ]
    ranked = LearningPriorityEngine().rank(tasks)
    assert ranked[0]["domain"] == "WEATHER"
    assert ranked[0]["priority"] in {"URGENT", "HIGH"}
