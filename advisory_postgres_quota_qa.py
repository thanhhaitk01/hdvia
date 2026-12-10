"""Isolated PostgreSQL quota contract; no provider transport or production activation.

This QA adapter intentionally accepts only a local, dedicated test database.
A production migration, least-privilege role and runtime integration are separate.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import re
import uuid
from hdvia_free_advisory_gateway import PROVIDERS, MAX_GLOBAL_DAILY
from hdvia_automation_control import require

class PostgresQuotaQA:
    def __init__(self, dsn):
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
        config=conninfo_to_dict(dsn)
        require(config.get("host") in ("127.0.0.1","localhost")
                and config.get("dbname")=="hdvia_advisory_qa"
                and config.get("user")=="hdvia_qa"
                and not config.get("hostaddr")
                and os.getenv("VERCEL_ENV")!="production"
                and os.getenv("HDVIA_ISOLATED_ADVISORY_QA")=="1",
                "isolated local advisory database required")
        self.driver=psycopg
        self.dsn=dsn
    def connect(self):
        return self.driver.connect(self.dsn,connect_timeout=3,prepare_threshold=None)
    def initialize(self):
        with self.connect() as conn:
            conn.execute("CREATE SCHEMA IF NOT EXISTS advisory_qa")
            conn.execute("""CREATE TABLE IF NOT EXISTS advisory_qa.guard
                (id integer PRIMARY KEY CHECK (id=1))""")
            conn.execute("INSERT INTO advisory_qa.guard VALUES(1) ON CONFLICT DO NOTHING")
            conn.execute("""CREATE TABLE IF NOT EXISTS advisory_qa.attempt (
                request_id text NOT NULL, provider text NOT NULL, day date NOT NULL,
                status text NOT NULL, created_at timestamptz NOT NULL,
                PRIMARY KEY(request_id,provider))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS advisory_qa.stop
                (provider text PRIMARY KEY, reason text NOT NULL)""")
    @staticmethod
    def lock(conn):
        conn.execute("SET LOCAL statement_timeout='5s'")
        conn.execute("SET LOCAL lock_timeout='4s'")
        require(conn.execute("SELECT id FROM advisory_qa.guard WHERE id=1 FOR UPDATE").fetchone()==(1,),
                "quota guard missing")
    def reserve(self,request_id,provider,now):
        require(provider in PROVIDERS and isinstance(request_id,str)
                and re.fullmatch(r"[A-Za-z0-9:_-]{1,100}",request_id)
                and now.tzinfo is not None,"invalid reservation")
        now=now.astimezone(timezone.utc)
        day=now.date()
        with self.connect() as conn:
            self.lock(conn)
            if conn.execute("SELECT 1 FROM advisory_qa.stop WHERE provider IN (%s,'*')",(provider,)).fetchone():
                return "CIRCUIT_OPEN"
            if conn.execute("SELECT 1 FROM advisory_qa.attempt WHERE request_id=%s AND provider=%s",
                            (request_id,provider)).fetchone():
                return "ALREADY_ATTEMPTED"
            if conn.execute("SELECT count(*) FROM advisory_qa.attempt WHERE day=%s",(day,)).fetchone()[0]>=MAX_GLOBAL_DAILY:
                return "GLOBAL_DAILY_LIMIT"
            if conn.execute("SELECT count(*) FROM advisory_qa.attempt WHERE day=%s AND provider=%s",
                            (day,provider)).fetchone()[0]>=PROVIDERS[provider]["daily"]:
                return "PROVIDER_DAILY_LIMIT"
            conn.execute("INSERT INTO advisory_qa.attempt VALUES(%s,%s,%s,'RESERVED',%s)",
                         (request_id,provider,day,now))
            return "RESERVED"
    def finish(self,request_id,provider,status,stop=False):
        require(provider in PROVIDERS and status in ("CANDIDATE_ADVICE","PROVIDER_ERROR_OR_COST_UNKNOWN"),
                "invalid completion")
        require(status!="PROVIDER_ERROR_OR_COST_UNKNOWN" or stop,"error must stop provider")
        with self.connect() as conn:
            self.lock(conn)
            count=conn.execute("""UPDATE advisory_qa.attempt SET status=%s
                WHERE request_id=%s AND provider=%s AND status='RESERVED'""",
                (status,request_id,provider)).rowcount
            require(count==1,"reservation missing or already finished")
            if stop:
                conn.execute("INSERT INTO advisory_qa.stop VALUES(%s,%s) ON CONFLICT DO NOTHING",
                             (provider,status))

def self_test():
    import json
    dsn=os.environ["HDVIA_QA_ADVISORY_DATABASE_URL"]
    ledger=PostgresQuotaQA(dsn)
    ledger.initialize()
    with ledger.connect() as conn:
        assert conn.execute("SELECT count(*) FROM advisory_qa.attempt").fetchone()[0]==0
    now=datetime(2026,12,10,0,tzinfo=timezone.utc)
    prefix=uuid.uuid4().hex
    def reserve(i):
        # Separate connection and instance on each attempt.
        return PostgresQuotaQA(dsn).reserve(prefix+str(i),"gemini",now)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(reserve,range(24)))
    assert results.count("RESERVED")==10 and results.count("PROVIDER_DAILY_LIMIT")==14
    first=results.index("RESERVED")
    rid=prefix+str(first)
    assert PostgresQuotaQA(dsn).reserve(rid,"gemini",now+timedelta(days=1))=="ALREADY_ATTEMPTED"
    for i in range(30):
        assert ledger.reserve("groq:"+str(i),"groq",now)=="RESERVED"
    assert ledger.reserve("global-over","cloudflare",now)=="GLOBAL_DAILY_LIMIT"
    assert ledger.reserve("tomorrow","cloudflare",now+timedelta(days=1))=="RESERVED"
    ledger.finish(rid,"gemini","PROVIDER_ERROR_OR_COST_UNKNOWN",stop=True)
    assert PostgresQuotaQA(dsn).reserve("blocked","gemini",now+timedelta(days=1))=="CIRCUIT_OPEN"
    try:
        ledger.finish(rid,"gemini","CANDIDATE_ADVICE")
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate completion allowed")
    print(json.dumps({"policy":"ISOLATED_POSTGRES_ADVISORY_QUOTA_QA",
          "concurrent_attempts":24,"gemini_reserved":10,"gemini_denied":14,
          "global_limit":40,"duplicate_blocked":True,"circuit_persisted":True,
          "duplicate_finish_blocked":True,"external_ai_calls":0,
          "production_database_writes":0,"production_ready":False}))

if __name__=="__main__":
    self_test()
