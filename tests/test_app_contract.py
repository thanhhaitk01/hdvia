from pathlib import Path
import ast
ROOT=Path(__file__).resolve().parents[1]

def test_app_compiles_and_keeps_routes():
    src=(ROOT/'app.py').read_text(encoding='utf8'); ast.parse(src)
    for route in ['/','/journey','/api/v1/journey/analyze','/api/v1/weather','/api/v1/place-image','/api/v1/route','/health','/__version','/profile','/account/connections','/guide/apply','/admin/guides','/admin/audit','/kinh-nghiem','/kinh-nghiem/viet','/data-deletion','/data_deletion']:
        assert route in src

def test_feedback_and_knowledge_contracts_exist():
    src=(ROOT/'app.py').read_text(encoding='utf8')
    for x in ['/api/v1/journey/feedback','journey_feedback','knowledge_posts','knowledge.write','knowledge.read']:
        assert x in src

def test_beta_all_logged_in_user_permissions_include_core_features():
    src=(ROOT/'app.py').read_text(encoding='utf8')
    assert '"USER"' in src
    for p in ['journey.analyze','weather.read','destination.read','ai.assistant.use','ai.copilot.use','itinerary.optimize','knowledge.write']:
        assert p in src


def test_release_version_and_unified_destination_contract():
    root=Path(__file__).resolve().parents[1]
    version=(root/'VERSION').read_text(encoding='utf-8').strip()
    import re
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:\.\d+)?(?:-[a-zA-Z0-9.-]+)?",version)
    src=(root/'app.py').read_text(encoding='utf-8')
    assert 'HDVIA_RELEASE_VERSION=Path(BASE,"VERSION").read_text' in src
    for route in ('/health','/__version'):
        assert route in src
    assert 'f"HDVIA {HDVIA_RELEASE_VERSION}"' in src
    from flask import render_template
    from qa.workspace_layout_fixture import app as view_fixture
    with view_fixture.test_request_context('/'):
        html = render_template('home.html', user=None, version='qa')
    navigation = html.split('aria-label="Điều hướng chính"', 1)[1].split('</nav>', 1)[0]
    assert 'href="/tro-ly-huong-dan-vien"' in navigation
    assert '"/hanh-trinh"' in src
    assert 'Điểm đến & thông tin' not in html


def test_public_province_api_uses_current_catalog_not_historical_snapshot():
    src=(ROOT/'app.py').read_text(encoding='utf8')
    route=src.split('@app.get("/api/v1/provinces")',1)[1].split('@app.get("/api/v1/provinces/<slug>")',1)[0]
    assert 'PROVINCE_CATALOG_CURRENT' in route
    assert 'PROVINCES_CURRENT' in route
    assert 'VIETNAM_ADMIN_2026' in route
    assert 'PROVINCES_2025' not in route


def test_release_identity_is_exact_and_not_cached(monkeypatch):
    import app as hd
    expected = "a" * 40
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", expected)
    with hd.app.test_client() as client:
        response = client.get("/__version")
        assert response.status_code == 200
        body = response.get_json()
        assert body["commit"] == expected
        assert body["version"] == "HDVIA " + (ROOT/"VERSION").read_text(encoding="utf8").strip()
        assert set(body) == {"service", "version", "commit"}
        assert "no-store" in response.headers["Cache-Control"]
        monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "invalid")
        assert client.get("/__version").get_json()["commit"] == ""


def test_clean_application_bootstrap_never_calls_legacy_import():
    import ast
    src=(ROOT/"app.py").read_text(encoding="utf8")
    tree=ast.parse(src)
    init=next(n for n in tree.body if isinstance(n,ast.FunctionDef)
              and n.name=="_init_db_on_connection")
    forbidden={"core_seed","warehouse_seed","insert_missing_warehouse_records",
               "_legacy_warehouse_bootstrap_reference"}
    calls={n.func.id for n in ast.walk(init)
           if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)}
    assert not calls & forbidden
    # The historical helper cannot be used as a data import escape hatch.
    helper=next(n for n in tree.body if isinstance(n,ast.FunctionDef)
                and n.name=="_legacy_warehouse_bootstrap_reference")
    assert isinstance(helper.body[1],ast.Raise)


def test_clean_bootstrap_real_empty_database_and_restart(tmp_path,monkeypatch):
    import sqlite3
    from unittest.mock import Mock
    import app as hd
    from persistent_db import PersistentConnection
    monkeypatch.setenv("HDVIA_ADMIN_EMAIL","qa-fixture@example.invalid")
    monkeypatch.setenv("HDVIA_DEMO_ADMIN_PASSWORD","qa-fixture-only")
    for name in ("core_seed","warehouse_seed","insert_missing_warehouse_records"):
        monkeypatch.setattr(hd,name,Mock(side_effect=AssertionError("Retired data import")))
    path=str(tmp_path/"empty.sqlite")
    conn=PersistentConnection(path,backend="sqlite")
    try:
        hd._init_db_on_connection(conn)
        assert conn.execute("SELECT count(*) FROM warehouse_records").fetchone()[0]==0
        actor=conn.execute("SELECT id,role FROM users").fetchone()
        assert actor["role"]=="SUPER_ADMIN"
        assert conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0]>0
        conn.execute("INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) "
                     "VALUES(?,?,?,?,?,?)",("knowledge",'{"knowledge_id":"qa:fixture"}',
                     "DRAFT",actor["id"],"qa","qa"))
        conn.commit()
    finally:
        conn.close()
    conn=PersistentConnection(path,backend="sqlite")
    try:
        hd._init_db_on_connection(conn)
        rows=conn.execute("SELECT payload_json,status FROM warehouse_records").fetchall()
        assert [tuple(row) for row in rows]==[('{"knowledge_id":"qa:fixture"}',"DRAFT")]
        assert conn.execute("SELECT count(*) FROM users").fetchone()[0]==1
    finally:
        conn.close()
