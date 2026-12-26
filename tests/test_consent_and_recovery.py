"""Local flows only. No network requests, provider credentials or external DB."""
import re
import sqlite3
from unittest.mock import patch

import pytest
import app as hd
from persistent_db import PersistentConnection

EMAIL = "policy-qa@example.invalid"
ACCOUNT = dict(email=EMAIL, name="QA", password="local-only-fixture",
               accept_policies="1", accept_privacy="1")


@pytest.fixture
def local_app(monkeypatch, tmp_path):
    db = str(tmp_path / "test.sqlite")
    monkeypatch.setattr(hd, "db", lambda: PersistentConnection(db, backend="sqlite"))
    monkeypatch.setattr(hd, "database_url", lambda: "")
    monkeypatch.setattr(hd, "_runtime_initialized", True)
    monkeypatch.setitem(hd.app.config, "TESTING", True)
    monkeypatch.setitem(hd.app.config, "SECRET_KEY", "isolated-session")
    with patch.dict("os.environ", {}, clear=True):
        hd.init_db()
        yield hd.app, db


def submit(client, path, **fields):
    assert client.get(path).status_code == 200
    with client.session_transaction() as session:
        csrf = session["csrf_token"]
    return client.post(path, data=dict(fields, csrf_token=csrf))


def test_policy_labels_match_signup_and_explicit_login(local_app):
    app, db = local_app
    client = app.test_client()
    assert submit(client, "/dang-ky", **ACCOUNT).status_code == 302
    with sqlite3.connect(db) as conn:
        version, = conn.execute("SELECT terms_version FROM users WHERE email=?", (EMAIL,)).fetchone()
    assert version
    for path in ("/dieu-khoan", "/chinh-sach-rieng-tu", "/chinh-sach-du-lieu"):
        page = client.get(path).get_data(as_text=True)
        assert re.findall(r'(?:eyebrow">|Cập nhật:</strong> |Phiên bản hiển thị:</strong> )([^<]+)', page) == [version] * 3
    assert submit(app.test_client(), "/dang-nhap", **ACCOUNT).status_code == 302
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT detail FROM audit_logs WHERE action='POLICIES_ACCEPTED' ORDER BY id DESC LIMIT 1").fetchone() == (version,)


def test_social_signup_carries_displayed_version_without_network(local_app):
    app, _ = local_app
    client = app.test_client()
    with patch.object(hd, "provider_enabled", return_value=True):
        response = submit(client, "/dang-ky", provider="google",
                          accept_policies="1", accept_privacy="1")
    assert response.status_code == 302
    with client.session_transaction() as session:
        version = session["policies_version"]
    assert "Phiên bản hiển thị:</strong> " + version in client.get("/dieu-khoan").get_data(as_text=True)


def test_recovery_with_local_mailbox(local_app, monkeypatch):
    app, db = local_app
    assert submit(app.test_client(), "/dang-ky", **ACCOUNT).status_code == 302
    client = app.test_client()
    path = "/quen-mat-khau"
    assert "chưa được cấu hình" in client.get(path).get_data(as_text=True)
    monkeypatch.setenv("HDVIA_PASSWORD_RESET_ENABLED", "1")
    monkeypatch.setenv("HDVIA_RESEND_API_KEY", "mock-only")
    monkeypatch.setenv("HDVIA_RESET_FROM_EMAIL", "test@example.invalid")
    with patch("password_recovery.deliver", return_value=True) as mail:
        assert submit(client, path, operation="send", email=EMAIL).status_code == 302
        mail.assert_called_once()
        recipient, code = mail.call_args.args
    assert recipient == EMAIL
    assert submit(client, path, operation="verify", email=EMAIL, code=code,
                  password="changed-local-only").status_code == 302
    with sqlite3.connect(db) as conn:
        saved, = conn.execute("SELECT password_hash FROM users WHERE email=?", (EMAIL,)).fetchone()
        assert hd.check_password_hash(saved, "changed-local-only")
