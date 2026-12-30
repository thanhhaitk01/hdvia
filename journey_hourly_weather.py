"""Bounded, optional hourly forecast screening for explicit programme windows.

Rain probability and precipitation weather codes refer to the preceding hour;
wind and temperature are instantaneous model samples. No interpolation, route
passage-time assertion, or downgrade of daily/official warnings.
"""
from datetime import date, datetime, time, timedelta, timezone
import math
import re
from weather_tour_analysis import LOCAL, planning_metric
from journey_alert_overlap import programme_window
from journey_risk_evidence import forecast_risk_evidence, LEVELS

HOURLY_FIELDS={"precipitation_probability":("rain","%"),"wind_speed_10m":("wind","km/h"),
               "temperature_2m":("tmax","°C"),"weather_code":("code","wmo code")}
HOUR=timedelta(hours=1)
MAX_AGE=timedelta(minutes=15)


def _aware(value):
    try:
        if type(value) in (int,float) and math.isfinite(value):
            return datetime.fromtimestamp(value,timezone.utc)
        if not isinstance(value,str): return None
        stamp=datetime.fromisoformat(value.replace("Z","+00:00"))
        return stamp if stamp.utcoffset() is not None else None
    except (TypeError,ValueError,OverflowError,OSError):
        return None


def _local_hour(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):00",value):
        return None
    try:return datetime.fromisoformat(value).replace(tzinfo=LOCAL)
    except ValueError:return None


def _fresh(value,now):
    stamp=_aware(value)
    return bool(stamp and now.utcoffset() is not None and timedelta(0)<=now-stamp<MAX_AGE)


def hourly_packets(result, lat, lon, today, *, now):
    """Return per-date packets only from a fresh, exact-scope Open-Meteo receipt."""
    if not isinstance(result,dict) or result.get("ok") is not True or result.get("provider")!="open_meteo":
        return {}
    data=result.get("data")
    freshness=result.get("freshness") or {}
    state=freshness.get("state")
    fetched_at=result.get("fetched_at") or freshness.get("fetched_at")
    if not isinstance(data,dict) or state not in {"LIVE","CACHE"} or not _fresh(fetched_at,now):
        return {}
    if data.get("utc_offset_seconds")!=25200 or data.get("timezone") not in {LOCAL.key,"Asia/Saigon"}:
        return {}
    coords=(data.get("latitude"),data.get("longitude"),lat,lon)
    if not all(type(x) in (int,float) and math.isfinite(x) for x in coords):
        return {}
    if abs(coords[0]-lat)>0.2 or abs(coords[1]-lon)>0.2:
        return {}
    hourly,units=data.get("hourly"),data.get("hourly_units")
    if not isinstance(hourly,dict) or not isinstance(units,dict) or units.get("time")!="iso8601":
        return {}
    if any(str(units.get(k,"")).casefold()!=v[1].casefold() for k,v in HOURLY_FIELDS.items()):
        return {}
    stamps=hourly.get("time")
    if not isinstance(stamps,list) or not 1<=len(stamps)<=16*24:
        return {}
    if any(not isinstance(hourly.get(k),list) or len(hourly[k])!=len(stamps) for k in HOURLY_FIELDS):
        return {}
    start=datetime.combine(today,time(),LOCAL)
    end=start+timedelta(days=7)
    indexed={}
    conflicts=set()
    for i,raw in enumerate(stamps):
        stamp=_local_hour(raw)
        if not stamp or not start<=stamp<=end:
            continue
        row={"provider_state":state,"provider":"open_meteo"}
        for k,(metric,unit) in HOURLY_FIELDS.items():
            value=planning_metric({metric:hourly[k][i], "provider_state":state},metric)
            if value is not None:row[metric]=value
        if stamp in indexed and indexed[stamp]!=row:conflicts.add(stamp)
        else:indexed[stamp]=row
    packets={}
    for day_offset in range(7):
        a=start+timedelta(days=day_offset);b=a+timedelta(days=1)
        rows=[{"time":t.isoformat(),**indexed[t]} for t in sorted(indexed) if a<=t<=b and t not in conflicts]
        if rows:
            packets[a.date().isoformat()]={"date":a.date().isoformat(),"source":"open_meteo",
                 "provider_state":state,"fetched_at":_aware(fetched_at).isoformat(),"samples":rows}
    return packets


