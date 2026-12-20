"""Cross-engine tests on the existing cognition path, without network calls."""
import copy
import pytest
from intelligence_core import IntelligenceCore


def record(confidence="HIGH", sources=None, weather=None, conflicts=None, gaps=None):
    return {"guide_context": {}, "weather_signals": weather or {},
            "evidence": {"confidence": confidence, "sources": ["fixture"] if sources is None else sources},
            "source_conflicts": {"conflicts": conflicts or []}, "knowledge_gaps": gaps or [],
            "guide_brief": "Nội dung minh họa có nguồn tham chiếu."}


@pytest.mark.parametrize("confidence", ["LOW", "UNKNOWN", "bad", None, True, float("nan"), float("inf"), -1, 2])
def test_unsupported_confidence_cannot_answer_or_skip_learning(confidence):
    result = IntelligenceCore().run("Lịch sử Huế", record(confidence))
    assert result["decision"]["action"] == "RESEARCH"
    assert result["knowledge_gap_queue"]
    assert result["self_improvement_loop"]["next"] == "RESEARCH"


@pytest.mark.parametrize("sources", [[], [""], [{}], [None]])
def test_source_absence_cannot_be_rescued_by_label(sources):
    result = IntelligenceCore().run("Lịch sử Huế", record(sources=sources))
    assert result["decision"]["action"] == "RESEARCH"
    assert result["knowledge_gap_queue"]


def test_stable_question_no_unnecessary_research():
    result = IntelligenceCore().run("Lịch sử Mai Châu", record())
    assert result["decision"]["action"] == "ANSWER"
    assert not result["knowledge_gap_queue"]
    assert result["self_improvement_loop"]["next"] == "MONITOR"


def test_conflicting_evidence_reaches_research():
    result = IntelligenceCore().run("Lịch sử Huế", record(conflicts=[{"source": "fixture"}]))
    assert result["decision"]["action"] == "VERIFY"
    assert result["knowledge_gap_queue"]


def test_critical_gap_reaches_research():
    result = IntelligenceCore().run("Lịch sử Huế", record(gaps=[{"severity": "HIGH"}]))
    assert result["decision"]["action"] == "RESEARCH"
    assert result["knowledge_gap_queue"]


def test_partial_weather_prioritizes_refresh():
    result = IntelligenceCore().run("Thời tiết Huế ngày mai", record(weather={"max_rain_probability": 0}))
    assert result["planning"]["decision"] == "CHECK"
    assert result["decision"]["action"] == "RESEARCH"
    assert result["knowledge_gap_queue"][0]["freshness_need"] == 1


def test_severe_alert_precedes_conflict_and_research():
    data = record("LOW", weather={"severe_weather_codes": [95]}, conflicts=[{"source": "fixture"}])
    before = copy.deepcopy(data)
    result = IntelligenceCore().run("Thời tiết Huế ngày mai", data)
    assert result["decision"]["action"] == "SAFETY_FIRST"
    assert result["decision"]["conflicts"] == 1
    assert result["knowledge_gap_queue"]
    assert result["planning"]["safety_confirmed"] is False
    assert data == before
