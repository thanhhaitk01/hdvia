from pathlib import Path
import re

from test_admin_operational_status import _client, _token, hdvia  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf-8")
PROFILE = (ROOT / "templates" / "profile.html").read_text(encoding="utf-8")
COMMUNITY = (ROOT / "templates" / "community.html").read_text(encoding="utf-8")


def test_identity_profile_state_is_authoritative_for_pending_and_verified_accounts():
    profile_route = APP.split('def profile():', 1)[1].split('@app.get("/thong-bao")', 1)[0]
    assert re.search(r'identity\s*=\s*c\.execute\("SELECT \* FROM user_identity_profiles WHERE user_id=\?"', profile_route)
    assert "at = identity.account_type if identity else 'TRAVELER'" in PROFILE
    assert "vs = identity.verification_status if identity else 'UNVERIFIED'" in PROFILE
    assert "Hồ sơ HDV · Đang chờ duyệt" in PROFILE
    assert "Hồ sơ Đối tác · Đang chờ duyệt" in PROFILE


def test_public_community_does_not_expose_private_email():
    assert "SELECT u.id,u.name,u.role,u.status,u.created_at,p.account_type,p.verification_status" in APP
    assert "u.email LIKE" not in APP
    assert 'href="/cong-dong/{{u.id}}"' in COMMUNITY


def test_session_version_invalidates_old_sessions_after_privilege_change():
    assert 'session["session_version"]' in APP
    assert "actual_version == expected_version" in APP
    assert "session_version=session_version+1" in APP


def test_rejected_or_more_info_guide_is_downgraded_and_identity_synced(hdvia):
    connection = hdvia.db()
    try:
        connection.execute("UPDATE users SET role='GUIDE',trust_level='L3' WHERE id=3")
        connection.execute("""INSERT INTO user_identity_profiles(user_id,account_type,verification_status)
            VALUES(3,'GUIDE','VERIFIED')""")
        app_id = connection.execute("""INSERT INTO guide_applications(
            user_id,card_number,card_type,card_image,status,created_at)
            VALUES(3,'QA-001','QA','','APPROVED',?)""", (hdvia.now(),)).lastrowid
        connection.commit()
    finally:
        connection.close()

    admin = _client(hdvia, 2)
    url = f"/admin/guides/{app_id}"
    for action, previous, state, version in (
        ("NEED_MORE_INFORMATION", "APPROVED", "PENDING", 2),
        ("REJECT", "NEED_MORE_INFORMATION", "REJECTED", 3),
    ):
        response = admin.post(url, data={"csrf_token": _token(hdvia, 2), "action": action,
                                         "review_status": previous})
        assert response.status_code == 302
        connection = hdvia.db()
        try:
            row = connection.execute("""SELECT role,trust_level,verification_status,session_version
                FROM users JOIN user_identity_profiles ON users.id=user_id WHERE users.id=3""").fetchone()
            assert tuple(row) == ("USER", "L1", state, version)
        finally:
            connection.close()


def test_admin_cannot_manually_bypass_verification_for_guide_or_partner():
    start = APP.index("def admin_user_identity(")
    end = APP.index('@app.post("/admin/kinh-nghiem/', start)
    block = APP[start:end]
    assert 'if verification == "VERIFIED" else "USER"' in block
    assert "status='ACTIVE' AND role NOT IN ('ADMIN','SUPER_ADMIN')" in block
    assert "changed.rowcount != 1" in block
    assert block.index("changed.rowcount") < block.index("INSERT INTO user_identity_profiles")


def test_ai_connect_uses_verified_effective_role_not_raw_user_role():
    start = APP.index("def ai_connect_guard(")
    end = APP.index("def permission_required(", start)
    guard = APP[start:end]
    assert "role=effective_role(u)" in guard
    assert 'PERMISSIONS.get(role,set())' in guard
    assert 'PERMISSIONS.get(u["role"],set())' not in guard


def test_effective_role_requires_verified_account_type_to_match_role():
    start = APP.index("def effective_role(")
    end = APP.index("def establish_session(", start)
    block = APP[start:end]
    assert 'role == "GUIDE" and account_type != "GUIDE"' in block
    assert 'role == "PARTNER" and account_type not in {"TOUR_OPERATOR","TRANSPORT","HOTEL","RESTAURANT","SHOPPING"}' in block


def test_admin_role_change_requires_matching_verified_business_identity():
    start = APP.index("def admin_user_update(")
    end = APP.index("@app.get(\"/admin/kho-du-lieu-8\")", start)
    block = APP[start:end]
    assert "account_type='GUIDE'" in block
    assert "account_type IN ('TOUR_OPERATOR','TRANSPORT','HOTEL','RESTAURANT','SHOPPING')" in block
    assert "Nhóm nghiệp vụ không khớp hoặc hồ sơ chưa VERIFIED" in block


