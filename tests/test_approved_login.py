"""The sign-in card exposes only the sign-in methods enabled by the server."""
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest

import app as hd
from test_identity_1_0 import browser, site  # noqa: F401


class SignInMethods(HTMLParser):
    def __init__(self):
        super().__init__()
        self.buttons = []
        self.fields = {}
        self.links = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "data-sign-in" in attributes:
            self.buttons.append((tag, attributes))
        if tag == "input":
            self.fields[attributes["name"]] = attributes
        if tag == "a":
            self.links[urlsplit(attributes["href"]).path] = attributes


@pytest.mark.parametrize("path", ["/login", "/dang-nhap"])
@pytest.mark.parametrize("enabled", [(), ("google",), ("apple", "facebook", "google")])
def test_login_card_methods_preserve_availability_and_target(browser, monkeypatch, path, enabled):
    # Exercise the server's presentation states without starting a provider flow.
    monkeypatch.setattr(hd, "enabled_sign_ins", lambda: enabled)
    target = "/kham-pha?diem=hue"
    html = browser.get(path, query_string={"next": target}).get_data(as_text=True)
    parsed = SignInMethods()
    parsed.feed(html)
    assert "Chào mừng trở lại" in html and "hdvia-approved-login.css" in html
    assert html.index('data-sign-in="apple"') < html.index("Hoặc sử dụng email") < html.index('id="email"')
    assert [item["data-sign-in"] for _, item in parsed.buttons] == ["google", "facebook", "apple"]
    for tag, item in parsed.buttons:
        key = item["data-sign-in"]
        if key in enabled:
            assert tag == "a" and "disabled" not in item
            link = urlsplit(item["href"])
            assert not link.netloc and link.path == "/auth/" + key
            assert parse_qs(link.query) == {"mode": ["login"], "next": [target]}
        else:
            assert tag == "button" and item["type"] == "button" and "disabled" in item
            assert "href" not in item and "/auth/" + key not in parsed.links
    assert html.count('data-ui-en="Unavailable"') == 3 - len(enabled)
    assert parsed.fields["next"]["value"] == target
    assert parsed.fields["csrf_token"]["value"]
    assert parsed.fields["password"]["type"] == "password"
    assert parsed.fields["email"]["type"] == "email"
    for field in ("remember", "accept_policies", "accept_privacy"):
        assert parsed.fields[field]["type"] == "checkbox"
        assert "checked" not in parsed.fields[field] and "required" not in parsed.fields[field]
    assert "/quen-mat-khau" in parsed.links
    assert parse_qs(urlsplit(parsed.links["/dang-ky"]["href"]).query)["next"] == [target]
