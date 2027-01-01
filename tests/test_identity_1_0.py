"""HDVIA 1.0 identity checks on synthetic SQLite, with no provider traffic."""
from time import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from authlib.integrations.flask_client import OAuth
from flask import Flask
from joserfc import jwt
from joserfc.jwk import RSAKey

import app as hd
import oauth as identities
from test_release_auth import site


ORIGIN = "https://hdvia.vn"


@pytest.fixture
def browser(monkeypatch, site):
    from flask import render_template
    monkeypatch.setattr(hd, "render_template", render_template)
    monkeypatch.setenv("HDVIA_ALLOWED_HOSTS", "hdvia.vn,www.hdvia.vn")
    registry = OAuth()
    monkeypatch.setattr(identities, "oauth", registry)
    monkeypatch.setattr(hd, "oauth", registry)
    for name in identities.PROVIDERS:
        for suffix in ("_CLIENT_ID", "_CLIENT_SECRET"):
            monkeypatch.delenv(name.upper() + suffix, raising=False)
    identities.init_oauth(Flask("isolated-identity"))
    return hd.app.test_client()


def configured(monkeypatch):
    for name in ("APPLE", "GOOGLE", "FACEBOOK"):
        monkeypatch.setenv(name + "_CLIENT_ID", "test.only.invalid")
        monkeypatch.setenv(name + "_CLIENT_SECRET", uuid4().hex)
    # Keep Authlib's registry scoped to this fixture.
    identities.init_oauth(Flask("offline-identity"))
    return identities.oauth.create_client("apple")


def test_free_registration_and_email_login(browser, site):
    page = browser.get("/dang-ky").get_data(as_text=True)
    assert "HDVIA 1.0 miễn phí" in page and "Đối tác" not in page
    assert 'value="partner"' not in page and 'value="guide"' in page
    assert 'id="register-apple"' not in page
    login = browser.get("/dang-nhap", base_url=ORIGIN).get_data(as_text=True)
    assert 'type="email"' in login and "social-apple" not in login
    email = "test-signin@example.invalid"
    pw = uuid4().hex
    with browser.session_transaction() as state:
        token = state["csrf_token"]
    form = dict(name="Test", email=email, password=pw, role="user", csrf_token=token,
                accept_policies="1", accept_privacy="1")
    assert browser.post("/register", data=form).status_code == 302
    page = browser.get("/profile").get_data(as_text=True)
    assert "HDVIA 1.0 miễn phí" in page and "xac-minh-doi-tac" not in page
    browser.get("/logout")
    browser.get("/login")
    with browser.session_transaction() as state:
        token = state["csrf_token"]
    assert browser.post("/login", data=dict(email=email, password=pw, csrf_token=token)).status_code == 302
    with browser.session_transaction() as state:
        assert site.row(state["uid"])["role"] == "USER"
    assert browser.get("/admin").status_code == 403


def test_directory_hides_partner_businesses_but_keeps_staff_access(browser, site):
    site.query("INSERT INTO users(id,name,email,role,created_at) VALUES (4,'FixtureCo','p@example.invalid','PARTNER',?)",(hd.now(),))
    site.query("INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(4,'TOUR_OPERATOR','VERIFIED')")
    member = site.client(1)
    for path in ("/cong-dong", "/cong-dong?type=TOUR_OPERATOR", "/cong-dong?q=FixtureCo"):
        page = member.get(path).get_data(as_text=True)
        assert "<h3>FixtureCo</h3>" not in page and "TOUR_OPERATOR" not in page and "Đối tác" not in page
    assert "FixtureCo" in site.client(2).get("/cong-dong").get_data(as_text=True)
    assert "Đối tác" in site.client(4).get("/profile").get_data(as_text=True)
    assert site.row(4)["role"] == "PARTNER"


def test_buttons_follow_real_configuration_and_https(browser, monkeypatch):
    monkeypatch.setenv("APPLE_CLIENT_ID", "test.only.invalid")
    identities.init_oauth(Flask("unconfigured"))
    assert not identities.provider_enabled("apple")
    configured(monkeypatch)
    for prefix, path in (('id="register-', "/dang-ky"), ('class="social-', "/dang-nhap")):
        html = browser.get(path, base_url=ORIGIN).get_data(as_text=True)
        for provider in ("google","facebook","apple"):
            assert prefix + provider in html
        for origin in ("http://hdvia.vn", "https://another.example.invalid"):
            assert prefix + "apple" not in browser.get(path, base_url=origin).get_data(as_text=True)
    assert browser.get("/auth/apple?mode=login", base_url="http://hdvia.vn").location.endswith("/dang-nhap")
    assert browser.get("/auth/apple?mode=register", base_url=ORIGIN).location.startswith("/dang-ky")


def _start(browser, command="/auth/apple?mode=login"):
    redirect = browser.get(command, base_url=ORIGIN)
    auth = urlsplit(redirect.location)
    assert auth.scheme == "https" and auth.netloc == "appleid.apple.com"
    params = parse_qs(auth.query)
    assert params["response_type"] == ["code"] and params["response_mode"] == ["query"]
    assert params["redirect_uri"] == [ORIGIN + "/auth/apple/callback"] and "scope" not in params
    return params["state"][0], params["nonce"][0]