def test_data_acquisition_admin_checks_use_effective_role():
    start = APP.index("def data_acquisition_fetch(")
    end = APP.index("@app.get(\"/api/v1/data-warehouse/<kind>\")", start)
    block = APP[start:end]
    import ast
    tree = ast.parse(block)
    routes = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    assert {node.name for node in routes} == {
        "data_acquisition_fetch", "data_acquisition_google_search",
        "tour_reference_observations_ingest", "tour_reference_collect_page",
        "tour_reference_observations_list", "tour_reference_review_preview",
    }
    for node in routes:
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
            first = node.body[1]
        assert isinstance(first, ast.If), node.name
        test = ast.unparse(first.test)
        assert "effective_role(current_user()) not in" in test, node.name
        assert "'ADMIN'" in test and "'SUPER_ADMIN'" in test, node.name
        assert isinstance(first.body[0], ast.Return), node.name
        assert ast.unparse(first.body[0].value).endswith(", 403)"), node.name
    assert 'current_user().get("role")' not in block


def test_manual_identity_and_role_change_fail_closed(tmp_path, monkeypatch):
    import sqlite3
    import app as hdvia_app
    path = tmp_path / "identities.sqlite"
    def connect():
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        return conn
    conn = connect()
    conn.executescript("""
        CREATE TABLE users(id INTEGER PRIMARY KEY, role TEXT, status TEXT, session_version INTEGER);
        CREATE TABLE user_identity_profiles(user_id INTEGER PRIMARY KEY, account_type TEXT,
            verification_status TEXT, verified_at TEXT, verified_by INTEGER, note TEXT);
        INSERT INTO users VALUES(1,'SUPER_ADMIN','ACTIVE',1);
        INSERT INTO users VALUES(2,'USER','DELETED',5);
        INSERT INTO users VALUES(3,'USER','SUSPENDED',3);
        INSERT INTO users VALUES(4,'USER','ACTIVE',1);
        INSERT INTO users VALUES(5,'USER','ACTIVE',1);
        INSERT INTO user_identity_profiles VALUES(4,'GUIDE','PENDING',NULL,NULL,'');
        INSERT INTO user_identity_profiles VALUES(5,'HOTEL','VERIFIED',NULL,NULL,'');
    """)
    conn.commit()
    conn.close()
    monkeypatch.setattr(hdvia_app, "db", connect)
    monkeypatch.setattr(hdvia_app, "current_user", lambda: {"id":1,"role":"SUPER_ADMIN"})
    monkeypatch.setattr(hdvia_app, "require_csrf", lambda: True)
    monkeypatch.setattr(hdvia_app, "log", lambda *a, **kw: None)
    monkeypatch.setattr(hdvia_app, "flash", lambda *a, **kw: None)
    for user_id in (1,2,3,99):
        with hdvia_app.app.test_request_context("/admin/users/identity", method="POST",
                data={"account_type":"GUIDE","verification_status":"VERIFIED"}):
            assert hdvia_app.admin_user_identity(user_id)[1] == 403
    for user_id, role, status, code in [(2,"USER","ACTIVE",403),(4,"GUIDE","ACTIVE",403),
                                      (5,"GUIDE","ACTIVE",403),(99,"USER","ACTIVE",404),
                                      (1,"SUPER_ADMIN","SUSPENDED",400)]:
        with hdvia_app.app.test_request_context("/admin/users/update", method="POST",
                data={"role":role,"status":status}):
            assert hdvia_app.admin_user_update(user_id)[1] == code
    conn = connect()
    assert [tuple(r) for r in conn.execute("SELECT * FROM users ORDER BY id")] == [
        (1,"SUPER_ADMIN","ACTIVE",1),(2,"USER","DELETED",5),(3,"USER","SUSPENDED",3),
        (4,"USER","ACTIVE",1),(5,"USER","ACTIVE",1)]
    assert conn.execute("SELECT COUNT(*) FROM user_identity_profiles").fetchone()[0] == 2
    conn.close()
    with hdvia_app.app.test_request_context("/admin/users/identity", method="POST",
            data={"account_type":"GUIDE","verification_status":"VERIFIED"}):
        assert hdvia_app.admin_user_identity(4).status_code == 302
    conn = connect()
    assert tuple(conn.execute("SELECT role,session_version FROM users WHERE id=4").fetchone()) == ("GUIDE",2)
    assert tuple(conn.execute("SELECT account_type,verification_status FROM user_identity_profiles WHERE user_id=4").fetchone()) == ("GUIDE","VERIFIED")
    conn.close()
