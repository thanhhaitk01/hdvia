from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from persistent_db import PersistentConnection
from quick_incident_repository import create_schema, submit
from test_knowledge_ledger_postgres import postgres_dsn

NOW = datetime(2026,12,14,4,0,tzinfo=timezone.utc)

def make_report():
    return {"kind":"RESPONSE","component":"AI","request_id":str(uuid4())}

def exercise(connect):
    conn=connect()
    conn.execute("CREATE TABLE users(id BIGINT PRIMARY KEY, status TEXT NOT NULL, session_version INTEGER NOT NULL)")
    conn.execute("INSERT INTO users(id,status,session_version) VALUES(?,?,?)",(1,"ACTIVE",1))
    conn.execute("INSERT INTO users(id,status,session_version) VALUES(?,?,?)",(2,"ACTIVE",1))
    create_schema(conn)
    create_schema(conn)
    conn.commit()
    conn.close()
    p=make_report()
    def write(payload, actor=1, version=1, now=NOW):
        conn=connect()
        try:
            return submit(conn,payload,actor_id=actor,session_version=version,now=now)
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:write(p),range(6)))
    assert sorted(results)==["DUPLICATE"]*5+["STORED"]
    assert write({**p,"component":"MAP"})=="CONFLICT"
    assert write(make_report())=="RATE_LIMIT"
    assert write(make_report(),version=2)=="UNAUTHORIZED"
    assert write(p,actor=2)=="STORED"
    assert write(make_report(),now=NOW+timedelta(seconds=20))=="STORED"
    with pytest.raises(ValueError):
        write({**make_report(),"location":{"lat":1,"lon":2}})
    with pytest.raises(ValueError):
        write({**make_report(),"token":"never retain"})
    conn=connect()
    assert conn.execute("SELECT count(*) AS n FROM private_system_reports").fetchone()["n"]==3
    conn.execute("UPDATE users SET status='DELETED' WHERE id=?",(1,))
    conn.execute("DELETE FROM private_system_reports WHERE user_id=?",(1,))
    conn.commit()
    conn.close()
    assert write(p)=="UNAUTHORIZED"
    conn=connect()
    assert conn.execute("SELECT count(*) AS n FROM private_system_reports").fetchone()["n"]==1
    conn.close()

def test_private_report_sqlite_atomic(tmp_path):
    path=str(tmp_path/"reports.sqlite")
    exercise(lambda:PersistentConnection(path,backend="sqlite"))

def test_private_report_postgres_atomic(postgres_dsn):
    exercise(lambda:PersistentConnection(postgres_dsn,backend="postgres"))


def test_private_report_api_requires_auth_csrf_and_commit(tmp_path,monkeypatch):
    import app as hd
    from unittest.mock import Mock
    path=str(tmp_path/"reports-api.sqlite")
    connect=lambda:PersistentConnection(path,backend="sqlite")
    conn=connect()
    conn.execute("CREATE TABLE users(id BIGINT PRIMARY KEY, status TEXT NOT NULL, session_version INTEGER NOT NULL)")
    conn.execute("INSERT INTO users(id,status,session_version) VALUES(?,?,?)",(1,"ACTIVE",1))
    create_schema(conn)
    conn.commit()
    conn.close()
    monkeypatch.setattr(hd,"db",connect)
    monkeypatch.setenv("HDVIA_PRIVATE_REPORTS_ENABLED","1")
    monkeypatch.setattr(hd,"current_user",lambda **kw:None)
    with hd.app.test_request_context("/api/v1/reports/system",method="POST",json=make_report()):
        assert hd.private_system_report_api()[1]==401
    monkeypatch.setattr(hd,"current_user",lambda **kw:{"id":1})
    with hd.app.test_request_context("/api/v1/reports/system",method="POST",json=make_report()):
        assert hd.private_system_report_api()[1]==400
    p=make_report()
    for status in (201,200):
        with hd.app.test_request_context("/api/v1/reports/system",method="POST",json=p):
            hd.session["uid"]=1
            hd.session["session_version"]=1
            token=hd.csrf_token()
            from flask import request
            request.environ["HTTP_X_CSRF_TOKEN"]=token
            response,code=hd.private_system_report_api()
            assert code==status and response.get_json()=={"ok":True,"state":"RECEIVED"}
    conn=connect()
    assert conn.execute("SELECT count(*) AS n FROM private_system_reports").fetchone()["n"]==1
    conn.close()
    with hd.app.test_request_context("/api/v1/reports/system",method="POST",json=p):
        monkeypatch.setattr(hd,"require_csrf",lambda:True)
        monkeypatch.setattr(hd,"db",Mock(side_effect=RuntimeError("unavailable")))
        assert hd.private_system_report_api()[1]==503
    monkeypatch.setenv("HDVIA_PRIVATE_REPORTS_ENABLED","0")
    with hd.app.test_request_context("/api/v1/reports/system",method="POST",json=p):
        assert hd.private_system_report_api()[1]==404


