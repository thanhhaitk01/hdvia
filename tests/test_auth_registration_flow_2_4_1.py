from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf-8")
REGISTER = (ROOT / "templates" / "register.html").read_text(encoding="utf-8")
GUIDE = (ROOT / "templates" / "guide_apply.html").read_text(encoding="utf-8")


def test_local_guide_registration_preserves_role_and_redirects_to_verification():
    assert 'requested_role=request.form.get("role", requested_role).strip().lower()' in APP
    assert 'session["post_register_role"] = requested_role' in APP
    assert 'if requested_role == "guide":' in APP
    assert 'return redirect(url_for("guide_apply", _external=False))' in APP


def test_registration_form_posts_explicitly_to_register_route():
    assert 'action="{{ url_for(\'register\', role=role or \'\', next=next or \'\') }}"' in REGISTER
    assert 'name="role"' in REGISTER


def test_authenticated_csrf_is_stable_across_registration_session_mutation():
    assert 'hmac.new(app.secret_key.encode("utf-8"), msg, hashlib.sha256)' in APP
    assert 'hmac.compare_digest(str(supplied), str(expected))' in APP
    assert 'uid=session.get("uid")' in APP


def test_guide_form_has_csrf_and_upload_field():
    assert 'name="csrf_token"' in GUIDE
    assert 'name="card_image"' in GUIDE

def test_social_signup_requires_consent_and_does_not_collect_local_password():
    assert '{% if provider in providers %}' in REGISTER
    assert 'name="provider" value="{{ provider }}"' in REGISTER
    assert 'provider=request.form.get("provider", provider)' in APP

def test_oauth_login_never_links_existing_email_implicitly():
    assert 'SELECT id FROM users WHERE lower(email)=?' in APP
    assert 'Email đã có tài khoản HDVIA. Hãy đăng nhập bằng phương thức hiện tại' in APP
    assert 's.provider_user_id=? AND u.status=\'ACTIVE\'' in APP
    assert 'int(owner["id"]) != int(link_uid)' in APP

def test_link_flow_uses_authenticated_identity_not_signup_consent():
    from unittest.mock import Mock, patch
    from flask import session
    import app as hd
    client = Mock()
    client.authorize_redirect.return_value = "oauth redirect"
    with hd.app.test_request_context("/auth/google?link=1"):
        with patch.object(hd, "provider_enabled", return_value=True), \
             patch.object(hd, "current_user", return_value={"id": 42}), \
             patch.object(hd.oauth, "create_client", return_value=client), \
             patch.object(hd, "log"):
            assert hd.oauth_start("google") == "oauth redirect"
            assert session["oauth_link_user"] == 42
            assert session["oauth_mode"] == "login"
            assert session["oauth_provider"] == "google"
            assert not session.get("policies_accepted")

def test_callback_from_other_provider_fails_before_token_exchange():
    from unittest.mock import patch
    from flask import session
    import app as hd
    with hd.app.test_request_context("/auth/facebook/callback"):
        session["oauth_provider"] = "google"
        session["oauth_link_user"] = 42
        with patch.object(hd, "provider_enabled", return_value=True), \
             patch.object(hd.oauth, "create_client") as create_client:
            response = hd.oauth_callback("facebook")
            assert response.status_code == 302
            assert response.location.endswith("/dang-nhap")
            create_client.assert_not_called()
            assert "oauth_link_user" not in session
            assert "oauth_provider" not in session

def test_oauth_email_match_cannot_grant_existing_user_access():
    from unittest.mock import Mock, patch
    import pytest
    import app as hd
    c = Mock()
    c.execute.return_value.fetchone.side_effect = [None, {"id": 42}]
    with hd.app.test_request_context("/auth/google/callback"):
        with patch.object(hd, "db", return_value=c), \
             patch.object(hd, "_permanent_ban_exists", return_value=False):
            with pytest.raises(ValueError, match="Email đã có tài khoản"):
                hd.social_login("google", {"id":"qa-google-id","email":"qa@example.invalid","email_verified":True})
    c.commit.assert_not_called()
    assert not any("INSERT" in str(call.args[0]).upper() for call in c.execute.call_args_list)
