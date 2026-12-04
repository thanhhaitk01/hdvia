from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOURNEY = (ROOT / "templates" / "journey.html").read_text(encoding="utf-8")


def test_journey_title_block_contains_only_page_title_metadata():
    title_block = JOURNEY.split("{% block title %}", 1)[1].split("{% endblock %}", 1)[0]
    assert "<script" not in title_block
    assert "document.querySelectorAll" not in title_block


def test_result_visibility_logic_runs_in_scripts_block_after_page_markup():
    scripts_block = JOURNEY.split("{% block scripts %}", 1)[1]
    assert "Run after the Journey DOM exists" in scripts_block
    assert "document.querySelectorAll('.journey-integrated-section')" in scripts_block
    assert "document.querySelectorAll('.journey-risk-list')" in scripts_block
    assert "document.querySelectorAll('.journey-backup-list')" in scripts_block
    assert "document.querySelectorAll('.journey-briefing-section')" in scripts_block


def test_journey_suggestions_only_fill_input_and_do_not_auto_submit():
    assert 'data-journey-query' in JOURNEY
    assert "q.value=v;q.focus();q.dispatchEvent(new Event('input'))" in JOURNEY
    assert "form.submit()" not in JOURNEY
