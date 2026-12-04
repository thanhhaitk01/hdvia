from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = (ROOT / "templates" / "home.html").read_text(encoding="utf-8")
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "hdvia-home-chatbox.css").read_text(encoding="utf-8")


def test_homepage_replaces_four_separate_cards_with_one_chatbox():
    assert 'class="hdvia-home-chatbox"' in HOME
    assert 'class="hdvia-four-paths"' not in HOME
    assert 'class="hdvia-path-card' not in HOME
    assert 'action="/journey" method="get"' in HOME
    assert 'id="hdvia-home-query" name="q"' in HOME


def test_four_module_capabilities_are_preserved_as_chat_suggestions():
    for phrase in ["Khám phá điểm đến", "Lập hành trình", "Tối ưu phương án", "Kết nối đối tác"]:
        assert phrase in HOME
    assert 'href="/register?role=partner"' in HOME


def test_home_chat_suggestions_fill_the_single_input_without_submitting():
    assert "data-home-query" in HOME
    assert "input.value=button.getAttribute('data-home-query')" in HOME
    assert "input.focus()" in HOME


def test_home_chatbox_visual_layer_is_loaded_after_existing_styles():
    assert "hdvia-home-chatbox.css" in BASE
    assert ".hdvia-home-chatbox" in CSS
    assert "@media(max-width:600px)" in CSS


def test_homepage_retains_existing_background_and_brand_assets():
    assert "hdvia-fixed-background.jpg" in (ROOT / "static" / "hdvia-pc-background.css").read_text(encoding="utf-8")
    assert "hdvia-mobile-background.jpg" in (ROOT / "static" / "hdvia-mobile-global-background.css").read_text(encoding="utf-8")
    assert "assets/hdvia-logo.png" in BASE
