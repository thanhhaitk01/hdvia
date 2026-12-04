from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_header_version_comes_from_shared_release_context():
    template = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    assert 'class="hdvia-brand-version">{{ version|replace(' in template
    assert "Beta 1.9 Việt Nam" not in template


def test_home_styles_do_not_override_the_release_version():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    assert '.home-body .brand:after{content:none!important}' in css
    assert 'content:"Beta 1.9 Việt Nam"' not in css


def test_release_badge_contract_matches_version_file():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    app = (ROOT / "app.py").read_text(encoding="utf-8")
    assert f'HDVIA_RELEASE_VERSION="{version}"' in app