def _reply(client, browser, monkeypatch, state, nonce, *, wrong_key=False, **changes):
    signing_key = RSAKey.generate_key(2048, private=True)
    monkeypatch.setattr(client, "fetch_jwk_set", lambda **kw: {"keys": [signing_key.as_dict(private=False)]})
    now = int(time())
    claims = {"iss": identities.APPLE_ISSUER, "aud":client.client_id,"nonce":nonce,"sub":"opaque-test-id",
              "iat":now, "exp":now+300, "email":"user2@example.invalid", "email_verified":True}
    claims.update(changes)
    token = jwt.encode({"alg":"RS256"}, claims, RSAKey.generate_key(2048, private=True) if wrong_key else signing_key)
    fetch = Mock(return_value={"id_token":token,"access_token":"synthetic-test-only"})
    monkeypatch.setattr(client, "fetch_access_token", fetch)
    response = browser.get("/auth/apple/callback", base_url=ORIGIN,query_string={"state":state,"code":"test"})
    return response, fetch


def test_identity_only_signed_apple_registration_then_login(browser,site,monkeypatch):
    client = configured(monkeypatch)
    browser.get("/register?provider=apple", base_url=ORIGIN)
    with browser.session_transaction(base_url=ORIGIN) as state:
        csrf = state["csrf_token"]
    form = dict(csrf_token=csrf, provider="apple", role="partner", accept_policies="1", accept_privacy="1")
    start = browser.post("/register",base_url=ORIGIN,data=form)
    state, nonce = _start(browser,start.location)
    result, fetch = _reply(client, browser,monkeypatch,state,nonce)
    assert result.location == "/tai-khoan"
    fetch.assert_called_once()
    with browser.session_transaction(base_url=ORIGIN) as state:
        uid = state["uid"]
        assert not any(k.startswith(("oauth_", "_state_apple")) for k in state)
    assert uid != 2 and site.row(uid)["role"]=="USER" and site.row(uid)["terms_accepted_at"]
    assert site.query("SELECT user_id FROM social_accounts WHERE provider='apple'")==[{"user_id":uid}]
    browser.get("/logout",base_url=ORIGIN)
    state, nonce = _start(browser,"/auth/apple?mode=login&next=//outside.invalid")
    result, _ = _reply(client, browser,monkeypatch,state,nonce)
    assert result.location == "/tai-khoan"
    with browser.session_transaction(base_url=ORIGIN) as state:
        assert state["uid"] == uid


@pytest.mark.parametrize("change",["state","nonce","issuer","audience","signature","expired","unknown"])
def test_apple_denies_invalid_or_unlinked_identity(browser,site,monkeypatch,change):
    client = configured(monkeypatch)
    state, nonce = _start(browser)
    if change != "unknown":
        site.query("INSERT INTO social_accounts(user_id,provider,provider_user_id,created_at,last_login_at) VALUES(1,'apple','opaque-test-id',?,?)", (hd.now(),hd.now()))
    patch = {"issuer":{"iss":"https://invalid.example"}, "audience":{"aud":"not-this-site"},
             "expired":{"exp":1}}.get(change,{})
    response, fetch = _reply(client,browser,monkeypatch,"bad" if change=="state" else state,
                             "bad" if change=="nonce" else nonce, wrong_key=change=="signature", **patch)
    if change=="state":
        fetch.assert_not_called()
    else:
        fetch.assert_called_once()
    assert response.location.startswith("/dang-nhap")
    with browser.session_transaction(base_url=ORIGIN) as saved:
        assert "uid" not in saved and not any(k.startswith(("oauth_", "_state_apple")) for k in saved)
    if change == "unknown":
        assert site.query("SELECT * FROM social_accounts")==[]


def test_translated_controls_keep_distinct_consent_links(browser):
    from html.parser import HTMLParser

    class LinkCheck(HTMLParser):
        def __init__(self):
            super().__init__()
            self.links = {}
            self.inputs = {}

        def handle_starttag(self, tag, attrs):
            data = dict(attrs)
            if tag == "a" and data.get("target") == "_blank":
                self.links[data["href"]] = data
            if tag == "input":
                self.inputs[data.get("name")] = data

    for path in ("/dang-nhap","/dang-ky"):
        page = browser.get(path).get_data(as_text=True)
        check = LinkCheck()
        check.feed(page)
        assert check.inputs["password"]["data-placeholder-en"]
        for target, label in (("/dieu-khoan","Terms of Use"),("/chinh-sach-rieng-tu","Privacy Policy"),
                              ("/chinh-sach-du-lieu","Data Use Policy")):
            assert check.links[target]["data-ui-en"] == label
            assert check.links[target]["rel"] == "noopener"
        for key in ("accept_policies","accept_privacy"):
            assert ("required" in check.inputs[key]) == (path == "/dang-ky")
        if path == "/dang-nhap":
            assert 'data-aria-en="Show password"' in page
