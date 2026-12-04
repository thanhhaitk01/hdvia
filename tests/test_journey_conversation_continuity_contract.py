"""Regression contract for Hành Trình Thông Minh conversation continuity."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journey_suggestion_form_carries_conversation_anchor():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert 'name="conversation_anchor_id"' in html
    assert "result.get('conversation_anchor_id'" in html
    input_form = html.split('<form method="post" class="ai-assistant-input">', 1)[1].split('</form>', 1)[0]
    assert 'name="conversation_anchor_id"' in input_form
    assert "result.get('conversation_anchor_id'" in input_form


def test_app_persists_and_loads_explicit_conversation_anchor():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "def _load_journey_context_for_user(user, journey_id):" in src
    assert "conversation_anchor_id=request.form.get" in src
    assert "_ai_query_analyze(query, conversation_anchor_id=conversation_anchor_id)" in src
    assert 'result["conversation_anchor_id"]=int(journey_row_id)' in src
    assert "active_anchor = _load_journey_context_for_user" in src
    assert "if anchored_followup and active_anchor and not mutation_like:" in src


def test_app_never_uses_latest_journey_when_explicit_anchor_exists():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    anchor_pos = src.index("active_anchor = _load_journey_context_for_user")
    fallback_pos = src.index("elif not places and (weather_intent or journey_like):", anchor_pos)
    assert anchor_pos < fallback_pos
    assert "elif not conversation_anchor_id and not places and (weather_intent or journey_like):" in src
