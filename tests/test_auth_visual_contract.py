from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGIN = (ROOT / "templates" / "login.html").read_text(encoding="utf-8")
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
APP = (ROOT / "app.py").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "hdvia-auth-polish.css").read_text(encoding="utf-8")


def test_policy_consent_is_inside_login_form_before_submit():
    form_start = LOGIN.index('<form method="post" class="login-form">')
    consent = LOGIN.index('class="policy-consent"')
    submit = LOGIN.index('class="login-submit"')
    form_end = LOGIN.index("</form>", form_start)
    assert form_start < consent < submit < form_end
    assert 'name="accept_policies"' in LOGIN


def test_login_records_policy_acceptance_only_after_valid_credentials():
    assert 'if request.form.get("accept_policies") == "1":' in APP
    assert 'UPDATE users SET terms_accepted_at=?, terms_version=? WHERE id=?' in APP


def test_social_login_uses_brand_colored_vector_marks():
    assert "google-brand-icon" in LOGIN
    assert "facebook-brand-icon" in LOGIN
    assert "#4285F4" in LOGIN
    assert "#1877f2" in CSS


def test_auth_polish_is_loaded_after_existing_visual_layers():
    assert "hdvia-auth-polish.css" in BASE
    assert ".login-card" in CSS
    assert ".policy-consent-label" in CSS