def review_hourly_window(packet, window, target_date, *, now):
    base={"date":target_date,"state":"HOURLY_UNCONFIRMED","level":"UNKNOWN","signals":[],
          "missing_samples":None,"window":[x.isoformat() for x in window] if window else None,
          "continuous_coverage_verified":False,"safety_clearance":False}
    if (not window or not isinstance(packet,dict) or packet.get("date")!=target_date
            or packet.get("source")!="open_meteo" or packet.get("provider_state") not in {"LIVE","CACHE"}
            or not _fresh(packet.get("fetched_at"),now) or window[0]<now):
        return base
    a,b=window
    raw=packet.get("samples")
    if not isinstance(raw,list) or len(raw)>25:
        return base
    index={};conflicts=set()
    for row in raw:
        if not isinstance(row,dict):continue
        stamp=_aware(row.get("time"))
        if not stamp or stamp.minute or stamp.second or stamp.microsecond:continue
        if stamp in index and index[stamp]!=row:conflicts.add(stamp)
        else:index[stamp]=row
    cursor=a.replace(minute=0,second=0,microsecond=0)
    signals=[]; missing=0; expected=0; instant_expected=0
    # Each metric is checked at the times to which the provider says it applies.
    while cursor<=b+HOUR:
        for metric in ("rain","code","wind","tmax"):
            preceding=metric in {"rain","code"}
            applicable=(cursor-HOUR<b and a<cursor) if preceding else (a<=cursor<b)
            if not applicable:continue
            expected+=1
            if not preceding:instant_expected+=1
            row=index.get(cursor) if cursor not in conflicts else None
            value=planning_metric(row,metric)
            if value is None:
                missing+=1;continue
            # Severe WMO codes used here are precipitation/dong codes only.
            derived=forecast_risk_evidence([{"date":target_date, metric:value,
                 "provider_state":packet["provider_state"],"provider":"open_meteo",
                 "fetched_at":packet["fetched_at"]}])["signals"]
            for signal in derived:
                signals.append({**signal,"sample_time":cursor.isoformat(),
                    "metric_time_basis":"PRECEDING_HOUR" if preceding else "INSTANT_SAMPLE"})
        cursor+=HOUR
    # Sub-hour windows may have no instant model sample, never report complete.
    complete=bool(expected and not missing and instant_expected)
    level=max((s["level"] for s in signals),key=LEVELS.index,default="LOW" if complete else "UNKNOWN")
    return {**base,"state":"HOURLY_SAMPLES_AVAILABLE" if complete else
             "HOURLY_PARTIAL" if expected>missing else "HOURLY_UNCONFIRMED",
            "level":level,"signals":signals,"missing_samples":missing,
            "expected_samples":expected,"fetched_at":packet["fetched_at"]}


def activity_hourly_review(operations_day, places, day_forecasts, target_date, *, now):
    """Only source-explicit single-place visits and exact resolved transfer endpoints."""
    if not isinstance(operations_day,dict) or not target_date:return []
    by_name={}
    for p in places:
        if p.get("name"):by_name.setdefault(p["name"],[]).append(p)
    reviews=[]
    def add(name,eid,window,kind):
        exact=by_name.get(name,[])
        if (len(exact)!=1 or not eid or exact[0].get("entity_id")!=eid
                or exact[0].get("resolution_status") in {"AMBIGUOUS","UNRESOLVED"}):return
        rows=[r for r in day_forecasts.get(name,[]) if r.get("date")==target_date]
        packet=rows[0].get("hourly_forecast") if len(rows)==1 else None
        # No expansion into arbitrary hourly tasks when provider is daily-only.
        if packet is None:return
        review=review_hourly_window(packet,window,target_date,now=now)
        reviews.append({**review,"name":name,"entity_id":eid,"scope":kind,
                        "route_passage_time_verified":False})
    activities=operations_day.get("events",[])
    legs=operations_day.get("transfer_segments",[])
    if len(activities)+len(legs)>256:return []
    for event in activities:
        mentions=event.get("source_mentions",[])
        if (event.get("choice") or event.get("extra") or event.get("modes") or len(mentions)!=1
                or not re.match(r"tham quan\b",event.get("text",""),re.I)
                or re.search(r"\b(?:không|hủy|huỷ|bỏ)\b",event.get("text",""),re.I)):
            continue
        name=mentions[0].get("resolved_name")
        p=by_name.get(name,[])
        if len(p)==1:
            window=programme_window({**event,"time_scope":"EVENT_WINDOW","modes":["VISIT"]},target_date)
            add(name,p[0].get("entity_id"),window,"VISIT_WINDOW")
    for leg in legs:
        window=programme_window(leg,target_date)
        for role in ("origin","destination"):
            add(leg.get(role),leg.get(role+"_entity_id"),window,"TRANSFER_ENDPOINT_WINDOW")
    return reviews


def hourly_review_messages(impact, target_date):
    labels={"rain":"xác suất mưa","wind":"gió","tmax":"nhiệt độ","code":"mã thời tiết"}
    units={"rain":"%","wind":" km/h","tmax":"°C","code":""}
    messages=[]
    for review in impact.get("hourly_activity_reviews",[]):
        if review.get("date")!=target_date or not review.get("name"):continue
        bits=[]
        for s in review.get("signals",[]):
            stamp=_aware(s.get("sample_time"))
            key=s.get("metric");val=s.get("value")
            if not stamp or key not in labels or type(val) not in (int,float):continue
            local=stamp.astimezone(LOCAL)
            when=f"{(local-HOUR):%H:%M}–{local:%H:%M}" if s.get("metric_time_basis")=="PRECEDING_HOUR" else f"{local:%H:%M}"
            bits.append(f"{labels[key]} {val:g}{units[key]} ({when})")
        if bits:
            scope=" tại đầu chặng, không phải dọc tuyến" if review.get("scope")=="TRANSFER_ENDPOINT_WINDOW" else ""
            messages.append(f"{review['name']}{scope}: chỉ báo dự báo theo giờ: "+", ".join(dict.fromkeys(bits[:6]))
                            +". Cần kiểm tra điều kiện thực tế; không xác nhận an toàn.")
        if review.get("state")!="HOURLY_SAMPLES_AVAILABLE":
            messages.append(f"{review['name']}: dự báo theo giờ chưa đủ hoặc chưa xác nhận đúng khung giờ; giữ đánh giá theo ngày.")
    return list(dict.fromkeys(messages))[:12]
