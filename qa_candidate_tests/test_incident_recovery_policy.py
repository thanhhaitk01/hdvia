import pytest
from qa.incident_recovery_policy import classify_incident

def sig(i,kind,monitor="external_a",at=100,component="WEB"):
    return {"signal_id":i,"kind":kind,"monitor_id":monitor,
        "observed_at":at,"component":component}

def test_corroboration_is_not_execution_permission():
    result=classify_incident([sig("a","HEALTH_FAILED"),sig("b","HEALTH_FAILED","external_b")],now=120,stopped=False)
    row=result["incidents"][0]
    assert row["state"]=="CORROBORATED_AVAILABILITY_ALERT"
    assert row["notify_admin"] and row["notify_independent_supervisor"]
    assert not row["notification_delivered"] and not row["execution_authorized"]
    assert not result["monitor_identity_verified"]

def test_security_never_cleared_by_health_signal():
    result=classify_incident([sig("a","INTEGRITY_ALERT"),sig("b","HEALTH_RECOVERED",at=110)],now=120)
    row=result["incidents"][0]
    assert row["state"]=="SUSPECTED_SECURITY_INCIDENT"
    assert row["priority"]=="CRITICAL" and not row["compromise_confirmed"]
    assert "PRESERVE_EVIDENCE" in row["proposed_actions"]
    assert not row["production_write"] and not row["recovery_verified"]

def test_same_monitor_not_independent():
    result=classify_incident([sig("a","HEALTH_FAILED"),sig("b","ERROR_RATE_HIGH")],now=120)
    assert result["incidents"][0]["state"]=="AVAILABILITY_ALERT_UNCONFIRMED"

def test_recovery_still_requires_review():
    result=classify_incident([sig("a","HEALTH_FAILED"),sig("b","HEALTH_RECOVERED",at=110)],now=120)
    assert result["incidents"][0]["state"]=="RECOVERY_OBSERVED_REVIEW_REQUIRED"
    assert not result["incidents"][0]["recovery_verified"]

def test_bad_signals_rejected():
    for rows in ([sig("a","HEALTH_FAILED",at=121)],
                 [sig("a","HEALTH_FAILED"),sig("a","HEALTH_FAILED")],
                 [{**sig("a","HEALTH_FAILED"),"raw_log":"secret"}],
                 [sig("a","UNKNOWN")]):
        with pytest.raises(ValueError):
            classify_incident(rows,now=120)

def test_no_alert_for_healthy_only():
    assert classify_incident([sig("a","HEALTH_RECOVERED")],now=120)["incidents"]==[]


def test_security_latch_survives_expiry_and_healthy_signal():
    from qa.incident_recovery_policy import security_latch
    initial={"revision":0,"latched_components":[]}
    result=security_latch([sig("a","INTEGRITY_ALERT")],initial,now=120,stopped=False)
    assert result["state"]=={"revision":1,"latched_components":["WEB"]}
    assert result["hold_automation"] and result["hold_sensitive_writes"]
    assert len(result["alert_requests"])==1
    assert not result["alert_requests"][0]["notification_delivered"]
    later=security_latch([sig("b","HEALTH_RECOVERED",at=2000)],result["state"],now=2000,stopped=False)
    assert later["state"]==result["state"] and later["hold_automation"]
    assert later["alert_requests"]==[] and not later["release_from_hold_authorized"]
    assert not later["execution_authorized"] and not later["durable_state_verified"]

def test_security_latch_new_component_and_dedup():
    from qa.incident_recovery_policy import security_latch
    prev={"revision":1,"latched_components":["WEB"]}
    result=security_latch([sig("a","CREDENTIAL_ALERT",component="DATABASE"),
        sig("b","INTEGRITY_ALERT")],prev,now=120,stopped=False)
    assert result["state"]=={"revision":2,"latched_components":["DATABASE","WEB"]}
    assert len(result["alert_requests"])==1 and result["alert_requests"][0]["component"]=="DATABASE"
    assert result==security_latch([sig("a","CREDENTIAL_ALERT",component="DATABASE"),
        sig("b","INTEGRITY_ALERT")],prev,now=120,stopped=False)

def test_security_latch_rejects_bad_state_and_defaults_to_stop():
    from qa.incident_recovery_policy import security_latch
    for prev in ({"revision":True,"latched_components":[]},
        {"revision":1,"latched_components":["UNKNOWN"]},
        {"revision":1,"latched_components":["WEB","WEB"]},
        {"revision":1,"latched_components":[],"clear":True}):
        with pytest.raises(ValueError): security_latch([],prev,now=120)
    assert security_latch([],{"revision":0,"latched_components":[]},now=120)["hold_automation"]
