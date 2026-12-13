"""MET Norway Locationforecast JSON: offline candidate normalization.

Not an Open-Meteo-compatible live response. No invented precipitation
probability, WMO code, daily extrema, or verified weather warning. No HTTP.
The provider's service terms and shared cache must be approved separately.
"""
import math
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

LOCAL=ZoneInfo("Asia/Ho_Chi_Minh")

def number(value):
    return type(value) in (int,float) and math.isfinite(value)

def stamp(value):
    if not isinstance(value,str):
        raise ValueError("Missing timestamp")
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.tzinfo is None:
        raise ValueError("Timestamp must be aware")
    return t

def normalize(payload, lat, lon, *, days=7, now=None):
    base={"provider":"met_norway","attribution":"MET Norway (CC BY 4.0)",
          "source_url":"https://api.met.no/weatherapi/locationforecast/2.0/documentation",
          "derived_product":True,"external_calls":0,"live":False,
          "publication_authorized":False,"official_warning_verified":False,
          "required_shared_cache_seconds":10800,"status":"INVALID_PREVIEW","days":[]}
    try:
        instant=now or datetime.now(timezone.utc)
        if (instant.tzinfo is None or type(days) is not int or not 1<=days<=7
            or not number(lat) or not number(lon) or not -90<=lat<=90 or not -180<=lon<=180):
            return base
        coords=payload["geometry"]["coordinates"]
        if (payload.get("type")!="Feature" or payload["geometry"].get("type")!="Point"
            or not isinstance(coords,list) or len(coords)<2
            or not all(number(v) for v in coords[:2])
            or abs(coords[0]-lon)>0.00011 or abs(coords[1]-lat)>0.00011):
            return base
        props=payload["properties"]
        updated=stamp(props["meta"]["updated_at"])
        if updated>instant:
            return base
        if instant-updated>timedelta(hours=12):
            return {**base,"status":"STALE_PREVIEW","model_updated_at":updated.isoformat()}
        units=props["meta"]["units"]
        if units.get("air_temperature")!="celsius" or units.get("wind_speed")!="m/s":
            return base
        series=props["timeseries"]
        if not isinstance(series,list) or not 1<=len(series)<=300:
            return base
        today=instant.astimezone(LOCAL).date()
        grouped={}
        seen=set()
        for row in series:
            when=stamp(row["time"])
            if when in seen:
                return base
            seen.add(when)
            day=when.astimezone(LOCAL).date()
            if not today<=day<today+timedelta(days=days) or when<instant:
                continue
            detail=row["data"]["instant"]["details"]
            temp,wind=detail.get("air_temperature"),detail.get("wind_speed")
            if not number(temp) or not number(wind) or wind<0:
                continue
            bucket=grouped.setdefault(day,[])
            bucket.append({"time":when,"temperature":temp,"wind_kmh":wind*3.6})
        out=[]
        for day,items in sorted(grouped.items()):
            times=sorted(r["time"] for r in items)
            out.append({"date":day.isoformat(),"samples":len(items),
                "sample_start":times[0].isoformat(),"sample_end":times[-1].isoformat(),
                "sampled_temperature_min_c":min(r["temperature"] for r in items),
                "sampled_temperature_max_c":max(r["temperature"] for r in items),
                "sampled_wind_max_kmh":round(max(r["wind_kmh"] for r in items),2),
                "precipitation_probability_pct":None,
                "weather_code":None,"full_day_extrema_verified":False})
        return {**base,"status":"OFFLINE_CANDIDATE" if out else "NO_FORECAST_SAMPLES",
            "model_updated_at":updated.isoformat(),"requested_days":days,
            "all_requested_dates_present":len(out)==days,"days":out}
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
        return base
