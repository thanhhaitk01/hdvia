from pathlib import Path
import ast
ROOT=Path(__file__).resolve().parents[1]

def test_normalize_is_inside_safe_analyze_try():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    start=src.index('def _safe_journey_analyze')
    end=src.index('\n\n@app.route("/journey"', start)
    block=src[start:end]
    assert 'try:\n        title, itinerary = _normalize_journey_input' in block
    assert 'except Exception as exc:' in block

def test_journey_post_has_outer_exception_boundary():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    start=src.index('def journey():')
    end=src.index('\n\n@app.post("/api/v1/journey/analyze")', start)
    block=src[start:end]
    assert 'if request.method=="POST":\n        try:' in block
    assert 'traceback.print_exc()' in block

def test_engine_has_parallel_weather_fallback():
    src=(ROOT/'journey_engine/engine.py').read_text(encoding='utf-8')
    assert 'ThreadPoolExecutor' in src
    assert 'self._fallback_weather()' in src


def test_journey_conversation_surface_uses_smart_journey_identity():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    start=src.index('def _ai_query_analyze(query, conversation_anchor_id=None):')
    end=src.index('\n\n@app.route("/journey"', start)
    block=src[start:end]
    assert 'Hành Trình Thông Minh' in block
    assert 'result["title"] = "Hành Trình AI"' not in block


def test_journey_keeps_cns_as_mandatory_query_routing_layer():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    start=src.index('def _ai_query_analyze(query, conversation_anchor_id=None):')
    end=src.index('\n\n@app.route("/journey"', start)
    block=src[start:end]
    assert 'hdvia21_orchestrator.plan_user_query' in block
    assert 'payload["central_nervous_system"] = cns' in block


def test_journey_confidence_requires_real_weather_evidence():
    src=(ROOT/'journey_engine'/'engine.py').read_text(encoding='utf-8')
    assert 'weather_quality=sum(1 for p in places if _has_verified_weather(p["name"]))' in src
    assert 'all(weather.get(p["name"]) for p in places)' not in src


def test_journey_weather_fallback_is_not_treated_as_verified_forecast():
    src=(ROOT/'journey_engine'/'engine.py').read_text(encoding='utf-8')
    assert 'item.get("code",-1) >= 0' in src
    assert '"Chưa có dữ liệu"' in src
