from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOURNEY = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")


def test_journey_title_block_contains_only_page_title_metadata():
    title_block = JOURNEY.split("{% block title %}", 1)[1].split("{% endblock %}", 1)[0]
    assert "<script" not in title_block
    assert "document.querySelectorAll" not in title_block


def test_result_sections_are_not_hidden_by_frontend_keyword_heuristics():
    scripts_block = JOURNEY.split("{% block scripts %}", 1)[1]
    assert "Result sections are rendered only when the backend has data" in scripts_block
    assert "showWeather" not in scripts_block
    assert "showRisk" not in scripts_block
    assert "showPlanB" not in scripts_block
    assert "showBrief" not in scripts_block
    assert "el.hidden=true" not in scripts_block


def test_journey_suggestions_only_fill_input_and_do_not_auto_submit():
    assert 'data-journey-query' in JOURNEY
    assert "q.value=v;q.focus();q.dispatchEvent(new Event('input'))" in JOURNEY
    assert "form.submit()" not in JOURNEY
