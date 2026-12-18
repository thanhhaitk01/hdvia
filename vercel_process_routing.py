"""Runtime routing and evidence for the original 28 process identifiers.

The central Vercel control plane is an inventory and coordination boundary.
Only the existing bounded weather lane is a native scheduled executor.
Other processes retain their existing handlers or explicit execution holds.
No scheduler rights are granted by this routing table.
"""
from collections import Counter
from hdvia_evolution_control import PROCESS_IDS
from vercel_automation_tick import native_enabled, native_owns

# route, trigger, scope: do not imply full implementation or acceptance.
ROUTES = {
    "01": ("HOLD_SHARED_LEDGER", "DUE_RESEARCH", "Knowledge gap discovery"),
    "02": ("HOLD_SHARED_LEDGER", "DUE_RESEARCH", "Source discovery"),
    "03": ("HOLD_SHARED_LEDGER", "REVIEW", "Evidence verification"),
    "04": ("HOLD_SHARED_LEDGER", "REVIEW", "Identity and duplicate review"),
    "05": ("HOLD_SHARED_LEDGER", "REVIEW", "Image identity and rights"),
    "06": ("HOLD_SHARED_LEDGER", "DUE_RESEARCH", "Knowledge freshness"),
    "07": ("VERCEL_ADMIN_EVENT", "ADMIN_REQUEST", "Existing learning-loop planner; research hold retained"),
    "08": ("VERCEL_REQUEST", "USER_REQUEST", "Existing journey analysis"),
    "09": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Tracked weather only; other risk/route work on request"),
    "10": ("GITHUB_INDEPENDENT", "QA_RUN", "Independent answer evaluation"),
    "11": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "Guide verification; existing approval rules"),
    "12": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "Partner verification; Shopping manual"),
    "13": ("VERCEL_ADMIN_EVENT", "APPLICATION_REVIEW", "License lifecycle; scheduled recheck not established"),
    "14": ("VERCEL_ADMIN_EVENT", "ADMIN_REQUEST", "Role moderation; no automatic privilege changes"),
    "15": ("VERCEL_CHAMPIONSHIP_EVENT", "ADMIN_OR_EXAM", "Question bank review"),
    "16": ("VERCEL_CHAMPIONSHIP_EVENT", "EXAM_REQUEST", "Existing exam rules and scoring"),
    "17": ("VERCEL_CHAMPIONSHIP_EVENT", "EXAM_RESULT", "Rankings and recognition"),
    "18": ("GITHUB_INDEPENDENT", "QA_RUN", "Parallel technical diagnostics"),
    "19": ("GITHUB_INDEPENDENT", "QA_RUN", "Error review and patch proposals"),
    "20": ("GITHUB_INDEPENDENT", "QA_RUN", "Independent cost, performance and recovery audit"),
    "21": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Durable scheduled slot deduplication only"),
    "22": ("HOLD_SHARED_LEDGER", "REVIEW", "Scope and publication gates preserved"),
    "23": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Bounded weather and provider budget only"),
    "24": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Durable tick receipt; research checkpoint still held"),
    "25": ("GITHUB_INDEPENDENT", "QA_RUN", "Independent regression and progress"),
    "26": ("VERCEL_NATIVE_PARTIAL", "DUE_TICK", "Cron authentication and stop control; existing admin rules"),
    "27": ("PLAN_ONLY", "RELEASE_REVIEW", "Project 180 remains locked pending approval"),
    "28": ("PLAN_ONLY", "INCIDENT_REVIEW", "Bounded recovery proposals; no automatic repair or deploy"),
}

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
        rows.append({"id":pid,"route":route,"trigger":trigger,"scope":scope,
                     "runtime_state":state,"acceptance":"NOT_VERIFIED"})
    return {"inventory_total":len(rows),"routes":dict(Counter(row["route"] for row in rows)),
            "native_owner":native_owns(env),"native_enabled":native_enabled(env),
            "tick_receipt":receipts,"processes":rows,"all_processes_running":False,
            "formal_acceptance":"NOT_VERIFIED"}

def runtime_report(db, env):
    return routing_report(env,read_receipts(db))
