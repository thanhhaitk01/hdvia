"""Native Vercel control tick, initially the existing weather-watch lane only.

Uses production application PostgreSQL, not the QA knowledge ledger. The
scheduled slot is committed before provider work; abandoned slots are not
replayed. No new source permissions, external AI, publication or deployment.
"""
import hmac
import time

PERIOD_SECONDS=300
WEATHER_LIMIT=3

def authorized(env, header):
    secret=env.get("CRON_SECRET","").strip()
    return (env.get("VERCEL_ENV")=="production" and len(secret)>=32
            and isinstance(header,str) and
            hmac.compare_digest(header.encode("utf-8"),("Bearer "+secret).encode("utf-8")))

def native_owns(env):
    return env.get("VERCEL_ENV")=="production" and env.get("HDVIA_NATIVE_CRON_ENABLED")=="1"

def native_enabled(env):
    return (native_owns(env) and env.get("HDVIA_AUTOMATION_STOP","0")=="0"
            and len(env.get("CRON_SECRET","").strip())>=32)

def run_tick(db, refresh, *, clock=time.time):
    slot=int(clock())//PERIOD_SECONDS
    c=db()
    try:
        if c.backend!="postgres":
            raise RuntimeError("Durable PostgreSQL required")
        c.execute("SET LOCAL lock_timeout = '1s'")
        c.execute("SET LOCAL statement_timeout = '3s'")
        claimed=c.execute("INSERT INTO hdvia_native_automation_tick(slot,status,started_at) "
                          "VALUES(?,'STARTED',CURRENT_TIMESTAMP) ON CONFLICT(slot) DO NOTHING",(slot,)).rowcount==1
        prior = None
        if not claimed:
            prior = c.execute("SELECT status FROM hdvia_native_automation_tick WHERE slot=?", (slot,)).fetchone()
        c.commit()
    finally:
        c.close()
    if not claimed:
        # A claim is not a completion receipt. Never repeat provider work and
        # never report a failed, missing or in-flight tick as healthy.
        state = prior["status"] if prior is not None else "MISSING"
        if state == "WEATHER_COMPLETED":
            return {"ok":True,"status":"ALREADY_CLAIMED","slot":slot,
                    "prior_status":state,"executed":0,"published":0}
        return {"ok":False,"status":"HOLD_RECONCILE","slot":slot,
                "prior_status":state if state in {"STARTED","WEATHER_DEGRADED","HOLD_RECONCILE","MISSING"} else "UNKNOWN",
                "executed":0,"published":0}
    # The previous attempt may have reached its provider before a crash.
    # Do not retry the same slot, and never run long jobs in this request.
    try:
        result=refresh(WEATHER_LIMIT)
        count=result.get("count")
        failed=result.get("failed")
        if type(count) is not int or type(failed) is not int or not 0<=failed<=count<=WEATHER_LIMIT:
            raise ValueError("Invalid weather receipt")
        state="WEATHER_COMPLETED" if result.get("ok") is True and failed==0 else "WEATHER_DEGRADED"
    except Exception:
        state,count,failed="HOLD_RECONCILE",0,0
    c=db()
    try:
        saved=c.execute("UPDATE hdvia_native_automation_tick SET status=?,weather_count=?,weather_failed=?,"
                        "finished_at=CURRENT_TIMESTAMP WHERE slot=? AND status='STARTED'",
                        (state,count,failed,slot)).rowcount==1
        if not saved:
            raise RuntimeError("Tick receipt missing")
        c.commit()
    finally:
        c.close()
    return {"ok":state=="WEATHER_COMPLETED","status":state,"slot":slot,
            "weather_count":count,"weather_failed":failed,
            "knowledge_research":"HOLD_SHARED_LEDGER_AND_WORKER",
            "self_qa":"GITHUB_INDEPENDENT","published":0}
