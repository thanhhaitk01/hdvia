from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_journey_has_single_content_block():
    text = (ROOT / "templates" / "journey.html").read_text()
    assert text.count("{% block content %}") == 1


def test_journey_post_form_has_csrf_token():
    text = (ROOT / "templates" / "journey.html").read_text()
    assert 'name="csrf_token"' in text


def test_journey_csrf_failure_has_recovery_template():
    text = (ROOT / "app.py").read_text()
    assert 'render_template("journey_csrf_error.html"' in text
    assert (ROOT / "templates" / "journey_csrf_error.html").exists()


def test_hanh_trinh_ai_uses_one_unified_request_composer():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert "<h1>Hành Trình AI</h1>" in html
    assert 'id="query"' in html
    assert 'id="hdvia-chat-log"' in html
    assert html.count('id="journey-chat-form"') == 1
    assert html.count('id="query"') == 1
    assert 'type="button" class="ai-predicted-question"' in html
    assert 'type="submit" class="ai-predicted-question"' not in html
    # All capabilities remain represented in the integrated result surface.
    for phrase in ("Thời tiết", "Phương án dự phòng", "Thuyết minh", "journey-timeline"):
        assert phrase in html


def test_journey_chat_suggestions_fill_composer_without_auto_submitting():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert 'class="ai-followup-inline"' in html
    assert 'Gợi ý và đề xuất của HDVIA' in html
    assert 'data-journey-query=' in html
    assert 'result.get(\'predicted_questions\')' in html
    js=(ROOT / "static" / "hdvia-journey-chat.js").read_text(encoding="utf-8")
    assert 'target.closest("[data-journey-query]")' in js
    assert 'setJourneyQuery(chip.getAttribute("data-journey-query")' in js
    dynamic = js[js.index("function showSuggestions"):js.index("if (form && input && log)",js.index("function showSuggestions"))]
    assert 'button.type = "button"' in dynamic
    assert 'input.value = String(value)' in dynamic
    assert '.submit(' not in dynamic and '.requestSubmit(' not in dynamic
    # Follow-up suggestions only populate the single composer; they must not
    # submit a separate form and lose the active conversation context.
    assert 'type="submit" class="ai-predicted-question"' not in html
