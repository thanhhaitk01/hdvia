"""Anonymous Visual Crossing Timeline. No API key, redirects or client-side calls."""
import json
from datetime import datetime,timedelta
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
            "status_code":200,"attempts":1,"data":{"daily":daily,
            "daily_units":{"time":"iso8601",**FIELDS},"timezone":raw.get("timezone"),
            "latitude":raw.get("latitude"),"longitude":raw.get("longitude"),"utc_offset_seconds":25200}}
    if not complete(result,lat,lon,days,day,"visual_crossing"):
        raise ValueError("incomplete forecast")
    return result


def fetch(lat,lon,days):
    today=datetime.now(LOCAL).date()
    scope(lat,lon,days,datetime.now(LOCAL).timestamp())
    end=today+timedelta(days=days-1)
    url=(f"{BASE}{lat:.4f},{lon:.4f}/{today}/{end}?unitGroup=metric&include=days"
         "&contentType=json&appid=hdvia.vn&elements=datetime,tempmax,tempmin,precipprob,precip,windspeed,icon")
    request=Request(url,headers={"User-Agent":"HDVIA/1.0 (+https://hdvia.vn)"})
    failure={"ok":False,"provider":"visual_crossing","attempts":1}
    try:
        with build_opener(DirectOnly()).open(request,timeout=4) as response:
            if response.status!=200 or response.geturl()!=url:
                return {**failure,"failure_class":"INVALID_RESPONSE"}
            return convert(json.loads(response.read(100000)),lat,lon,days,today)
    except HTTPError as exc:
        delay=exc.headers.get("Retry-After","") if exc.headers else ""
        exc.close()
        return {**failure,"status_code":exc.code,"failure_class":"HTTP_ERROR",
                "retry_after_seconds":int(delay) if delay.isdigit() else 900}
    except (OSError,ValueError,AttributeError,TypeError):
        return {**failure,"failure_class":"UNVERIFIED_FORECAST"}
