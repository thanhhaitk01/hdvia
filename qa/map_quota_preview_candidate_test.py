"""Execute the Preview migration candidate ONLY against a disposable CI Postgres service.
This program has no URL override, no secrets and cannot target Neon.
"""
import hashlib
import json
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg

port=int(os.environ["QA_PG_PORT"])
assert 1<=port<=65535 and os.environ["GITHUB_ACTIONS"]=="true" and os.environ["GITHUB_REF"]=="refs/heads/qa/hdvia-d31d3196-private-vector-delivery"
def connect(user="postgres",db="hdvia_preview",autocommit=False):
    return psycopg.connect(host="127.0.0.1",port=port,user=user,dbname=db,
            password="local_ci_fixture_only",connect_timeout=5,autocommit=autocommit)
migration=Path("qa/map_quota_preview_candidate.sql").read_text()
cases=[]
def ok(s):
    cases.append(s);print("PASS",s,flush=True)
def reject(action):
    try: action()
    except psycopg.Error: return
    raise AssertionError("operation unexpectedly accepted")
def run_migration(user="hdvia_migrator",db="hdvia_preview"):
    with connect(user,db,True) as conn:
        conn.execute(migration)
def exec_as(user,statement):
    with connect(user) as db:
        cur=db.execute(statement)
        return cur.fetchall() if cur.description else None
def counts():
    with connect() as db:
        return db.execute("SELECT kind,used_requests,used_bytes FROM map_quota.budget ORDER BY kind").fetchall()
def reserve(n):
    with connect("hdvia_runtime") as db:
        return db.execute("SELECT map_quota.reserve_tile(%s)",(n,)).fetchone()[0]
with connect(autocommit=True) as db:
    assert db.execute("SELECT current_database(),inet_server_addr() IS NOT NULL").fetchone()==("hdvia_preview",True)
    version=db.execute("SHOW server_version").fetchone()[0]
    db.execute("CREATE ROLE hdvia_migrator LOGIN CREATEROLE PASSWORD 'local_ci_fixture_only'")
    db.execute("CREATE ROLE hdvia_runtime LOGIN NOINHERIT PASSWORD 'local_ci_fixture_only'")
    db.execute("ALTER DATABASE hdvia_preview OWNER TO hdvia_migrator")
    db.execute("CREATE TABLE public.unrelated_fixture(n integer)")
    db.execute("GRANT SELECT ON public.unrelated_fixture TO hdvia_runtime")
    db_acl=db.execute("SELECT datacl::text FROM pg_database WHERE datname='hdvia_preview'").fetchone()
reject(lambda:run_migration(db="postgres"))
reject(lambda:run_migration(user="postgres"))
ok("wrong database and wrong role refused")
run_migration()
with connect() as db:
    assert db.execute("SELECT datacl::text FROM pg_database WHERE datname='hdvia_preview'").fetchone()==db_acl
    assert db.execute("SELECT has_table_privilege('hdvia_runtime','public.unrelated_fixture','SELECT')").fetchone()==(True,)
    assert db.execute("SELECT rolcanlogin FROM pg_roles WHERE rolname='hdvia_preview_map_quota_owner'").fetchone()==(False,)
    assert db.execute("SELECT has_schema_privilege('hdvia_runtime','map_quota','USAGE'),has_function_privilege('hdvia_runtime','map_quota.reserve_tile(integer)','EXECUTE'),has_table_privilege('hdvia_runtime','map_quota.budget','SELECT'),has_table_privilege('hdvia_runtime','map_quota.budget','UPDATE'),has_schema_privilege('hdvia_runtime','map_quota','CREATE'),pg_has_role('hdvia_runtime','hdvia_preview_map_quota_owner','SET')").fetchone()==(True,True,False,False,False,False)
ok("real migration under non-superuser migrator; existing DB and unrelated ACL unchanged")
assert not reserve(1) and not reserve(0) and not reserve(None) and not reserve(786433)
ok("actual runtime login; no seed and invalid requests fail closed")
for st in ("SELECT * FROM map_quota.budget","UPDATE map_quota.budget SET used_bytes=0","CREATE TABLE map_quota.bad(n int)","SET ROLE hdvia_preview_map_quota_owner"):
    reject(lambda s=st:exec_as("hdvia_runtime",s))
ok("runtime cannot read/write counters, create objects or assume owner")
with connect() as db:
    db.execute("CREATE ROLE other_login LOGIN PASSWORD 'local_ci_fixture_only'")
reject(lambda:exec_as("other_login","SELECT map_quota.reserve_tile(1)"))
ok("PUBLIC/another login cannot reserve")
with connect() as db:
    db.execute("""INSERT INTO map_quota.budget(kind,bucket,limit_requests,limit_bytes)
    VALUES('day',(clock_timestamp() AT TIME ZONE 'UTC')::date,6,600),
    ('month',date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,10,1000)""")
def batch(n):
    barrier=Barrier(6)
    def call(i):
        with connect("hdvia_runtime") as db:
            pid=db.execute("SELECT pg_backend_pid()").fetchone()[0]
            barrier.wait(timeout=10)
            ans=db.execute("SELECT map_quota.reserve_tile(%s)",(n,)).fetchone()[0]
            return pid,ans
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(call,range(6)))
    assert len({p for p,_ in results})==6
    return sum(v for _,v in results)
assert batch(100)==6 and batch(100)==0
assert counts()==[("day",6,600),("month",6,600)]
ok("12 requests across six simultaneous backend sessions per batch; caps exact")
reject(run_migration)
assert counts()==[("day",6,600),("month",6,600)] and not reserve(1)
ok("replay does not reset budget or alter existing objects")
with connect() as db:
    db.execute("UPDATE map_quota.budget SET limit_requests=used_requests,limit_bytes=used_bytes")
assert not reserve(1)
ok("freeze denies future reservation")
result={"status":"CI_POSTGRES_ONLY_NOT_NEON","server_version":version,"checks":cases,
        "migration_sha256":hashlib.sha256(migration.encode()).hexdigest(),"db_acl_preserved":True}
print("PREVIEW_MIGRATION_QA",json.dumps(result,sort_keys=True))
Path(os.environ["RUNNER_TEMP"],"preview-migration.json").write_text(json.dumps(result,indent=2))
