"""Render the account controls offline, without accounts or an OAuth service."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode

import pytest
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader


TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
SHELL = ('<title data-ui-en="{{ page_title_en }}">{% block title %}{% endblock %}</title>'
         '{% block content %}{% endblock %}')


class StaticLabels(HTMLParser):
    """The preference script replaces textContent, so labels must be leaves."""

    def __init__(self):
        super().__init__()
        self.active = False
        self.labels = []

    def handle_starttag(self, tag, attrs):
        assert not self.active, f"Translation would remove {tag}"
        if "data-ui-en" in dict(attrs):
            self.active = True
            self.labels.append(dict(attrs)["data-ui-en"])

    def handle_endtag(self, tag):
        self.active = False

    def handle_data(self, data):
        if self.active:
            assert "fixture" not in data


def render(page, **context):
    env = Environment(autoescape=True, loader=ChoiceLoader([
        DictLoader({"base.html": SHELL}), FileSystemLoader(TEMPLATES)
    ]))
    html = env.get_template(page + ".html").render(
        url_for=lambda name, **kw: "/" + name + "?" + urlencode(kw),
        csrf_token="fixture-csrf", assistant_path="/assistant", **context)
    parser = StaticLabels()
    parser.feed(html)
    assert parser.labels[0].endswith("– HDVIA")
    assert all(value and "fixture" not in value for value in parser.labels)
    return html, parser.labels


@pytest.mark.parametrize("role,kind,status,expected,partner", [
    ("USER", "TRAVELER", "UNVERIFIED", "HDVIA 1.0 is free.", False),
    ("USER", "GUIDE", "PENDING", "Pending", False),
    ("GUIDE", "GUIDE", "VERIFIED", "Approved", False),
    ("USER", "GUIDE", "REJECTED", "Note:", False),
    ("USER", "GUIDE", "SUSPENDED", "Note:", False),
    ("USER", "HOTEL", "PENDING", "Partner type: Hotel", True),
    ("PARTNER", "TRANSPORT", "VERIFIED", "🏅 Partner access is active", True),
    ("ADMIN", "TRAVELER", "UNVERIFIED", "Admin access is active", True),
])
def test_profile_labels_preserve_data_and_role_controls(role, kind, status, expected, partner):
    page, labels = render("profile", u=dict(role=role, name="fixture name"),
                          identity=dict(account_type=kind, verification_status=status, note="fixture note"),
                          notification_unread=7, journeys=[dict(id=26, title="fixture Huế <Đà Lạt>")])
    assert expected in labels and "Saved itineraries" in labels
    assert ("xac-minh-doi-tac" in page) == partner
    assert 'href="/assistant?saved=26">fixture Huế &lt;Đà Lạt&gt;' in page
    assert "fixture name" in page and "(7)" in page
    if status in ("REJECTED", "SUSPENDED"):
        assert "fixture note" in page
    assert 'action="/tai-khoan/xoa-tai-khoan"' in page and "fixture-csrf" in page
    assert 'data-confirm="' in page and 'data-confirm-en="' in page
    assert 'href="/xoa-du-lieu"' in page


def test_recovery_availability_and_fields():
    disabled, labels = render("password_recovery", available=False)
    assert "Send recovery code" not in labels and "<form" not in disabled
    page, labels = render("password_recovery", available=True)
    assert {"Send recovery code", "New password", "Change password"} <= set(labels)
    assert page.count("fixture-csrf") == page.count('<form method="post">') == 2
    assert 'value="send"' in page and 'value="verify"' in page
    assert page.count("required") == 4 and 'name="code"' in page


def test_connections_preserve_provider_links_and_user_content():
    _, empty = render("account_connections", connections=[], providers=[])
    assert "No accounts linked yet." in empty
    page, labels = render("account_connections", providers=["apple"], connections=[
        dict(provider="google", provider_email="fixture@example.invalid", last_login_at="fixture time"),
        dict(provider="facebook", provider_email=None, last_login_at="fixture time")])
    assert "No email provided" in labels and "fixture@example.invalid" in page
    assert "fixture time" in page and 'data-aria-en="Unlink Google"' in page
    assert 'href="/oauth_start?provider=apple&amp;link=1&amp;mode=login"' in page
    assert 'action="/account_connection_disconnect?provider=google"' in page
    assert page.count("fixture-csrf") == 2


def test_empty_itineraries():
    _, labels = render("profile", u=dict(role="USER", name="fixture"), identity=None, journeys=[])
    assert "No saved itineraries yet." in labels
