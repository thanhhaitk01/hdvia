"""Runtime routing and evidence for the original 28 process identifiers.

The central Vercel control plane is an inventory and coordination boundary.
Only the existing bounded weather lane is a native scheduled executor.
Other processes retain their existing handlers or explicit execution holds.
No scheduler rights are granted by this routing table.
"""
from collections import Counter
from hdvia_process_registry import PROCESS_IDS, ROUTES, owner_for
from vercel_automation_tick import native_enabled, native_owns, PERIOD_SECONDS, WEATHER_LIMIT, weather_counts_valid
import time



def read_receipts(db, *, clock=time.time, include_history=False):
    c = None
    try:
        c = db()
        if c.backend != "postgres":
            return {"state":"HOLD_PERSISTENT_POSTGRES","latest":None}
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY" if include_history else "SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout = '2s'")
        present=c.execute("SELECT to_regclass('public.hdvia_native_automation_tick') IS NOT NULL AS present").fetchone()
        if not present or not present["present"]:
            return {"state":"HOLD_TICK_MIGRATION","latest":None}
        row=c.execute("SELECT slot,status,weather_count,weather_failed FROM public.hdvia_native_automation_tick ORDER BY slot DESC LIMIT 1").fetchone()
        latest=dict(row) if row else None
        timestamp = clock()
        receipt = {"state": classify_tick(latest, clock=lambda: timestamp), "latest":latest}
        if include_history:
            # The application role can read slot, status and counts. The slot
            # identifies the scheduled window under that existing ACL.
            last = c.execute("""SELECT slot FROM public.hdvia_native_automation_tick
                WHERE status='WEATHER_COMPLETED' AND weather_failed=0 AND weather_count BETWEEN 0 AND ? AND slot <= ?
                ORDER BY slot DESC LIMIT 1""", (WEATHER_LIMIT, int(timestamp) // PERIOD_SECONDS)).fetchone()
            receipt["last_success_slot"] = last["slot"] if last else None
            if receipt["state"] == "RECEIPT_PRESENT" and (not last or last["slot"] != latest["slot"]):
                receipt["state"] = "HOLD_INVALID_TICK_RECEIPT"
        return receipt
    except Exception:
        return {"state":"HOLD_RECEIPT_UNAVAILABLE","latest":None}
    finally:
        if c is not None:
            try:
                c.close()
            except Exception:
                # Closing a failed read-only connection must not break health reporting.
                pass

def classify_tick(latest, *, clock=time.time):
    if latest is None:
        return "NO_TICK_RECEIPT"
    if not isinstance(latest, dict):
        return "HOLD_INVALID_TICK_RECEIPT"
    try:
        now = int(clock()) // PERIOD_SECONDS
    except (ValueError, TypeError, OverflowError, OSError):
        return "HOLD_INVALID_TICK_RECEIPT"
    slot, status = latest.get("slot"), latest.get("status")
    if type(slot) is not int or slot < 0 or slot > now:
        return "HOLD_INVALID_TICK_RECEIPT"
    if now - slot > 2:
        return "HOLD_STALE_TICK_RECEIPT"
    if status != "WEATHER_COMPLETED":
        return "HOLD_TICK_RECONCILIATION"
    count, failed = latest.get("weather_count"), latest.get("weather_failed")
    if not weather_counts_valid(count,failed) or failed:
        return "HOLD_INVALID_TICK_RECEIPT"
    return "RECEIPT_PRESENT"

def supervision_review(rows, receipts):
    """Report actual observation gaps without treating a worker as its own judge.

    This is local runtime evidence only. An authenticated independent monitor
    remains required for acceptance and incident clearance.
    """
    held = [row["id"] for row in rows if row["runtime_state"].startswith("HOLD_")]
    partial = [row["id"] for row in rows if row["runtime_state"] == "PARTIAL_TICK_RECEIPT_REVIEW"]
    # Include missing/unknown tick receipts rather than dropping partial lanes
    # out of the observation inventory entirely.
    classified = set(held + partial)
    unobserved = [row["id"] for row in rows if row["id"] not in classified
                  and row["runtime_state"] != "PLAN_ONLY"]
    planned = [row["id"] for row in rows if row["runtime_state"] == "PLAN_ONLY"]
    return {"state": "INDEPENDENT_EVIDENCE_REQUIRED", "held_processes": held,
            "partial_processes": partial, "unobserved_processes": unobserved,
            "plan_only_processes": planned, "tick_observation": receipts.get("state", "UNKNOWN"),
            "independent_monitor_verified": False, "clearance_authorized": False,
            "accepted_process_count": 0}


def routing_report(env, receipts, *, clock=time.time):
    if set(ROUTES) != set(PROCESS_IDS):
        raise RuntimeError("Process inventory mismatch")
    if not isinstance(receipts,dict):
        receipts={"state":"HOLD_INVALID_TICK_RECEIPT","latest":None}
    latest=receipts.get("latest")
    # Accept only states that the receipt reader/classifier can produce.
    # A caller cannot inject a process-specific or accepted runtime state.
    valid_states=("RECEIPT_PRESENT","NO_TICK_RECEIPT","HOLD_PERSISTENT_POSTGRES",
                  "HOLD_TICK_MIGRATION","HOLD_RECEIPT_UNAVAILABLE",
                  "HOLD_INVALID_TICK_RECEIPT","HOLD_STALE_TICK_RECEIPT",
                  "HOLD_TICK_RECONCILIATION")
    if (receipts.get("state") not in valid_states
            or (receipts.get("state")=="NO_TICK_RECEIPT" and latest is not None)):
        receipts={"state":"HOLD_INVALID_TICK_RECEIPT","latest":None}
        latest=None
    # Revalidate a positive observation at the consumer boundary.
    if receipts.get("state")=="RECEIPT_PRESENT":
        observed=classify_tick(latest,clock=clock)
        if observed!="RECEIPT_PRESENT":
            receipts={**receipts,"state":observed if observed.startswith("HOLD_")
                      else "HOLD_INVALID_TICK_RECEIPT"}
    rows=[]
    for pid in PROCESS_IDS:
        route,trigger,scope=ROUTES[pid]
        state="NOT_OBSERVED"
        if route=="HOLD_SHARED_LEDGER":
            state="HOLD_SHARED_LEDGER_AND_WORKER"
        elif route=="VERCEL_NATIVE_PARTIAL":
            state=("HOLD_NATIVE_DISABLED" if not native_enabled(env) else
                   "PARTIAL_TICK_RECEIPT_REVIEW" if latest and receipts.get("state") == "RECEIPT_PRESENT" else receipts.get("state","NO_TICK_RECEIPT"))
        elif route=="PLAN_ONLY":
            state="PLAN_ONLY"
        rows.append({"id":pid,**owner_for(pid),"route":route,"trigger":trigger,"scope":scope,
                     "runtime_state":state,"acceptance":"NOT_VERIFIED"})
    from hdvia_process_registry import ABILITY_GROUPS
    states = {row["id"]:row["runtime_state"] for row in rows}
    group_states = {name:dict(Counter(states[pid] for pid in ids))
                    for name,ids in ABILITY_GROUPS.items()}
    weather_work = ("NOT_OBSERVED" if not native_enabled(env) or receipts.get("state")!="RECEIPT_PRESENT" or not isinstance(latest,dict)
                    or not weather_counts_valid(latest.get("weather_count"),latest.get("weather_failed"))
                    or latest.get("weather_failed")!=0 else
                    "IDLE_NO_DUE_WEATHER" if latest["weather_count"]==0 else "WEATHER_WORK_OBSERVED")
    return {"inventory_total":len(rows),"routes":dict(Counter(row["route"] for row in rows)),
            "weather_work":weather_work,
            "group_runtime_states":group_states,
            "native_owner":native_owns(env),"native_enabled":native_enabled(env),
            "tick_receipt":receipts,"processes":rows,"all_processes_running":False,
            "supervision":supervision_review(rows, receipts),
            "technical_followup":technical_followup(rows),
            "formal_acceptance":"NOT_VERIFIED"}

def technical_followup(rows):
    # Use the existing supervised evolution owner; no new executor or score.
    from hdvia_evolution_control import technical_runtime_review
    return technical_runtime_review(rows)

def runtime_report(db, env):
    return routing_report(env,read_receipts(db))
