"""Routing latency guard: measure calls, not unreliable wall-clock thresholds."""
import ast
import re
from pathlib import Path
from unittest.mock import Mock
from conversation_engine import ConversationIntelligenceEngine

ROOT=Path(__file__).resolve().parents[1]

def adapter(engine):
    source=(ROOT/"app.py").read_text()
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=="_ai_query_analyze")
    analyze=Mock(return_value=({"days":[{"day":1}],"places":[],"weather":{}},None))
    context=Mock(return_value=[])
    ns={"conversation_engine":engine,"re":re,"hdvia21_orchestrator":Mock(),
        "_safe_journey_analyze":analyze,"_destination_context_for_places":context,
        "_merge_conversation_result":lambda a,b:{**a,**b},"_queue_knowledge_update":Mock(),
        "_journey_ui_labels":lambda r:r,"build_travel_brain":Mock(return_value={}),
        "build_unified_view":Mock(return_value={}),"current_user":lambda:None}
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(ROOT/"app.py"),"exec"),ns)
    return ns["_ai_query_analyze"],analyze,context

def test_history_and_culture_do_not_create_fake_itinerary(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","1")
    e=ConversationIntelligenceEngine()
    import conversation_engine as module
    healer=Mock(side_effect=AssertionError("covered topic must not research synchronously"))
    monkeypatch.setattr(module,"KnowledgeSelfHealingEngine",healer)
    original=e.resolve_places
    resolver=Mock(side_effect=original)
    monkeypatch.setattr(e,"resolve_places",resolver)
    run,analyze,context=adapter(e)
    r,error=run("Giới thiệu lịch sử và văn hóa Huế cho hướng dẫn viên du lịch.")
    assert error is None and r["intent"] in ("HISTORY","CULTURE")
    assert r["days"]==[] and r["weather"]=={} and r["answer"]
    analyze.assert_not_called()
    context.assert_called_once()
    assert context.call_args.kwargs["live_research"] is False
    assert resolver.call_count==1
    healer.assert_not_called()

def test_operational_intents_keep_journey_engine(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    e=ConversationIntelligenceEngine()
    for q in ["Thời tiết Đà Nẵng, Hội An và Huế ngày mai", "Đà Nẵng - Hội An - Huế 3 ngày", "Phân tích hành trình Đà Nẵng - Hội An - Huế"]:
        # Exercise the adapter's dispatch without contacting external sources.
        run,analyze,_=adapter(e)
        monkeypatch.setattr(e,"answer",Mock(return_value={"answer":"QA","places":[]}))
        result,error=run(q)
        assert error is None and result["answer"]
        analyze.assert_called_once()

def test_incidental_weather_does_not_override_history(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    e=ConversationIntelligenceEngine()
    run,analyze,_=adapter(e)
    monkeypatch.setattr(e,"answer",Mock(return_value={"answer":"QA","intent":"HISTORY","places":[]}))
    run("Lịch sử Huế trong mùa mưa cho khách quốc tế")
    analyze.assert_not_called()

def test_empty_resolved_places_not_re_resolved(monkeypatch):
    e=ConversationIntelligenceEngine()
    m=Mock(side_effect=AssertionError("duplicate resolution"))
    monkeypatch.setattr(e,"resolve_places",m)
    r=e.answer("Di sản là gì?",resolved_places=[],detected_intents=["GENERAL_QA"])
    assert r["answer"]
    m.assert_not_called()

def test_seven_day_multi_place_weather_stays_weather(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    e=ConversationIntelligenceEngine()
    run,analyze,_=adapter(e)
    monkeypatch.setattr(e,"answer",Mock(return_value={"answer":"QA","places":[]}))
    result,error=run("Dự báo thời tiết 7 ngày Đà Nẵng, Hội An và Huế")
    assert error is None and result["intent"]=="WEATHER"
    analyze.assert_called_once()
    assert analyze.call_args.args[0].startswith("Thời tiết ")
    assert all(name in analyze.call_args.args[1] for name in ("Đà Nẵng","Hội An","Huế"))

def test_missing_knowledge_can_still_trigger_research(monkeypatch):
    import conversation_engine as module
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AUTO_KNOWLEDGE_ENRICH","1")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    e=ConversationIntelligenceEngine()
    healer=Mock()
    healer.return_value.ensure.return_value={"ok":False}
    monkeypatch.setattr(module,"KnowledgeSelfHealingEngine",healer)
    monkeypatch.setattr(module,"search_knowledge",lambda *a,**k:[])
    monkeypatch.setattr(module,"catalog_entries",lambda *a,**k:[])
    r=e.answer("Lịch sử Làng QA chưa xác minh",resolved_places=[{"name":"Làng QA chưa xác minh","catalog":{},"province":"","region":""}],detected_intents=["HISTORY"])
    assert r["intent"]=="HISTORY"
    healer.return_value.ensure.assert_called_once()
    assert r["data_status"]!="VERIFIED"
