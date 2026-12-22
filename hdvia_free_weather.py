"""Anonymous Visual Crossing Timeline. No API key, redirects or client-side calls."""
import json
import gzip
import io
import zlib
import logging
log = logging.getLogger(__name__)
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
from weather_shared import FIELDS,LOCAL,scope
from hdvia_weather_cache import complete

SOURCE="https://www.visualcrossing.com/"
BASE="https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"
# Display categories only. Do not infer intensity from the icon.
ICONS={"clear-day":0,"clear-night":0,"partly-cloudy-day":2,"partly-cloudy-night":2,
       "cloudy":3,"fog":45,"rain":61,"snow":71,"showers-day":80,"showers-night":80,
       "thunder-rain":95,"thunder-showers-day":95,"thunder-showers-night":95}


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def convert(raw,lat,lon,days,day):
    rows=raw.get("days")
    if not isinstance(rows,list) or len(rows)!=days or raw.get("tzoffset")!=7:
        raise ValueError("invalid forecast range")
    zone=raw.get("timezone")
    if zone not in ("Asia/Ho_Chi_Minh","Asia/Saigon","Asia/Bangkok","Asia/Vientiane","Asia/Phnom_Penh"):
        raise ValueError("unknown forecast zone")
    # IANA links may be excluded from minimal tzdata packages.
    local=LOCAL if zone in ("Asia/Saigon","Asia/Ho_Chi_Minh") else ZoneInfo("Asia/Bangkok")
    for i in range(days+1):
        boundary=datetime.combine(day+timedelta(days=i),datetime.min.time())
        if boundary.replace(tzinfo=local).utcoffset()!=boundary.replace(tzinfo=LOCAL).utcoffset():
            raise ValueError("different day boundary")
    daily={key:[] for key in ("time",*FIELDS)}
    for row in rows:
        if not isinstance(row,dict) or row.get("icon") not in ICONS:
            raise ValueError("unknown forecast category")
        daily["time"].append(row.get("datetime"))
        daily["weather_code"].append(ICONS[row["icon"]])
        for dst,src in (("temperature_2m_min","tempmin"),("temperature_2m_max","tempmax"),
                        ("precipitation_probability_max","precipprob"),
                        ("wind_speed_10m_max","windspeed"),("precipitation_sum","precip")):
            daily[dst].append(row.get(src))
    result={"ok":True,"provider":"visual_crossing","source_url":SOURCE,
            "attribution":"Visual Crossing Weather · https://www.visualcrossing.com/",
            "status_code":200,"attempts":1,"data":{"daily":daily,
            "daily_units":{"time":"iso8601",**FIELDS},"timezone":"Asia/Ho_Chi_Minh","provider_timezone":zone,
            "latitude":raw.get("latitude"),"longitude":raw.get("longitude"),"utc_offset_seconds":25200}}
    if not complete(result,lat,lon,days,day,"visual_crossing"):
        raise ValueError("incomplete forecast")
    return result


def fetch(lat,lon,days):
    today=datetime.now(LOCAL).date()
    scope(lat,lon,days,datetime.now(LOCAL).timestamp())
    url=(f"{BASE}{lat:.4f},{lon:.4f}?unitGroup=metric&include=days"
         "&contentType=json&appid=hdvia.vn&elements=datetime,tempmax,tempmin,precipprob,precip,windspeed,icon")
    request=Request(url,headers={"Accept-Encoding":"gzip","User-Agent":"HDVIA/1.0 (+https://hdvia.vn)"})
    failure={"ok":False,"provider":"visual_crossing","attempts":1}
    try:
        with build_opener(DirectOnly()).open(request,timeout=4) as response:
            if response.status!=200 or response.geturl()!=url:
                return {**failure,"failure_class":"INVALID_RESPONSE"}
            body=response.read(100001)
            if len(body)>100000:
                raise ValueError("response too large")
            if response.headers.get("Content-Encoding","").lower()=="gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
                    body=stream.read(100001)
                if len(body)>100000:
                    raise ValueError("expanded response too large")
            raw=json.loads(body)
            if isinstance(raw,dict) and isinstance(raw.get("days"),list):
                raw["days"]=raw["days"][:days]
            try:
                return convert(raw,lat,lon,days,today)
            except (ValueError,TypeError,AttributeError):
                rows=raw.get("days") if isinstance(raw,dict) else None
                log.warning("VC invalid forecast days=%d offset7=%s zone_valid=%s fields_ok=%s icons_ok=%s",
                            len(rows) if isinstance(rows,list) else -1,
                            isinstance(raw,dict) and raw.get("tzoffset")==7,
                            isinstance(raw,dict) and raw.get("timezone") in ("Asia/Ho_Chi_Minh","Asia/Saigon","Asia/Bangkok","Asia/Vientiane","Asia/Phnom_Penh"),
                            isinstance(rows,list) and all(isinstance(row,dict) and all(row.get(k) is not None for k in
                            ("datetime","tempmax","tempmin","precipprob","precip","windspeed")) for row in rows),
                            isinstance(rows,list) and all(isinstance(row,dict) and row.get("icon") in ICONS for row in rows))
                raise
    except HTTPError as exc:
        try:
            info=exc.read(1024).decode("utf8","replace").lower()
        except Exception:
            info=""
        hints=tuple(h for h in ("key","limit","location","invalid","parameter","anonymous","account","date","access","format","permission","request","element","address","registration","required","ip address") if h in info)
        log.warning("VC upstream HTTP %s categories=%s",exc.code,hints)
        delay=exc.headers.get("Retry-After","") if exc.headers else ""
        exc.close()
        return {**failure,"status_code":exc.code,"failure_class":"HTTP_ERROR",
                "retry_after_seconds":int(delay) if delay.isdigit() else 900}
    except (OSError,EOFError,zlib.error,ValueError,AttributeError,TypeError) as exc:
        log.warning("VC unavailable %s",type(exc).__name__)
        return {**failure,"failure_class":"UNVERIFIED_FORECAST"}
