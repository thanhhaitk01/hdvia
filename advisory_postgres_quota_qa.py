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
            conn.execute("""CREATE TABLE IF NOT EXISTS advisory_qa.review_candidate
                (request_id text PRIMARY KEY, payload jsonb NOT NULL)""")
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

    def finish_candidate(self,request_id,provider,candidate):
        from research_advice_review import quarantine
        require(provider=="gemini","unsupported candidate sink")
        review=quarantine(candidate,{"request_id":request_id,"method":"PUBLIC_SOURCE_METHOD"})
        self._commit_review(request_id,provider,review)

    def _commit_review(self,request_id,provider,review):
        from psycopg.types.json import Jsonb
        require(review["request_id"]==request_id and review["provider"]==provider
                and all(review.get(k) is False for k in
                        ("advice_is_evidence","publication_authorized","automatic_rollout"))
                and all(p.get("execution_authorized") is False for p in review["proposals"]),
                "invalid candidate review")
        with self.connect() as conn:
            self.lock(conn)
            changed=conn.execute("""UPDATE advisory_qa.attempt SET status='CANDIDATE_ADVICE'
                WHERE request_id=%s AND provider=%s AND status='RESERVED'""",
                (request_id,provider)).rowcount
            require(changed==1,"reservation missing or completed")
            # No ON CONFLICT: a conflicting candidate must roll back completion.
            conn.execute("INSERT INTO advisory_qa.review_candidate VALUES(%s,%s)",
                         (request_id,Jsonb(review)))


