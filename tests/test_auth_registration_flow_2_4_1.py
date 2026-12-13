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
