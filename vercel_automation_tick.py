"""Native Vercel control tick, initially the existing weather-watch lane only.

Uses production application PostgreSQL, not the QA knowledge ledger. The
scheduled slot is committed before provider work; abandoned slots are not
replayed. No new source permissions, external AI, publication or deployment.
"""
import hmac
import math
import time
from contextlib import contextmanager

PERIOD_SECONDS=300
WEATHER_LIMIT=3
# Distinct from the existing bootstrap and research locks.
NATIVE_TICK_LOCK=(1852001, 29)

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

def weather_counts_valid(count,failed):
    return type(count) is int and type(failed) is int and 0<=failed<=count<=WEATHER_LIMIT

@contextmanager
def watch_execution_guard(db, *, require_postgres=True):
    """One guard for scheduled and explicitly authorized refresh callers.

    Local SQLite does not attest distributed exclusion. Serverless callers
    require PostgreSQL. Keep the guard connection open until work finishes.
    """
    guard=db()
    try:
        if guard.backend!="postgres":
            if require_postgres or guard.backend!="sqlite":
                raise RuntimeError("Durable PostgreSQL required")
            yield True
            return
        try:
            guard.execute("SET LOCAL statement_timeout = '3s'")
            acquired=guard.execute("SELECT pg_try_advisory_xact_lock(?,?) AS acquired",NATIVE_TICK_LOCK).fetchone()
            yield bool(acquired and acquired["acquired"] is True)
        finally:
            # Wait for the server to end the lock transaction. Closing the
            # connection alone can return before the backend releases it.
            guard.rollback()
    finally:
        guard.close()


def run_watch_refresh(db, refresh, *, enabled, require_postgres=True):
    """Reuse the native guard without creating a scheduled slot receipt."""
    def hold(state):
        return {"ok":False,"status":state,"count":0,"failed":0}
    if enabled() is not True:
        return hold("HOLD_DISABLED")
    with watch_execution_guard(db,require_postgres=require_postgres) as acquired:
        if not acquired:
            return hold("HOLD_TICK_BUSY")
        if enabled() is not True:
            return hold("HOLD_DISABLED")
        result=refresh()
        if enabled() is not True or result.get("stopped") is True:
            return {**result,"ok":False,"status":"HOLD_RECONCILE"}
        return result


def run_tick(db, refresh, *, clock=time.time, enabled=lambda:True):
    stamp=clock()
    if type(stamp) not in (int,float) or not math.isfinite(stamp) or stamp<0:
        raise ValueError("Invalid tick clock")
    slot=int(stamp)//PERIOD_SECONDS
    if enabled() is not True:
        return {"ok":False,"status":"HOLD_DISABLED","slot":slot,"executed":0,"published":0}
    # A transaction-scoped guard on a separate connection spans the slot
    # claim, provider work and completion receipt. This also works with
    # transaction pooling; do not use session locks across commits.
    with watch_execution_guard(db) as acquired:
        if not acquired:
            return {"ok":False,"status":"HOLD_TICK_BUSY","slot":slot,"executed":0,"published":0}
        if enabled() is not True:
            return {"ok":False,"status":"HOLD_DISABLED","slot":slot,"executed":0,"published":0}
        return _run_claimed_tick(db,refresh,slot,enabled)


def _run_claimed_tick(db,refresh,slot,enabled):
    c=db()
    try:
        if c.backend!="postgres":
            raise RuntimeError("Durable PostgreSQL required")
        c.execute("SET LOCAL lock_timeout = '1s'")
        c.execute("SET LOCAL statement_timeout = '3s'")
        claimed=c.execute("INSERT INTO public.hdvia_native_automation_tick(slot,status,started_at) "
                          "VALUES(?,'STARTED',CURRENT_TIMESTAMP) ON CONFLICT(slot) DO NOTHING",(slot,)).rowcount==1
        prior = None
        if not claimed:
            prior = c.execute("SELECT status,weather_count,weather_failed FROM public.hdvia_native_automation_tick WHERE slot=?", (slot,)).fetchone()
        c.commit()
    finally:
        c.close()
    if not claimed:
        # A claim is not a completion receipt. Never repeat provider work and
        # never report a failed, missing or in-flight tick as healthy.
        state = prior["status"] if prior is not None else "MISSING"
        if (state == "WEATHER_COMPLETED" and weather_counts_valid(prior.get("weather_count"),prior.get("weather_failed"))
                and prior.get("weather_failed")==0):
            return {"ok":True,"status":"ALREADY_CLAIMED","slot":slot,
                    "prior_status":state,"executed":0,"published":0}
        return {"ok":False,"status":"HOLD_RECONCILE","slot":slot,
                "prior_status":state if state in {"STARTED","WEATHER_DEGRADED","HOLD_RECONCILE","MISSING"} else "UNKNOWN",
                "executed":0,"published":0}
    # The previous attempt may have reached its provider before a crash.
    # Do not retry the same slot, and never run long jobs in this request.
    try:
        # Recheck after the durable claim, before making a provider call.
        # A mid-call stop cannot undo already committed weather refreshes.
        if enabled() is not True:
            state,count,failed="HOLD_RECONCILE",0,0
        else:
            result=refresh(WEATHER_LIMIT)
            count=result.get("count")
            failed=result.get("failed")
            if not weather_counts_valid(count,failed):
                raise ValueError("Invalid weather receipt")
            state=("HOLD_RECONCILE" if enabled() is not True or result.get("stopped") is True else
                   "WEATHER_COMPLETED" if result.get("ok") is True and failed==0
                   and result.get("stopped",False) is False else "WEATHER_DEGRADED")
    except Exception:
        state,count,failed="HOLD_RECONCILE",0,0
    c=db()
    try:
        if c.backend!="postgres":
            raise RuntimeError("Durable PostgreSQL required")
        c.execute("SET LOCAL lock_timeout = '1s'")
        c.execute("SET LOCAL statement_timeout = '3s'")
        saved=c.execute("UPDATE public.hdvia_native_automation_tick SET status=?,weather_count=?,weather_failed=?,"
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