def test_planned_consultation(dsn, now):
    """Exercise the actual plan with a fake response; never call a live provider."""
    import json
    from pathlib import Path
    from unittest.mock import patch
    from hdvia_free_advisory_gateway import consult, POLICY_VERSION, PROMPTS
    from hdvia_automation_control import digest
    from research_advice_review import quarantine, self_test as review_self_test
    from psycopg.types.json import Jsonb
    review_self_test()
    path=Path(os.environ["HDVIA_QA_ADVISORY_PLAN"])
    require(path.stat().st_size<=1048576,"plan size")
    plan=json.loads(path.read_bytes())
    require(plan.get("policy")=="RESEARCH_ADVISORY_PLAN_ONLY"
            and plan.get("external_ai_calls")==plan.get("verified_claims")==plan.get("published")==0
            and plan.get("automatic_rollout") is False,"unsafe advisory plan")
    requests=plan.get("requests")
    require(isinstance(requests,list) and len(requests)<=1,"unexpected request count")
    routes=plan.get("routes")
    require(isinstance(routes,list) and len(routes)<=12,"invalid routes")
    work={r["work_id"] for r in routes if r.get("lane")=="GEMINI_METHOD"}
    require(bool(requests)==bool(work),"route/request mismatch")
    if not requests:
        return {"planned_requests":0,"simulated_calls":0,"duplicate_simulated_calls":0,
                "simulated_advice_is_evidence":False}
    request=requests[0]
    method="PUBLIC_SOURCE_METHOD"
    require(request.get("provider")=="gemini" and request.get("method")==method
            and request.get("model")==PROVIDERS["gemini"]["model"]
            and request.get("request_id")==digest([POLICY_VERSION,"gemini",method])
            and set(request.get("work_ids",[]))==work
            and request.get("advice_is_evidence") is False
            and request.get("publication_authorized") is False,"unapproved advisory request")
    model=PROVIDERS["gemini"]["model"]
    fake_env={"HDVIA_FREE_ADVISORY_ENABLED":"1","HDVIA_GEMINI_TIER":"FREE",
              "HDVIA_GEMINI_TERMS_APPROVED":"1","HDVIA_GEMINI_BILLING_DISABLED":"1",
              "HDVIA_GEMINI_REVIEW_UNTIL":(now+timedelta(days=1)).isoformat(),
              "HDVIA_GEMINI_MODEL":model,"HDVIA_GEMINI_APPROVED_MODEL":model,
              "GEMINI_API_KEY":"qa-placeholder-never-sent",
              "HDVIA_ISOLATED_ADVISORY_QA":"1"}
    calls=[]
    def fake(provider,body):
        assert provider=="gemini" and body["contents"]==[{"role":"user","parts":[{"text":PROMPTS[method]}]}]
        assert "tools" not in body
        calls.append(provider)
        return {"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps({"methods":["REVIEW_EXISTING_OFFICIAL_CATALOG"]})}]}}]}
    with patch.dict(os.environ,fake_env,clear=True):
        # Simultaneous workers consume the same request ID once.
        def attempt(_):
            return consult("gemini",method,PostgresQuotaQA(dsn),now=now,transport=fake)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(attempt,range(8)))
        assert sum(r["status"]=="CANDIDATE_ADVICE" for r in results)==1
        assert sum(r["status"]=="ALREADY_ATTEMPTED" for r in results)==7
        assert len(calls)==1 and all(r["publication_authorized"] is False and r["advice_is_evidence"] is False for r in results)
        replay=attempt(0)
        assert replay["status"]=="ALREADY_ATTEMPTED" and len(calls)==1
        accepted=next(r for r in results if r["status"]=="CANDIDATE_ADVICE")
        review=quarantine(accepted,request)
        assert review["status"]=="TRIAL_PROPOSED"
        assert all(p["execution_authorized"] is False for p in review["proposals"])
        ledger=PostgresQuotaQA(dsn)
        with ledger.connect() as conn:
            restored=conn.execute("SELECT payload FROM advisory_qa.review_candidate WHERE request_id=%s",
                                  (review["request_id"],)).fetchone()[0]
            assert restored==review
            assert conn.execute("SELECT status FROM advisory_qa.attempt WHERE request_id=%s AND provider='gemini'",
                                (review["request_id"],)).fetchone()==("CANDIDATE_ADVICE",)
        # A deliberate database collision must roll back the completion update.
        rollback_id="qa-rollback:"+uuid.uuid4().hex
        assert ledger.reserve(rollback_id,"gemini",now)=="RESERVED"
        conflicting={**review,"request_id":rollback_id}
        with ledger.connect() as conn:
            conn.execute("INSERT INTO advisory_qa.review_candidate VALUES(%s,%s)",(rollback_id,Jsonb(conflicting)))
        try:
            ledger._commit_review(rollback_id,"gemini",conflicting)
        except ledger.driver.errors.UniqueViolation:
            pass
        else:
            raise AssertionError("conflicting review unexpectedly committed")
        with ledger.connect() as conn:
            assert conn.execute("SELECT status FROM advisory_qa.attempt WHERE request_id=%s AND provider='gemini'",
                                (rollback_id,)).fetchone()==("RESERVED",)
            assert conn.execute("SELECT payload FROM advisory_qa.review_candidate WHERE request_id=%s",
                                (rollback_id,)).fetchone()[0]==conflicting
        assert ledger.reserve(rollback_id,"gemini",now)=="ALREADY_ATTEMPTED"
    return {"planned_requests":len(requests),"simulated_calls":len(calls),
            "duplicate_simulated_calls":0,"simulated_advice_is_evidence":False,
            "retained_review_candidates":1,"proposed_trials":len(review["proposals"]),
            "trial_execution_authorized":False,"advice_reload_verified":True,
            "atomic_advice_completion_verified":True,"conflict_rollback_verified":True}

def self_test():
    import json
    dsn=os.environ["HDVIA_QA_ADVISORY_DATABASE_URL"]
    ledger=PostgresQuotaQA(dsn)
    ledger.initialize()
    with ledger.connect() as conn:
        assert conn.execute("SELECT count(*) FROM advisory_qa.attempt").fetchone()[0]==0
    now=datetime(2026,12,10,0,tzinfo=timezone.utc)
    plan_result=test_planned_consultation(dsn,now-timedelta(days=1))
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
          "production_database_writes":0,"production_ready":False,**plan_result}))

if __name__=="__main__":
    self_test()
