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
