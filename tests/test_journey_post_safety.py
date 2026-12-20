from pathlib import Path
import ast
ROOT=Path(__file__).resolve().parents[1]

def test_normalize_is_inside_safe_analyze_try():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    start=src.index('def _safe_journey_analyze')
    end=src.index('@app.route("/journey"', start)
    block=src[start:end]
    assert 'try:\n        title, itinerary = _normalize_journey_input' in block
    assert 'except Exception as exc:' in block

def test_journey_post_has_outer_exception_boundary():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    start=src.index('def journey(')
    end=src.index('\n\n@app.post("/api/v1/journey/analyze")', start)
    block=src[start:end]
    assert 'if request.method=="POST":\n        try:' in block
    assert 'traceback.print_exc()' in block

def test_engine_has_parallel_weather_fallback():
    src=(ROOT/'journey_engine/engine.py').read_text(encoding='utf-8')
    assert 'ThreadPoolExecutor' in src
    assert 'self._fallback_weather()' in src


def test_get_search_renders_workspace_before_ai_processing():
    import app as hd
    from unittest.mock import patch
    # Execute the actual route body with auth decorators covered separately.
    view = hd.journey.__wrapped__.__wrapped__
    with hd.app.test_request_context("/journey?q=Lich%20su%20Hue"):
        with patch.object(hd, "_ai_query_analyze") as analyze, patch.object(hd, "render_template", return_value="workspace") as render:
            response = view()
            assert response.status_code == 200 and response.get_data(as_text=True) == "workspace"
            analyze.assert_not_called()
            assert render.call_args.kwargs["initial_query"] is True
            assert render.call_args.kwargs["query"] == "Lich su Hue"


def test_frontend_timeout_keeps_query_and_unblocks_submit():
    js=(ROOT/'static/hdvia-journey-chat.js').read_text(encoding='utf8')
    assert 'new AbortController()' in js
    assert 'controller.abort()' in js
    assert 'clearTimeout(timeout)' in js
    assert 'input.value = message' in js
    assert 'form.dataset.initialQuery === "1"' in js


def test_unauthenticated_journey_keeps_query_and_conversation_returns_json():
    import app as hd
    from unittest.mock import patch
    from urllib.parse import urlsplit, parse_qs
    with patch.object(hd, "current_user", return_value=None):
        with hd.app.test_request_context("/journey?q=Hoi%20An"):
            response = hd.journey()
            assert response.status_code == 302
            next_url = parse_qs(urlsplit(response.location).query)["next"][0]
            assert urlsplit(next_url).path == "/hanh-trinh"
            assert parse_qs(urlsplit(next_url).query)["q"] == ["Hoi An"]
            assert hd.safe_next(next_url) == next_url
        with hd.app.test_request_context("/api/v1/conversation", method="POST"):
            response, status = hd.conversation_api()
            assert status == 401
            assert response.get_json()["ok"] is False
