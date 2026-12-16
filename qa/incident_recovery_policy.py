"""Process 28 incident routing, advisory only.

Input must be collected by an independent trusted monitor. This module does
not authenticate monitors, change runtime state, send alerts, or authorize
production writes. Security incidents must not be treated as routine crashes.
"""
import hashlib
import json
import re

COMPONENTS=frozenset({"WEB","API","WORKER","DATABASE","AUTH","CONTROL_PLANE"})
SIGNALS=frozenset({"HEALTH_FAILED","HEARTBEAT_MISSING","ERROR_RATE_HIGH",
    "INTEGRITY_ALERT","UNAUTHORIZED_ACCESS_ALERT","CREDENTIAL_ALERT",
    "HEALTH_RECOVERED"})
SECURITY=SIGNALS & {"INTEGRITY_ALERT","UNAUTHORIZED_ACCESS_ALERT","CREDENTIAL_ALERT"}
MAX_SIGNAL_AGE=900
MAX_SIGNALS=24

def require(ok,message):
    if not ok:
        raise ValueError(message)

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,
        separators=(",",":")).encode()).hexdigest()

def classify_incident(signals,*,now,stopped=True):
    """Classify bounded, sanitized signal receipts; never execute a recovery."""
    require(type(now) is int and now>=0,"Invalid clock")
    require(isinstance(signals,list) and len(signals)<=MAX_SIGNALS,"Invalid signal inventory")
    seen=set()
    by_component={}
    for row in signals:
        require(isinstance(row,dict) and set(row)=={
            "signal_id","component","kind","observed_at","monitor_id"},"Invalid signal fields")
        require(all(isinstance(row[k],str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",row[k])
            for k in ("signal_id","monitor_id")),"Invalid signal identity")
        require(row["signal_id"] not in seen,"Duplicate signal")
        seen.add(row["signal_id"])
        require(isinstance(row["component"],str) and row["component"] in COMPONENTS
            and isinstance(row["kind"],str) and row["kind"] in SIGNALS,"Invalid signal scope")
        require(type(row["observed_at"]) is int and 0<=now-row["observed_at"]<=MAX_SIGNAL_AGE,
                "Stale or future signal")
        by_component.setdefault(row["component"],[]).append(row)
    incidents=[]
    for component,rows in sorted(by_component.items()):
        security=[r for r in rows if r["kind"] in SECURITY]
        failures=[r for r in rows if r["kind"] not in SECURITY|{"HEALTH_RECOVERED"}]
        healthy=[r for r in rows if r["kind"]=="HEALTH_RECOVERED"]
        # Recovery signals cannot clear a suspected compromise.
        if security:
            state="SUSPECTED_SECURITY_INCIDENT"
            actions=["PRESERVE_EVIDENCE","REQUEST_INDEPENDENT_CONTAINMENT_REVIEW",
                "REQUEST_KNOWN_GOOD_RECOVERY_REVIEW"]
            priority="CRITICAL"
            relevant=security
        elif failures:
            newest=max(r["observed_at"] for r in failures)
            if any(r["observed_at"]>newest for r in healthy):
                state="RECOVERY_OBSERVED_REVIEW_REQUIRED"
                actions=["VERIFY_STABILITY_AND_CHECKPOINT"]
                priority="REVIEW"
            elif len({r["monitor_id"] for r in failures})>=2:
                state="CORROBORATED_AVAILABILITY_ALERT"
                actions=["REQUEST_BOUNDED_RECOVERY_REVIEW","VERIFY_HEALTH_AND_CHECKPOINT"]
                priority="HIGH"
            else:
                state="AVAILABILITY_ALERT_UNCONFIRMED"
                actions=["REQUEST_INDEPENDENT_HEALTH_CHECK"]
                priority="WARNING"
            relevant=failures
        else:
            continue
        incident_id=digest([component,state,sorted(r["signal_id"] for r in relevant)])
        incidents.append({"incident_id":incident_id,"component":component,
            "state":state,"priority":priority,
            "observed_at":max(r["observed_at"] for r in relevant),
            "signal_kinds":sorted({r["kind"] for r in relevant}),
            "proposed_actions":actions,"notify_admin":True,
            "notify_independent_supervisor":True,"notification_delivered":False,
            "compromise_confirmed":False,"recovery_verified":False,
            "execution_authorized":False,"production_write":False,
            "security_policy_change_authorized":False})
    return {"process_id":"28","mode":"INCIDENT_REVIEW_ONLY",
        "stopped":stopped is not False,"incidents":incidents,
        "execution_authorized":False,"production_write":False,
        "monitor_identity_verified":False}


# The external monitor must retain this state in its own protected store.
# Expiry of a signal or recovery of HTTP health never clears the latch.
# This module deliberately has no unlock or action-execution path.
def security_latch(signals, previous, *, now, stopped=True):
    report=classify_incident(signals,now=now,stopped=stopped)
    require(isinstance(previous,dict) and set(previous)=={"revision","latched_components"},
            "Invalid retained security state")
    require(type(previous["revision"]) is int and 0<=previous["revision"]<2**53-1,
            "Invalid security revision")
    old=previous["latched_components"]
    require(isinstance(old,list) and all(isinstance(c,str) and c in COMPONENTS for c in old)
            and old==sorted(set(old)),"Invalid retained components")
    critical=[r for r in report["incidents"] if r["state"]=="SUSPECTED_SECURITY_INCIDENT"]
    active=sorted(set(old)|{r["component"] for r in critical})
    # A global hold is intentionally conservative until an independent
    # controller determines the blast radius. No automatic release.
    state={"revision":previous["revision"]+int(active!=old),"latched_components":active}
    alerts=[{"alert_id":digest(["security-latch-v1",state["revision"],c]),
             "component":c,"priority":"CRITICAL","state":"SECURITY_REVIEW_REQUIRED",
             "notify_admin":True,"notify_independent_supervisor":True,
             "notification_delivered":False} for c in active if c not in old]
    return {"state":state,"expected_prior_revision":previous["revision"],
            "hold_automation":bool(active) or stopped is not False,
            "hold_publication":bool(active),"hold_sensitive_writes":bool(active),
            "alert_requests":alerts,"incident_report":report,
            "durable_state_verified":False,"monitor_identity_verified":False,
            "execution_authorized":False,"production_write":False,
            "release_from_hold_authorized":False}
