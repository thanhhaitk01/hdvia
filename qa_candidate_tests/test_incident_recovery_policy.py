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
