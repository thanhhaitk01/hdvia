from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def test_global_visual_stylesheets_have_one_explicit_order():
    html = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    loaded = re.findall(r"filename=['\"]([^'\"]+\.css)['\"]", html)

    assert loaded == [
        "style.css",
        "hdvia-background-final.css",
        "hdvia-responsive-hotfix.css",
        "hdvia-journey-unified.css",
        "hdvia-global-glass-balance.css",
        "hdvia-one-surface-final.css",
    ]
    assert len(loaded) == len(set(loaded))


def test_shared_visual_layers_keep_typography_inherited():
    base_css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    journey_css = (ROOT / "static" / "hdvia-journey-unified.css").read_text(encoding="utf-8")
    glass_css = (ROOT / "static" / "hdvia-global-glass-balance.css").read_text(encoding="utf-8")
    responsive_css = (ROOT / "static" / "hdvia-responsive-hotfix.css").read_text(encoding="utf-8")

    assert "font:15px/1.6 -apple-system,BlinkMacSystemFont" in base_css
    assert "font-family:inherit!important" in journey_css
    assert "font-family:" not in glass_css
    assert "font-family:" not in responsive_css


def test_shared_glass_tokens_precede_final_mobile_surface_reset():
    html = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    glass = html.index("filename='hdvia-global-glass-balance.css'")
    mobile_reset = html.index("filename='hdvia-one-surface-final.css'")

    assert glass < mobile_reset


def test_base_template_declares_a_real_favicon_asset():
    html = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")

    assert 'rel="icon"' in html
    assert "assets/hdvia-logo.png" in html
    assert (ROOT / "static" / "assets" / "hdvia-logo.png").is_file()
