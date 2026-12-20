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
    assert '<h1 id="workspace-title">Trợ lý Hướng dẫn viên</h1>' in html
    assert 'id="assistant-mode"' not in html
    assert 'Tự nhận diện' not in html
    assert 'id="query"' in html
    assert 'id="hdvia-chat-log"' in html
    assert html.count('id="journey-chat-form"') == 1
    assert html.count('id="query"') == 1
    assert html.index('id="journey-tools"') < html.index('id="journey-chat-form"')
    assert 'type="button" class="ai-predicted-question"' in html
    assert 'type="submit" class="ai-predicted-question"' not in html
    # All capabilities remain represented in the integrated result surface.
    for phrase in ("Thời tiết", "Phương án dự phòng", "Thuyết minh", "journey-timeline"):
        assert phrase in html


def test_journey_chat_suggestions_fill_composer_without_auto_submitting():
    html = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")
    assert 'class="ai-followup-inline"' in html
    assert 'Gợi ý và đề xuất của HDVIA' not in html
    assert 'aria-label="Câu hỏi tiếp theo"' in html
    assert 'data-journey-query=' in html
    assert 'result.get(\'predicted_questions\')' in html
    js=(ROOT / "static" / "hdvia-journey-chat.js").read_text(encoding="utf-8")
    assert 'target.closest("[data-journey-query]")' in js
    assert 'setJourneyQuery(chip.getAttribute("data-journey-query")' in js
    dynamic = js[js.index("function showSuggestions"):js.index("const narrationRequest =")]
    assert 'button.type = "button"' in dynamic
    assert 'input.value = String(value)' in dynamic
    assert '.submit(' not in dynamic and '.requestSubmit(' not in dynamic
    # Follow-up suggestions only populate the single composer; they must not
    # submit a separate form and lose the active conversation context.
    assert 'type="submit" class="ai-predicted-question"' not in html


def test_compact_composer_and_opt_in_voice():
    html = (ROOT / "templates/journey.html").read_text(encoding="utf-8")
    js = (ROOT / "static/hdvia-journey-chat.js").read_text(encoding="utf-8")
    css = (ROOT / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'class="journey-composer-bar"' in html
    assert 'rows="1"' in html
    assert 'id="journey-voice"' in html
    assert 'aria-label="Gửi câu hỏi"' in html
    assert 'Math.min(Math.max(input.scrollHeight, 44), limit)' in js
    assert 'const limit = 160' in js
    assert 'session.lang = "vi-VN"' in js
    assert 'window.confirm(' in js
    assert 'window.SpeechRecognition || window.webkitSpeechRecognition' in js
    assert 'session.interimResults = false' in js
    assert 'max-height:160px!important' in css
    assert 'microphone=(self)" if journey_page else "microphone=()"' in app
    voice = js[js.index('session.onresult ='):js.index('session.onerror =')]
    assert 'input.value =' in voice
    assert '.submit(' not in voice and '.requestSubmit(' not in voice
