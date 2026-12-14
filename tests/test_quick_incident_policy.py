from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest
from quick_incident_policy import build_report, public_candidate, technical_event, admit_report

NOW = datetime(2026, 12, 14, 3, 0, tzinfo=timezone.utc)

def traffic(kind="CONGESTION"):
    return {"kind":kind, "request_id":str(uuid4()), "location":{
        "lat":16.051234, "lon":108.201234, "accuracy_m":20,
        "captured_at":NOW.isoformat(), "consent":True}}

def test_traffic_is_unverified_and_coarsened():
    r=build_report(traffic(),actor_id=1,now=NOW)
    assert r["location"]["lat_cell"]==16.051
    assert "lat" not in r["location"] and "captured_at" not in r["location"]
    assert r["state"]=="UNVERIFIED" and not r["road_identity_verified"]
    assert not r["publication_authorized"] and not r["traffic_clearance"]
    draft=public_candidate(r,now=NOW)
    assert draft["state"]=="UNVERIFIED" and "actor_id" not in draft and "location" not in draft
    assert public_candidate(r,now=NOW+timedelta(minutes=30)) is None

@pytest.mark.parametrize("key,value",[("consent",False),("accuracy_m",101),("lat",float("nan")),
    ("lat",True),("captured_at",(NOW-timedelta(seconds=121)).isoformat()),
    ("captured_at",(NOW+timedelta(seconds=1)).isoformat())])
def test_reject_bad_location(key,value):
    p=traffic(); p["location"][key]=value
    with pytest.raises(ValueError): build_report(p,actor_id=1,now=NOW)

def test_clear_report_cannot_clear_or_publish():
    r=build_report(traffic("CLEAR_REPORTED"),actor_id=2,now=NOW)
    assert not r["traffic_clearance"] and public_candidate(r,now=NOW) is None

def test_private_system_report():
    p={"kind":"LOGIN","request_id":str(uuid4()),"component":"AUTH"}
    r=build_report(p,actor_id=2,now=NOW)
    assert r["lane"]=="PRIVATE_TECHNICAL_REVIEW"
    assert public_candidate(r,now=NOW) is None
    for field in ("location","token","password","stack","actor_id","verified"):
        with pytest.raises(ValueError): build_report({**p,field:"injected"},actor_id=2,now=NOW)

def test_reject_missing_auth_and_forged_ids():
    with pytest.raises(ValueError): build_report(traffic(),actor_id=True,now=NOW)
    with pytest.raises(ValueError): build_report({**traffic(),"request_id":"fake"},actor_id=1,now=NOW)

def test_technical_events_are_fixed_fields_only():
    e=technical_event(component="AI",code="TIMEOUT",status=504,now=NOW)
    assert e["lane"]=="PRIVATE_TECHNICAL_REVIEW" and not e["automatic_repair_authorized"]
    assert "actor_id" not in e
    with pytest.raises(ValueError): technical_event(component="AI",code="token=secret",status=504,now=NOW)

def test_rate_admission_and_expiry():
    assert admit_report([],now=NOW)
    assert not admit_report([NOW-timedelta(seconds=19)],now=NOW)
    assert admit_report([NOW-timedelta(seconds=20)],now=NOW)
    assert not admit_report([NOW-timedelta(minutes=i+1) for i in range(12)],now=NOW)
    assert admit_report([NOW-timedelta(hours=1)],now=NOW)
