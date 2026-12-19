"""Approved responsive workspace contracts, paired with the Playwright layout suite."""
from pathlib import Path
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]


class Workspace(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.classes = []
        self.links = []
        self.styles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        self.classes.extend(attrs.get("class", "").split())
        if tag == "a":
            self.links.append(attrs.get("href"))
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.styles.append(attrs.get("href", ""))


def render():
    from qa.workspace_layout_fixture import app
    response = app.test_client().get("/journey")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    page = Workspace()
    page.feed(html)
    return page, html


def test_pc_refresh_uses_adaptive_desktop_result_surface():
    page, html = render()
    for cls in ("workspace-a-nav", "workspace-a-main", "workspace-a-analysis"):
        assert page.classes.count(cls) == 1
    assert '<details id="journey-tools" class="workspace-a-context" open>' in html
    assert page.classes.count("journey-day-intel") == 3
    for name in ("Đà Nẵng", "Hội An", "Huế"):
        assert name in html
    assert page.ids.count("workspace-knowledge-content") == 1
    assert any("hdvia-workspace-a.css" in s for s in page.styles)
    # Browser QA verifies actual desktop column positions and no overflow.
    assert "journey-desktop-result" not in page.classes


def test_pc_refresh_does_not_change_mobile_legacy_surface():
    # Mobile now uses the same content tree, not a divergent legacy copy.
    page, _ = render()
    assert "journey-mobile-legacy" not in page.classes
    assert page.classes.count("workspace-context-nav") == 1
    for section in ("journey-assistant", "journey-itinerary", "journey-map", "journey-knowledge"):
        assert page.ids.count(section) == 1
        assert "#" + section in page.links
    css = (ROOT / "static" / "hdvia-workspace-a.css").read_text(encoding="utf8")
    mobile = css.split("@media(max-width:800px){", 1)[1]
    assert ".workspace-a-nav{display:none}" in mobile
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in mobile
    assert "position:fixed" not in mobile


def test_pc_refresh_hides_the_two_requested_desktop_sections():
    page, _ = render()
    assert "ai-query-hints" not in page.classes
    assert "journey-mobile-legacy" not in page.classes
    css = (ROOT / "static" / "hdvia-workspace-a.css").read_text(encoding="utf8")
    desktop = css.split("@media(max-width:800px)", 1)[0]
    assert ".workspace-context-nav {display:none}" in desktop
    assert ".workspace-a-nav{display:flex" in desktop
    assert ":has(> .workspace-a-context[open])" in desktop
    assert "grid-template-columns:minmax(0,1.4fr) minmax(0,1fr)" in desktop
