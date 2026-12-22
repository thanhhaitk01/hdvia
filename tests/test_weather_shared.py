from datetime import datetime, timezone, date, timedelta
from unittest.mock import Mock
import sqlite3
import pytest
import weather_shared as w

def sample(days=7, *, start=date(2026, 12, 15), lat=16.05, lon=108.2):
    daily={"time":[(start+timedelta(days=i)).isoformat() for i in range(days)]}
    for key,value in (("weather_code",1),("temperature_2m_min",22),("temperature_2m_max",28),
                      ("precipitation_probability_max",30),("wind_speed_10m_max",10),("precipitation_sum",1)):
        daily[key]=[value]*days
    return {"ok":True,"provider":"open_meteo","data":{"latitude":lat,"longitude":lon,
        "utc_offset_seconds":25200,"timezone":"Asia/Ho_Chi_Minh",
        "daily_units":{"time":"iso8601",**w.FIELDS},"daily":daily}}

def test_complete_scope():
    good=sample()
    assert w.complete(good,16.05,108.2,7,date(2026,12,15))
    assert not w.complete(good,16.05,108.2,7,date(2026,12,16))
    assert not w.complete(good,16.05,109.2,7,date(2026,12,15))
    assert not w.complete(sample(3),16.05,108.2,7,date(2026,12,15))

@pytest.mark.parametrize("key,bad",[("weather_code",True),("precipitation_probability_max",101),
                                  ("wind_speed_10m_max",-1),("precipitation_sum",float("nan")),
                                  ("temperature_2m_min",50)])
def test_invalid_metric(key,bad):
    value=sample()
    value["data"]["daily"][key][0]=bad
    assert not w.complete(value,16.05,108.2,7,date(2026,12,15))

def test_units_and_midnight():
    value=sample()
    value["data"]["daily_units"]["wind_speed_10m_max"]="m/s"
    assert not w.complete(value,16.05,108.2,7,date(2026,12,15))
    before=datetime(2026,12,15,16,59,tzinfo=timezone.utc)
    after=datetime(2026,12,15,17,1,tzinfo=timezone.utc)
    assert w.scope(16.05,108.2,7,before.timestamp())[0]!=w.scope(16.05,108.2,7,after.timestamp())[0]
    assert w.watch_cutoff(after)=="2026-12-15T17:00:00Z"
    assert w.watch_cutoff(before)=="2026-12-15T16:29:00Z"

@pytest.mark.parametrize("value,expected",[
    ({"status_code":429,"retry_after_seconds":3600},3600),
    ({"status_code":429,"retry_after_seconds":0.5},60),
    ({"failure_class":"RATE_LIMIT_COOLDOWN","retry_after_seconds":900},900),
    ({"status_code":429,"retry_after_seconds":float("nan")},60),
    ({"ok":True},2)])
def test_retry_delay(value,expected):
    assert w.retry_delay(value)==expected

def test_missing_gate_does_not_call_provider():
    provider=Mock()
    out=w.fetch_shared(provider,16,108,7,connect=Mock(side_effect=OSError))
    assert out["failure_class"]=="SHARED_GATE_UNAVAILABLE"
    provider.assert_not_called()

def test_claim_hit_busy_budget_never_call_provider(monkeypatch):
    provider=Mock()
    for prior in ({"ok":True,"cache":"hit"},w.failure("SHARED_PROVIDER_BUSY"),w.failure("SHARED_DAILY_BUDGET")):
        monkeypatch.setattr(w,"_claim",Mock(return_value=prior))
        assert w.fetch_shared(provider,16,108,7,connect=Mock())==prior
    provider.assert_not_called()

def test_receipt_failure_does_not_retry_or_return_live(monkeypatch):
    provider=Mock(return_value=sample())
    monkeypatch.setattr(w,"_claim",Mock(return_value=None))
    monkeypatch.setattr(w,"_finish",Mock(side_effect=OSError))
    out=w.fetch_shared(provider,16,108,7,connect=Mock())
    assert out["ok"] is False and out["failure_class"]=="SHARED_RECEIPT_LOST"
    provider.assert_called_once()

def test_schema_additive_idempotent_sqlite():
    c=sqlite3.connect(":memory:")
    w.create_schema(c);w.create_schema(c)
    assert c.execute("SELECT count(*) FROM hdvia_weather_gate").fetchone()[0]==0
    assert c.execute("SELECT count(*) FROM hdvia_weather_cache").fetchone()[0]==0
    c.close()
