"""Runtime routing and evidence for the original 28 process identifiers.

The central Vercel control plane is an inventory and coordination boundary.
Only the existing bounded weather lane is a native scheduled executor.
Other processes retain their existing handlers or explicit execution holds.
No scheduler rights are granted by this routing table.
"""
from collections import Counter
from hdvia_process_registry import PROCESS_IDS, ROUTES, owner_for
from vercel_automation_tick import native_enabled, native_owns



def read_receipts(db):
    c = db()
    try:
        if c.backend != "postgres":
            return {"state":"HOLD_PERSISTENT_POSTGRES","latest":None}
        c.execute("SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout = '2s'")
        present=c.execute("SELECT to_regclass('public.hdvia_native_automation_tick') IS NOT NULL AS present").fetchone()
        if not present or not present["present"]:
            return {"state":"HOLD_TICK_MIGRATION","latest":None}
        row=c.execute("SELECT slot,status,weather_count,weather_failed FROM public.hdvia_native_automation_tick ORDER BY slot DESC LIMIT 1").fetchone()
        latest=dict(row) if row else None
        return {"state":"RECEIPT_PRESENT" if latest else "NO_TICK_RECEIPT","latest":latest}
    except Exception:
        return {"state":"HOLD_RECEIPT_UNAVAILABLE","latest":None}
    finally:
        c.close()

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


def routing_report(env, receipts):
    if set(ROUTES) != set(PROCESS_IDS):
        raise RuntimeError("Process inventory mismatch")
    latest=receipts.get("latest")
    rows=[]
    for pid in PROCESS_IDS:
        route,trigger,scope=ROUTES[pid]
        state="NOT_OBSERVED"
        if route=="HOLD_SHARED_LEDGER":
            state="HOLD_SHARED_LEDGER_AND_WORKER"
        elif route=="VERCEL_NATIVE_PARTIAL":
            state=("HOLD_NATIVE_DISABLED" if not native_enabled(env) else
                   "PARTIAL_TICK_RECEIPT_REVIEW" if latest else receipts.get("state","NO_TICK_RECEIPT"))
        elif route=="PLAN_ONLY":
            state="PLAN_ONLY"
        rows.append({"id":pid,**owner_for(pid),"route":route,"trigger":trigger,"scope":scope,
                     "runtime_state":state,"acceptance":"NOT_VERIFIED"})
    from hdvia_process_registry import ABILITY_GROUPS
    states = {row["id"]:row["runtime_state"] for row in rows}
    group_states = {name:dict(Counter(states[pid] for pid in ids))
                    for name,ids in ABILITY_GROUPS.items()}
    return {"inventory_total":len(rows),"routes":dict(Counter(row["route"] for row in rows)),
            "group_runtime_states":group_states,
            "native_owner":native_owns(env),"native_enabled":native_enabled(env),
            "tick_receipt":receipts,"processes":rows,"all_processes_running":False,
            "supervision":supervision_review(rows, receipts),
            "formal_acceptance":"NOT_VERIFIED"}

def runtime_report(db, env):
    return routing_report(env,read_receipts(db))
