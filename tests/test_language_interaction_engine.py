from pathlib import Path
import json

from intelligence_orchestrator import IntelligenceOrchestrator
from language_interaction_engine import LanguageInteractionEngine


def test_language_engine_detects_tourism_communication_context():
    engine = LanguageInteractionEngine()
    result = engine.analyze("Xin chào, tôi là du khách và muốn biết thời tiết Hội An hôm nay.")
    assert result["language"] == "vi"
    assert result["intent"] == "WEATHER"
    assert result["audience"] == "TOURIST"
    assert result["response_strategy"]["preserve_user_language"] is True


def test_language_engine_supports_multilingual_conversation_without_forced_translation():
    engine = LanguageInteractionEngine()
    result = engine.analyze("Hello, where is the Japanese Covered Bridge?")
    assert result["language"] == "en"
    assert result["multilingual"] is True
    assert result["response_strategy"]["answer_language"] == "en"
    assert result["response_strategy"]["switch_language_only_on_signal"] is True


def test_language_learning_records_normalized_signal_only(tmp_path):
    engine = LanguageInteractionEngine()
    analysis = engine.analyze("Cảm ơn em, thông tin rất hữu ích.")
    signal = engine.learning_signal(analysis, outcome="success")
    stored = engine.record_learning_signal(tmp_path, signal)
    assert stored["ok"] is True
    path = tmp_path / "data" / "warehouse" / "language_learning_memory.jsonl"
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert row["language"] == "vi"
    assert row["raw_text_retained"] is False


def test_language_improvement_plan_prioritizes_repeated_failures():
    engine = LanguageInteractionEngine()
    signals = [
        {"language": "en", "intent": "FACT", "outcome": "IMPROVE"},
        {"language": "en", "intent": "FACT", "outcome": "IMPROVE"},
        {"language": "vi", "intent": "WEATHER", "outcome": "SUCCESS"},
    ]
    plan = engine.improvement_plan(signals)
    assert plan["next_action"] == "REFINE_RESPONSE_POLICY"
    assert plan["priority_languages"][0] == "en"
    assert plan["priority_intents"][0] == "FACT"
    assert plan["model_retraining"] is False


def test_orchestrator_exposes_language_policy_in_query_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW", "1")
    orch = IntelligenceOrchestrator(tmp_path)
    result = orch.plan_user_query("Hello, what is the weather in Hoi An today?")
    assert result["language_profile"]["language"] == "en"
    assert result["communication_policy"]["preserve_user_language"] is True
    assert "language_interaction" == "language_interaction"


def test_language_cues_match_complete_words_and_keep_guide_scope():
    engine = LanguageInteractionEngine()
    result = engine.analyze("thuyet minh tai diem", preferred_language="vi")
    assert result["intent"] == "GUIDE_SCRIPT"
    assert result["response_strategy"]["guide_script_requested"] is True
    assert engine.analyze("This is a training exercise.", preferred_language="en")["intent"] == "GENERAL"
    assert engine.analyze("rainfall", preferred_language="en")["intent"] == "GENERAL"
    assert engine.analyze("Thuyết minh và lịch trình cho hướng dẫn viên.")["intent_candidates"] == ["GUIDE_SCRIPT", "ITINERARY"]
    assert engine.analyze("Thuye\u0302\u0301t minh", preferred_language="vi")["intent"] == "GUIDE_SCRIPT"


def test_language_script_and_compound_guide_scope_without_provider():
    engine = LanguageInteractionEngine()
    assert engine.analyze("東京の観光です")["language"] == "ja"
    assert engine.analyze("韓國 여행은 어디")["language"] == "ko"
    assert engine.analyze("请问哪里")["language"] == "zh"
    assert engine.analyze("thuyet minh tai diem")["language"] == "vi"
    report = engine.analyze("Lịch trình hành trình và thuyết minh")
    assert report["intent"] == "ITINERARY"
    assert report["response_strategy"]["guide_script_requested"] is True
    assert engine.analyze("東京の観光です", preferred_language="en")["language"] == "en"


def test_normal_request_uses_local_language_profile_without_preview(tmp_path, monkeypatch):
    from intelligence_orchestrator import request_route
    from selfqa_feedback_loop import offline
    monkeypatch.delenv("HDVIA_BETA3_COGNITION_PREVIEW", raising=False)
    orch=IntelligenceOrchestrator(tmp_path)
    with offline():
        cns=orch.begin_user_request("Thuyết minh và lịch trình",[],
                                    primary_intent="ITINERARY",intents=["GUIDE_SCRIPT"])
    assert cns["language_profile"]["language"]=="vi"
    assert cns["communication_policy"]["guide_script_requested"]
    assert cns["request_route"]==request_route("ITINERARY",["GUIDE_SCRIPT"])
    assert cns["language_review"]["external_calls"]==0
    assert not cns["language_review"]["translation_executed"]
    assert not cns["language_review"]["semantic_quality_verified"]
    assert not orch.memory.data["tasks"]


def test_language_failure_does_not_degrade_specialist_routing(tmp_path, monkeypatch):
    from intelligence_orchestrator import request_route
    from selfqa_feedback_loop import offline
    monkeypatch.setenv("HDVIA_BETA3_COGNITION_PREVIEW","1")
    orch=IntelligenceOrchestrator(tmp_path)
    def unavailable(*args,**kwargs):
        raise RuntimeError("synthetic interruption")
    monkeypatch.setattr(orch.language,"analyze",unavailable)
    with offline():
        cns=orch.begin_user_request("QA",[],primary_intent="HISTORY",intents=[])
    assert cns["stage"]!="CNS_DEGRADED"
    assert cns["request_route"]==request_route("HISTORY",[])
    assert cns["language_review"]["state"]=="HOLD_LANGUAGE_REVIEW"
    assert cns["language_review"]["external_calls"]==0


def test_requested_guide_output_language_is_not_input_language():
    from guide_structure import guide_request_profile
    query="Thuyết minh tại điểm bằng tiếng Anh 5 phút"
    profile=LanguageInteractionEngine().analyze(query)
    assert profile["language"]=="vi"
    strategy=profile["response_strategy"]
    assert strategy["guide_delivery_request"]==guide_request_profile(query)
    assert strategy["guide_delivery_request"]["output_languages"]==["en"]
    assert not strategy["guide_delivery_request"]["translation_executed"]
    assert guide_request_profile("Thuyết minh cho khách nước ngoài")["output_languages"]==[]
    assert guide_request_profile("Thuyết minh bằng tiếng Anh và bằng tiếng Pháp")["language_state"]=="REVIEW_REQUIRED"


def test_language_profile_preserves_mixed_guide_audience_and_style():
    from guide_structure import guide_request_profile
    from language_interaction_engine import LanguageInteractionEngine
    query="Thuyết minh cho học sinh và khách lớn tuổi bằng tiếng Anh"
    profile=LanguageInteractionEngine().analyze(query)["response_strategy"]["guide_delivery_request"]
    assert profile==guide_request_profile(query)
    assert profile["audience_state"]=="REVIEW_REQUIRED"
    assert profile["output_languages"]==["en"]
    assert profile["translation_executed"] is False
