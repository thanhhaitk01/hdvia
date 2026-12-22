"""Opt-in shared weather cache and request gate. No alternate provider or stale success."""
import hashlib
import json
import math
import os
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")
MAX_TTL = 900
DAILY_CAP = 1000
LEASE_SECONDS = 45
FIELDS = {"weather_code":"wmo code","temperature_2m_min":"°C",
          "temperature_2m_max":"°C","precipitation_probability_max":"%",
          "wind_speed_10m_max":"km/h","precipitation_sum":"mm"}
CODES = {0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99}

def create_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS hdvia_weather_gate(
        provider TEXT PRIMARY KEY, token TEXT NOT NULL DEFAULT '',
        lease_until DOUBLE PRECISION NOT NULL DEFAULT 0,
        cooldown_until DOUBLE PRECISION NOT NULL DEFAULT 0,
        budget_day BIGINT NOT NULL DEFAULT -1, used INTEGER NOT NULL DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS hdvia_weather_cache(
        cache_key TEXT PRIMARY KEY, fetched_epoch DOUBLE PRECISION NOT NULL,
        expires_epoch DOUBLE PRECISION NOT NULL, payload TEXT NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_hdvia_weather_expiry ON hdvia_weather_cache(expires_epoch)")

def number(x):
    return type(x) in (int,float) and math.isfinite(x)

def scope(lat,lon,days,now):
    if not (number(lat) and number(lon) and -90<=lat<=90 and -180<=lon<=180
            and type(days) is int and 1<=days<=16):
        raise ValueError("Invalid weather scope")
    day=datetime.fromtimestamp(now,LOCAL).date()
    key=hashlib.sha256(json.dumps([float(lat)+0.0,float(lon)+0.0,days,day.isoformat()],
                                 separators=(",",":")).encode()).hexdigest()
    return key,day

def complete(result,lat,lon,days,day,provider="open_meteo"):
    if not isinstance(result,dict) or result.get("ok") is not True or result.get("provider")!=provider or provider not in {"open_meteo","visual_crossing"}:
        return False
    data=result.get("data")
    if not isinstance(data,dict) or data.get("utc_offset_seconds")!=25200 or data.get("timezone") not in {"Asia/Ho_Chi_Minh","Asia/Saigon"}:
        return False
    if not all(number(data.get(k)) for k in ("latitude","longitude")):
        return False
    if abs(data["latitude"]-lat)>0.2 or abs(data["longitude"]-lon)>0.2:
        return False
    daily,units=data.get("daily"),data.get("daily_units")
    if not isinstance(daily,dict) or not isinstance(units,dict):
        return False
    if units.get("time")!="iso8601" or any(units.get(k)!=v for k,v in FIELDS.items()):
        return False
    if daily.get("time")!=[(day+timedelta(days=i)).isoformat() for i in range(days)]:
        return False
    for k in FIELDS:
        vals=daily.get(k)
        if not isinstance(vals,list) or len(vals)!=days or not all(number(v) for v in vals):
            return False
    return all(type(daily["weather_code"][i]) is int and daily["weather_code"][i] in CODES
               and daily["temperature_2m_min"][i]<=daily["temperature_2m_max"][i]
               and 0<=daily["precipitation_probability_max"][i]<=100
               and 0<=daily["wind_speed_10m_max"][i]<=500
               and daily["precipitation_sum"][i]>=0 for i in range(days))

def failure(reason):
    return {"ok":False,"provider":"open_meteo","failure_class":reason,"status_code":None,
            "attempts":0,"cache":"miss","freshness":{"state":"ERROR","fetched_at":None,"age_seconds":None}}

def _open():
    from persistent_db import connect, database_url
    if os.getenv("VERCEL_ENV") not in {"production","preview"} or not database_url():
        raise RuntimeError("Explicit Vercel PostgreSQL environment required")
    from runtime_db_contract import verify_runtime

    connection = connect(None)
    try:
        verify_runtime(connection)
    except Exception:
        connection.close()
        raise
    return connection

def _time(c):
    if c.backend!="postgres":
        raise RuntimeError("Shared weather requires PostgreSQL")
    c.execute("SET LOCAL lock_timeout = '1s'")
    c.execute("SET LOCAL statement_timeout = '2s'")
    return float(c.execute("SELECT EXTRACT(EPOCH FROM clock_timestamp())::double precision AS stamp").fetchone()["stamp"])

def _cached(c,key,now,ttl,lat,lon,days,day,provider="open_meteo"):
    if ttl<=0:
        return None
    row=c.execute("SELECT fetched_epoch,expires_epoch,payload FROM hdvia_weather_cache WHERE cache_key=?",(key,)).fetchone()
    if not row or not 0<=now-row["fetched_epoch"]<ttl or now>=row["expires_epoch"]:
        return None
    try:
        value=json.loads(row["payload"])
    except (TypeError,ValueError):
        return None
    if not complete(value,lat,lon,days,day,provider):
        return None
    return {**value,"attempts":0,"cache":"hit","shared_cache":True,
            "freshness":{"state":"CACHE","fetched_at":row["fetched_epoch"],
                         "age_seconds":round(now-row["fetched_epoch"],1),"ttl_seconds":ttl}}

def retry_delay(result):
    if result.get("status_code")==429 or result.get("failure_class")=="RATE_LIMIT_COOLDOWN":
        delay=result.get("retry_after_seconds")
        return max(60,delay) if number(delay) and delay>=0 else 60
    return 2

def _claim(connect,lat,lon,days,ttl,token,provider="open_meteo"):
    c=connect()
    try:
        now=_time(c)
        key,day=scope(lat,lon,days,now)
        if provider=="visual_crossing":
            key=hashlib.sha256(("vc:"+key).encode()).hexdigest()
        hit=_cached(c,key,now,ttl,lat,lon,days,day,provider)
        if hit is not None:
            c.commit()
            return hit
        c.execute("INSERT INTO hdvia_weather_gate(provider) VALUES(?) ON CONFLICT(provider) DO NOTHING",(provider,))
        gate=c.execute("SELECT * FROM hdvia_weather_gate WHERE provider=? FOR UPDATE",(provider,)).fetchone()
        now=_time(c)
        key,day=scope(lat,lon,days,now)
        if provider=="visual_crossing":
            key=hashlib.sha256(("vc:"+key).encode()).hexdigest()
        hit=_cached(c,key,now,ttl,lat,lon,days,day,provider)
        if hit is not None:
            c.commit()
            return hit
        budget_day=int(now//86400)
        used=gate["used"] if gate["budget_day"]==budget_day else 0
        if gate["cooldown_until"]>now or gate["lease_until"]>now or used>=(180 if provider=="visual_crossing" else DAILY_CAP):
            reason=("SHARED_RATE_LIMIT" if gate["cooldown_until"]>now else
                    "SHARED_PROVIDER_BUSY" if gate["lease_until"]>now else "SHARED_DAILY_BUDGET")
            c.commit()
            return failure(reason)
        c.execute("UPDATE hdvia_weather_gate SET token=?,lease_until=?,budget_day=?,used=? WHERE provider=?",
                  (token,now+LEASE_SECONDS,budget_day,used+1,provider))
        c.commit()
        return None
    finally:
        c.close()

def _finish(connect,token,result,lat,lon,days,ttl,provider="open_meteo"):
    c=connect()
    try:
        _time(c)
        gate=c.execute("SELECT * FROM hdvia_weather_gate WHERE provider=? FOR UPDATE",(provider,)).fetchone()
        now=_time(c)
        if not gate or gate["token"]!=token or gate["lease_until"]<=now:
            return failure("SHARED_RECEIPT_LOST")
        key,day=scope(lat,lon,days,now)
        if provider=="visual_crossing":
            key=hashlib.sha256(("vc:"+key).encode()).hexdigest()
        cooldown=max(gate["cooldown_until"],now+(0 if provider=="visual_crossing" and result.get("ok") is True else retry_delay(result)))
        c.execute("UPDATE hdvia_weather_gate SET token='',lease_until=0,cooldown_until=? WHERE provider=? AND token=?",
                  (cooldown,provider,token))
        valid=complete(result,lat,lon,days,day,provider)
        if valid and ttl>0:
            payload=json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(",",":"))
            if len(payload.encode())<=200_000:
                c.execute("DELETE FROM hdvia_weather_cache WHERE cache_key IN (SELECT cache_key FROM hdvia_weather_cache WHERE expires_epoch<=? ORDER BY expires_epoch LIMIT 64)",(now,))
                c.execute("""INSERT INTO hdvia_weather_cache(cache_key,fetched_epoch,expires_epoch,payload)
                    VALUES(?,?,?,?) ON CONFLICT(cache_key) DO UPDATE SET
                    fetched_epoch=excluded.fetched_epoch,expires_epoch=excluded.expires_epoch,payload=excluded.payload""",
                    (key,now,now+ttl,payload))
        c.commit()
        if valid:
            return {**result,"cache":"miss","shared_cache":False,
                    "freshness":{"state":"LIVE","fetched_at":now,"age_seconds":0,"ttl_seconds":ttl}}
        if result.get("ok") is True:
            return failure("SHARED_INCOMPLETE_FORECAST")
        return {**result,"cache":"miss","freshness":{"state":"ERROR","fetched_at":None,"age_seconds":None}}
    finally:
        c.close()

def fetch_shared(fetch,lat,lon,days,*,ttl=MAX_TTL,connect=_open,provider="open_meteo"):
    try:
        ttl=max(0,min(MAX_TTL,int(ttl)))
        scope(lat,lon,days,datetime.now(timezone.utc).timestamp())
        token=uuid.uuid4().hex
        prior=_claim(connect,lat,lon,days,ttl,token,provider)
    except Exception:
        return failure("SHARED_GATE_UNAVAILABLE")
    if prior is not None:
        return prior
    try:
        result=fetch(lat,lon,days)
        if not isinstance(result,dict):
            result=failure("SHARED_PROVIDER_INVALID")
    except Exception:
        result=failure("SHARED_PROVIDER_EXCEPTION")
    try:
        return _finish(connect,token,result,lat,lon,days,ttl,provider)
    except Exception:
        return failure("SHARED_RECEIPT_LOST")

def watch_cutoff(instant):
    if instant.tzinfo is None:
        raise ValueError("Aware timestamp required")
    utc=instant.astimezone(timezone.utc)
    midnight=instant.astimezone(LOCAL).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
    return max(utc-timedelta(minutes=30),midnight).isoformat(timespec="seconds").replace("+00:00","Z")