def test_private_report_ui_disabled_without_flag_or_user(monkeypatch):
    import app as hd
    from flask import render_template
    user={"id":1,"name":"QA","role":"USER"}
    with hd.app.test_request_context("/journey"):
        monkeypatch.setattr(hd,"current_user",lambda **kw:user)
        for enabled in ("0","1"):
            monkeypatch.setenv("HDVIA_PRIVATE_REPORTS_ENABLED",enabled)
            rendered=render_template("base.html")
            assert ('id="hdvia-private-report-form"' in rendered)==(enabled=="1")
            assert ("hdvia-private-report.js" in rendered)==(enabled=="1")
        monkeypatch.setattr(hd,"current_user",lambda **kw:None)
        assert 'id="hdvia-private-report-form"' not in render_template("base.html")


def test_private_report_review_is_aggregate_and_expiry_is_explicit(tmp_path):
    from quick_incident_repository import create_review_schema, review_summary, acknowledge_group, purge_expired
    conn=PersistentConnection(str(tmp_path/"review.sqlite"),backend="sqlite")
    conn.execute("CREATE TABLE users(id BIGINT PRIMARY KEY,status TEXT NOT NULL,session_version INTEGER NOT NULL)")
    conn.execute("INSERT INTO users VALUES(1,'ACTIVE',1)")
    create_schema(conn)
    create_review_schema(conn)
    conn.commit()
    assert submit(conn,make_report(),actor_id=1,session_version=1,now=NOW-timedelta(days=31))=="STORED"
    assert submit(conn,make_report(),actor_id=1,session_version=1,now=NOW)=="STORED"
    assert review_summary(conn,now=NOW)==[{"kind":"RESPONSE","component":"AI","total":1,"pending":1}]
    acknowledge_group(conn,kind="RESPONSE",component="AI",through=NOW.isoformat(timespec="seconds"),now=NOW)
    assert review_summary(conn,now=NOW)[0]["pending"]==0
    conn.commit()
    later=NOW+timedelta(seconds=21)
    assert submit(conn,make_report(),actor_id=1,session_version=1,now=later)=="STORED"
    assert review_summary(conn,now=later)[0]["pending"]==1
    with pytest.raises(ValueError):
        acknowledge_group(conn,kind="RESPONSE",component="AI",through=(later+timedelta(days=1)).isoformat(),now=later)
    assert purge_expired(conn,now=later)==1
    assert conn.execute("SELECT count(*) AS n FROM private_system_reports").fetchone()["n"]==2
    conn.close()


def test_private_report_admin_denies_non_super_admin(monkeypatch):
    import app as hd
    monkeypatch.setenv("HDVIA_PRIVATE_REPORTS_ENABLED","1")
    for user in (None,{"role":"USER"},{"role":"ADMIN"}):
        monkeypatch.setattr(hd,"current_user",lambda **kw:user)
        monkeypatch.setattr(hd,"effective_role",lambda u:u["role"] if u else None)
        with hd.app.test_request_context("/admin/bao-loi"):
            assert hd.admin_private_reports()[1]==403
        with hd.app.test_request_context("/admin/bao-loi",method="POST"):
            assert hd.admin_private_reports_action()[1]==403
