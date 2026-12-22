"""Release B2 on disposable PostgreSQL, using a separate authenticated runtime login."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
import os
import subprocess
from threading import Barrier
import time
from uuid import uuid4

import pytest
from psycopg import Error, connect, sql
from psycopg.conninfo import make_conninfo
from werkzeug.security import generate_password_hash

from persistent_db import PersistentConnection
from runtime_db_contract import (
    B2_VERSION, CHAMPIONSHIP_TABLES, ROLE, ROOT, RuntimeDatabaseHold, bootstrap_fingerprint,
)
from runtime_db_migrate import migrate, verify_acl
from test_knowledge_ledger_postgres import postgres_dsn  # noqa: F401
from web_schema import create_web_schema, seed_role_permissions

LAUNCH = "2026-12-20T20:00:00+07:00"


def _owner(dsn):
    return PersistentConnection(dsn, backend="postgres")


def _new_db(dsn):
    dbname = "hdvia_b2_" + uuid4().hex
    with connect(make_conninfo(dsn, dbname="postgres"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    return make_conninfo(dsn, dbname=dbname), dbname


def _drop_db(dsn, dbname):
    with connect(make_conninfo(dsn, dbname="postgres"), autocommit=True) as c:
        c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(dbname)))


def _prepare_runtime_login(dsn):
    password = os.environ.get("HDVIA_QA_POSTGRES_PASSWORD")
    if password:
        with connect(dsn) as owner:
            owner.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(ROLE), sql.Literal(password)))
    return make_conninfo(dsn, user=ROLE)


def _timestamp():
    return "2026-12-19T10:00:00Z"


def _marker(c):
    return c.execute("SELECT fingerprint,completed_at FROM public.hdvia_runtime_bootstrap WHERE name='warehouse'").fetchone()


def _foundation_7_plus_6(dsn, password):
    # Reconstruct the documented clean 7+6 shape with one synthetic admin.
    # The knowledge SQL subset has already run in the common isolated fixture.
    c = _owner(dsn)
    try:
        create_web_schema(c, now=_timestamp)
        seed_role_permissions(c)
        for number in ("004", "005"):
            path, = (ROOT / "migrations").glob(number + "_*.sql")
            statement = path.read_text()
            if number == "005" and c.raw.execute("SELECT 1 FROM pg_roles WHERE rolname='hdvia_production_reader'").fetchone():
                statement = statement[statement.index("GRANT USAGE"):]
            c.raw.execute(statement)
        c.raw.execute("""CREATE TABLE hdvia_runtime_bootstrap(
            name TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,completed_at TEXT NOT NULL)""")
        c.raw.execute("INSERT INTO hdvia_runtime_bootstrap VALUES('warehouse',%s,%s)", ("a" * 64, _timestamp()))
        c.raw.execute("""INSERT INTO users(name,email,password_hash,role,trust_level,created_at)
            VALUES('Isolated QA admin','b2-admin@example.invalid',%s,'SUPER_ADMIN','L4',%s)""",
                      (generate_password_hash(password), _timestamp()))
        c.raw.execute("INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(1,'SUPER_ADMIN','VERIFIED')")
        c.commit()
    finally:
        c.close()


def _migrate(dsn, mode="delta", launch_at=LAUNCH):
    owner = _owner(dsn)
    try:
        return migrate(owner, mode=mode, launch_at=launch_at)
    finally:
        owner.close()


def _denied(conn, statement):
    with pytest.raises(Error) as result:
        conn.execute(statement)
    assert result.value.sqlstate == "42501"


def test_b2_owner_delta_atomic_and_idempotent(postgres_dsn, monkeypatch):
    import runtime_db_migrate as migration

    password = uuid4().hex
    _foundation_7_plus_6(postgres_dsn, password)
    with connect(postgres_dsn) as c:
        before = c.execute("SELECT * FROM users").fetchone()
        assert c.execute("SELECT count(*) FROM schema_migrations").fetchone() == (7,)
        assert c.execute("SELECT to_regclass('public.championship_settings')").fetchone() == (None,)

    # Force the final ACL verification to fail after the schema and grants.
    # The old marker, app tables and ACL stay in the same transaction.
    with monkeypatch.context() as m:
        def reject(_connection):
            raise RuntimeDatabaseHold("QA_ROLLBACK")
        m.setattr(migration, "verify_acl", reject)
        with pytest.raises(RuntimeDatabaseHold, match="QA_ROLLBACK"):
            _migrate(postgres_dsn)
    with connect(postgres_dsn) as c:
        assert _marker(c) == ("a" * 64, _timestamp())
        assert c.execute("SELECT to_regclass('public.championship_settings')").fetchone() == (None,)
        assert c.execute("SELECT count(*) FROM schema_migrations").fetchone() == (7,)

    barrier = Barrier(3)
    def run(_):
        barrier.wait(timeout=10)
        return _migrate(postgres_dsn)

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert list(pool.map(run, range(3))) == [bootstrap_fingerprint()] * 3
    with connect(postgres_dsn) as c:
        after = _marker(c)
        assert after[0] != "a" * 64
        assert c.execute("SELECT * FROM users").fetchone() == before
        assert c.execute("SELECT count(*) FROM schema_migrations").fetchone() == (8,)
        assert c.execute("SELECT count(*) FROM schema_migrations WHERE version=%s", (B2_VERSION,)).fetchone() == (1,)
        assert c.execute("SELECT ready FROM hdvia_knowledge.ledger_version").fetchone() == (False,)
        assert c.execute("SELECT count(*) FROM warehouse_records").fetchone() == (0,)
        for table in CHAMPIONSHIP_TABLES:
            count = c.execute(sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table))).fetchone()[0]
            assert count == (1 if table == "championship_settings" else 0)
    assert _migrate(postgres_dsn, launch_at="2029-01-01T00:00:00+07:00") == after[0]
    with connect(postgres_dsn) as c:
        assert _marker(c) == after
        assert c.execute("SELECT setting_value FROM championship_settings").fetchone() == (LAUNCH,)
    with pytest.raises(RuntimeDatabaseHold, match="GENESIS_NOT_EMPTY"):
        _migrate(postgres_dsn, "genesis")


def test_b2_genesis_and_real_runtime_denials(postgres_dsn):
    fresh, name = _new_db(postgres_dsn)
    try:
        assert _migrate(fresh, "genesis") == bootstrap_fingerprint()
        c = _owner(fresh)
        try:
            verify_acl(c)
            c.raw.execute("CREATE TABLE public.b2_acl_probe(id integer)")
            c.commit()
        finally:
            c.close()
        with connect(_prepare_runtime_login(fresh), autocommit=True) as runtime:
            assert runtime.execute("SELECT current_user,session_user").fetchone() == (ROLE, ROLE)
            runtime.execute("INSERT INTO users(name,email,created_at) VALUES('QA','new@example.invalid','qa')")
            runtime.execute("INSERT INTO audit_logs(action,created_at) VALUES('QA','qa')")
            assert runtime.execute("SELECT action FROM audit_logs").fetchone() == ("QA",)
            for statement in (
                "CREATE TABLE public.b2_denied(id integer)", "CREATE TEMP TABLE b2_denied(id integer)",
                "CREATE SCHEMA b2_denied", "DROP TABLE public.b2_acl_probe",
                "ALTER TABLE public.b2_acl_probe ADD COLUMN denied int", "TRUNCATE public.users",
                "UPDATE hdvia_runtime_bootstrap SET fingerprint='denied'",
                "DELETE FROM schema_migrations", "INSERT INTO role_permissions(role,permission) VALUES('QA','QA')",
                "UPDATE audit_logs SET action='denied'", "DELETE FROM audit_logs",
                "SELECT * FROM hdvia_knowledge.current_claim", "UPDATE hdvia_knowledge.ledger_version SET ready=true",
                "SET ROLE hdvia_production_reader", "ALTER ROLE hdvia_runtime CREATEDB",
                "UPDATE championship_settings SET setting_value='denied'",
                "SELECT started_at FROM hdvia_native_automation_tick",
                "SELECT finished_at FROM hdvia_native_automation_tick",
                "INSERT INTO hdvia_native_automation_tick(slot,status,started_at) VALUES(0,'STARTED',now())",
                "UPDATE hdvia_native_automation_tick SET status='HOLD_RECONCILE'",
                "DELETE FROM hdvia_native_automation_tick",
            ):
                _denied(runtime, statement)
    finally:
        _drop_db(postgres_dsn, name)


def test_b2_application_identity_swap_and_real_http(postgres_dsn, monkeypatch, tmp_path):
    import app as hd
    import championship

    assert os.environ.get("HDVIA_AUTOMATION_STOP") == "1"
    password = uuid4().hex
    _foundation_7_plus_6(postgres_dsn, password)
    _migrate(postgres_dsn)
    runtime_dsn = _prepare_runtime_login(postgres_dsn)
    monkeypatch.setenv("HDVIA_RUNTIME_DATABASE_URL", runtime_dsn)
    monkeypatch.setattr(hd.app, "secret_key", uuid4().hex)
    monkeypatch.setenv("HDVIA_PRIVATE_REPORTS_ENABLED", "1")

    clock = [datetime.fromisoformat("2026-12-20T19:59:00+07:00")]
    monkeypatch.setattr(championship, "local_now", lambda: clock[0])
    paths = (
        "/", "/tro-ly-huong-dan-vien", "/hanh-trinh", "/hoi-hdvia", "/kham-pha", "/thuyet-minh", "/tac-nghiep",
        "/kho-nghe", "/thong-tin/hoi-an", "/quy-chuan", "/tai-khoan", "/quan-tri",
    )
    barrier = Barrier(5)
    def landing(_):
        barrier.wait(timeout=10)
        return hd.app.test_client().get("/kho-nghe/thi-kien-thuc").status_code
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(landing, range(5))) == [200] * 5

    client = hd.app.test_client()
    assert client.get("/quan-tri").status_code == 403
    assert client.get("/dang-nhap").status_code == 200
    with client.session_transaction() as session:
        token = session["csrf_token"]
    response = client.post("/dang-nhap", data={
        "email": "b2-admin@example.invalid", "password": password, "csrf_token": token,
    })
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session["uid"] == 1
    for path in paths + (
        "/quan-tri/thanh-vien", "/quan-tri/huong-dan-vien", "/quan-tri/doi-tac", "/quan-tri/xac-minh",
        "/quan-tri/phan-quyen", "/quan-tri/kho-du-lieu", "/quan-tri/hoc-hoi-cap-nhat", "/quan-tri/ket-noi",
        "/quan-tri/khoa-api", "/quan-tri/kiem-duyet-kho-nghe", "/quan-tri/nhat-ky", "/quan-tri/bao-loi",
        "/cong-dong", "/tro-ly-ai",
    ):
        assert client.get(path, follow_redirects=True).status_code == 200, path
    assert client.get("/api/v1/auth/persistence").json["backend"] == "postgres"
    from PIL import Image

    applicant = hd.app.test_client()
    applicant.get("/dang-ky")
    with applicant.session_transaction() as session:
        signup_token = session["csrf_token"]
    assert applicant.post("/dang-ky", data={"csrf_token": signup_token, "accept_policies": "1", "accept_privacy": "1",
        "role": "guide", "name": "QA Guide", "email": "b2-guide@example.invalid", "password": password}).status_code == 302
    with applicant.session_transaction() as session:
        applicant_id = session["uid"]
    with hd.app.test_request_context():
        hd.session["uid"] = applicant_id
        applicant_token = hd.csrf_token()
    image = BytesIO()
    Image.new("RGB", (80, 32), "navy").save(image, "PNG")
    image.seek(0)
    upload = applicant.post("/tai-khoan/xac-minh-huong-dan-vien", data={"csrf_token": applicant_token,
        "card_number": "B2-QA-01", "card_type": "Nội địa", "card_image": (image, "qa.png")})
    assert upload.status_code == 302 and upload.location == "/tai-khoan"
    with connect(runtime_dsn) as runtime:
        card_id, = runtime.execute("SELECT id FROM guide_applications WHERE user_id=%s", (applicant_id,)).fetchone()
    monkeypatch.setattr(hd, "UPLOAD", str(tmp_path / "other-worker"))
    card_path = f"/quan-tri/huong-dan-vien/{card_id}/anh"
    assert applicant.get(card_path).status_code == 403
    private_image = client.get(card_path)
    assert private_image.status_code == 200 and private_image.mimetype == "image/jpeg"
    assert private_image.headers["Cache-Control"] == "private, no-store"
    from hdvia_process_registry import PROCESS_IDS
    from vercel_automation_tick import PERIOD_SECONDS

    health_path = "/api/hdvia/intelligence/health"
    assert hd.app.test_client().get(health_path).status_code == 403
    health = client.get(health_path)
    assert health.status_code == 200
    report = health.json["beta_2_1"]["automation_runtime"]
    assert tuple(row["id"] for row in report["processes"]) == PROCESS_IDS
    assert report["tick_receipt"] == {"state": "NO_TICK_RECEIPT", "latest": None}
    assert report["native_enabled"] is False and report["formal_acceptance"] == "NOT_VERIFIED"

    # Insert a synthetic observation as the fixture owner. Every request
    # in this test still authenticates to PostgreSQL as hdvia_runtime.
    slot = int(time.time()) // PERIOD_SECONDS
    with connect(postgres_dsn) as owner:
        owner.execute("""INSERT INTO hdvia_native_automation_tick
            (slot,status,started_at,finished_at,weather_count,weather_failed)
            VALUES(%s,'WEATHER_COMPLETED',now(),now(),0,0)""", (slot,))
    health = client.get(health_path)
    assert health.status_code == 200
    report = health.json["beta_2_1"]["automation_runtime"]
    assert report["tick_receipt"]["state"] == "RECEIPT_PRESENT"
    assert report["tick_receipt"]["latest"] == {
        "slot": slot, "status": "WEATHER_COMPLETED", "weather_count": 0, "weather_failed": 0,
    }
    assert report["native_enabled"] is False and report["weather_work"] == "NOT_OBSERVED"
    dashboard = client.get("/quan-tri")
    assert dashboard.status_code == 200
    assert "Có bản ghi, lịch đang đóng" in dashboard.text
    window = datetime.fromtimestamp(slot * PERIOD_SECONDS, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert f"Khung lịch gần nhất có bản ghi hoàn tất: {window}" in dashboard.text
    assert client.get("/admin/knowledge/learning-status").json["backend"] == "postgres"
    assert client.get("/api/internal/automation/tick").status_code == 401
    with client.session_transaction() as session:
        assert session["uid"] == 1
    import hashlib
    import hmac
    token = hmac.new(hd.app.secret_key.encode(), b"hdvia-csrf:1", hashlib.sha256).hexdigest()
    headers = {"X-CSRF-Token": token}
    paused = client.post("/api/v1/self-update/run", headers=headers, json={})
    assert paused.status_code == 503 and paused.json["status"] == "HOLD_DISABLED"
    query = {"message": "Lập hành trình 2 ngày: Ngày 1 Hà Nội; Ngày 2 Ninh Bình",
             "request_id": str(uuid4())}
    journey = client.post("/api/v1/conversation", headers=headers, json=query)
    assert journey.status_code == 200 and journey.json["ok"]
    journey_id = journey.json["workspace"]["journey_id"]
    assert isinstance(journey_id, int)
    assert client.get(f"/hanh-trinh?saved={journey_id}").status_code == 200
    repeated = client.post("/api/v1/conversation", headers=headers, json=query)
    assert repeated.status_code == 200 and repeated.json["workspace"]["journey_id"] == journey_id
    feedback = client.post("/api/v1/journey/feedback", headers=headers, json={"journey_id": journey_id, "score": 5})
    assert feedback.status_code == 200 and feedback.json["ok"]
    draft_id = str(uuid4())
    saved = client.post("/api/v1/narration/drafts", headers=headers, json={
        "draft_id": draft_id, "version_id": str(uuid4()), "title": "QA draft", "body": "QA private narration",
    })
    assert saved.status_code == 200
    assert b"QA private narration" in client.get(f"/kho-nghe/thuyet-minh/{draft_id}").data

    prefix = "/championship/api"
    assert client.post(prefix + "/attempt", headers=headers).status_code == 403
    clock[0] = datetime.fromisoformat("2026-12-20T20:01:00+07:00")
    during = client.post(prefix + "/attempt", headers=headers)
    assert during.status_code == 409 and not during.json["ok"]
    clock[0] = datetime.fromisoformat("2026-12-20T21:00:00+07:00")
    assert client.post(prefix + "/attempt", headers=headers).status_code == 403

    other, name = _new_db(postgres_dsn)
    try:
        monkeypatch.setenv("HDVIA_RUNTIME_DATABASE_URL", make_conninfo(other, user=ROLE))
        assert client.get("/kho-nghe/thi-kien-thuc").status_code == 503
        monkeypatch.setenv("HDVIA_RUNTIME_DATABASE_URL", runtime_dsn)
        assert client.get("/kho-nghe/thi-kien-thuc").status_code == 200
        with connect(postgres_dsn) as c:
            c.execute("UPDATE hdvia_runtime_bootstrap SET fingerprint=%s", ("f" * 64,))
        assert client.get("/kho-nghe/thi-kien-thuc").json["code"] == "HDVIA_DB_MIGRATION_REQUIRED"
        with connect(postgres_dsn) as c:
            c.execute("UPDATE hdvia_runtime_bootstrap SET fingerprint=%s", (bootstrap_fingerprint(),))
            c.execute("ALTER TABLE championship_question_candidates DROP COLUMN version")
        assert client.get("/kho-nghe/thi-kien-thuc").json["code"] == "HDVIA_DB_SCHEMA_MISSING"
    finally:
        _drop_db(postgres_dsn, name)


def test_b2_backup_restore_and_forward_recovery(postgres_dsn, tmp_path):
    """Rehearse restoration before and after B2 on new disposable databases."""
    import shutil
    from psycopg.conninfo import conninfo_to_dict
    from runtime_db_contract import verify_runtime

    clients = {name: os.environ.get(f"HDVIA_B2_{name.upper()}") or shutil.which(name)
               for name in ("pg_dump", "pg_restore")}
    if not all(clients.values()):
        if os.environ.get("HDVIA_B2_REQUIRE_RESTORE") == "1":
            pytest.fail("Matching PostgreSQL backup clients are required")
        pytest.skip("Matching PostgreSQL backup clients were not configured")

    # The DSN stays in the disposable process environment, outside argv and logs.
    def run(tool, dsn, *args, archive=None):
        params = conninfo_to_dict(dsn)
        env = {**os.environ, **{f"PG{key.upper()}": value for key, value in params.items() if key != "dbname"}}
        env["PGDATABASE"] = params["dbname"]
        command = [clients[tool], *args]
        result = subprocess.run(command, env=env, input=archive, capture_output=True, timeout=25)
        assert result.returncode == 0, f"Isolated {tool} failed: {result.returncode}"
        return result.stdout

    _foundation_7_plus_6(postgres_dsn, uuid4().hex)
    restored, first = _new_db(postgres_dsn)
    recovery, second = _new_db(postgres_dsn)
    try:
        before = tmp_path / "before.dump"
        before.write_bytes(run("pg_dump", postgres_dsn, "--format=custom"))
        run("pg_restore", restored, "--exit-on-error", "--dbname", first, archive=before.read_bytes())
        with connect(restored) as c:
            assert c.execute("SELECT to_regclass('public.championship_settings')").fetchone() == (None,)
            assert c.execute("SELECT count(*) FROM users WHERE role='SUPER_ADMIN'").fetchone() == (1,)
            assert _marker(c)[0] == "a" * 64
        _migrate(restored)
        after = tmp_path / "after.dump"
        after.write_bytes(run("pg_dump", restored, "--format=custom", "--create"))
        run("pg_restore", recovery, "--exit-on-error", "--dbname", second, archive=after.read_bytes())
        # Restoring into a different database name does not restore the
        # database-level PUBLIC TEMP revocation. The isolated target config
        # must be reconciled by the migrator before it admits website traffic.
        _migrate(recovery)
        c = _owner(_prepare_runtime_login(recovery))
        try:
            verify_runtime(c)
            assert c.execute("SELECT count(*) FROM users WHERE role='SUPER_ADMIN'").fetchone()[0] == 1
            assert c.execute("SELECT setting_value FROM championship_settings").fetchone()[0] == LAUNCH
        finally:
            c.close()
    finally:
        _drop_db(postgres_dsn, first)
        _drop_db(postgres_dsn, second)
