from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
APP=(BASE/"app.py").read_text(encoding="utf-8")
BASE_HTML=(BASE/"templates/base.html").read_text(encoding="utf-8")

def test_admin_bootstrap_is_super_admin(monkeypatch):
    from uuid import uuid4
    from werkzeug.security import check_password_hash

    from app import _init_db_on_connection
    from persistent_db import PersistentConnection

    email = "bootstrap-test@example.invalid"
    password = uuid4().hex
    monkeypatch.setenv("HDVIA_ADMIN_EMAIL", email)
    monkeypatch.setenv("HDVIA_DEMO_ADMIN_PASSWORD", password)
    connection = PersistentConnection(":memory:", backend="sqlite")
    try:
        _init_db_on_connection(connection)
        admin = connection.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        assert (admin["role"], admin["trust_level"], admin["status"]) == ("SUPER_ADMIN", "L4", "ACTIVE")
        assert check_password_hash(admin["password_hash"], password)
    finally:
        connection.close()
    assert 'Nhatkhang@123' not in APP

def test_admin_has_full_permission_wildcard():
    assert '"ADMIN":{"*"}' in APP
    assert '"SUPER_ADMIN":{"*"}' in APP

def test_admin_management_routes_and_navigation():
    for route in ('/admin','/admin/users','/admin/guides','/admin/kho-du-lieu','/admin/kinh-nghiem','/admin/audit'):
        assert route in APP or route in BASE_HTML
    assert 'href="/quan-tri"' in BASE_HTML
    assert 'href="/quan-tri/thanh-vien"' in BASE_HTML
