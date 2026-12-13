"""HDVIA Geo-Temporal Intelligence.

Deterministic travel reasoning for Vietnam: place-to-place distance, live road
route when available, route corridor candidates, ETA windows and stop planning.
This layer never invents road distances; when routing is unavailable it labels
straight-line estimates explicitly.
"""
from __future__ import annotations
import math, re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

VERSION = "1.0.0"

def norm(s: Any) -> str:
    return " ".join(re.findall(r"[\wÀ-ỹĐđ]+", str(s or "").lower(), flags=re.UNICODE)).strip()

def exact_vietnam_geocode(name, payload):
    """One exact normalized Vietnam match, never the first approximate hit."""
    import unicodedata
    def key(value):
        raw=unicodedata.normalize("NFKD",str(value or ""))
        plain="".join(c for c in raw if not unicodedata.combining(c)).casefold().replace("đ","d")
        return " ".join(re.findall(r"[a-z0-9]+",plain))
    if not isinstance(payload,dict) or payload.get("ok") is not True:
        return None
    data=payload.get("data")
    rows=data.get("results",[]) if isinstance(data,dict) else data
    query=key(name)
    if not query or not isinstance(rows,list):
        return None
    matches=[]
    for row in rows:
        if not isinstance(row,dict) or str(row.get("country_code") or "").casefold()!="vn":
            continue
        if key(row.get("name"))!=query:
            continue
        try:
            if type(row.get("latitude")) is bool or type(row.get("longitude")) is bool:
                return None
            lat,lon=float(row["latitude"]),float(row["longitude"])
            if not (math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180):
                return None
            matches.append((lat,lon))
        except (TypeError,ValueError,KeyError,OverflowError):
            return None
    return matches[0] if len(matches)==1 else None


def haversine_km(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    R=6371.0088
    p1,p2=math.radians(float(a["lat"])),math.radians(float(b["lat"]))
    dp=math.radians(float(b["lat"])-float(a["lat"]))
    dl=math.radians(float(b["lon"])-float(a["lon"]))
    x=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return round(R*2*math.asin(math.sqrt(x)),1)

def _point(item: Dict[str,Any]) -> Optional[Dict[str,float]]:
    # Prefer a complete explicitly resolved coordinate pair. A catalog
    # lacking coordinates must not hide the result of exact place resolution.
    for c in (item, item.get("catalog")):
        if not isinstance(c, dict):
            continue
        try:
            if isinstance(c.get("lat"), bool) or isinstance(c.get("lon"), bool):
                continue
            lat, lon = float(c["lat"]), float(c["lon"])
            if math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180:
                return {"lat":lat,"lon":lon}
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return None

def route_payload(response: Dict[str, Any]) -> Dict[str, Any]:
    """Decode the real public-provider envelope; HTTP success alone is insufficient."""
    if not isinstance(response, dict) or response.get("ok") is not True:
        return {}
    if response.get("status_code") != 200:
        return {}
    data = response.get("data")
    if not isinstance(data, dict) or data.get("code") != "Ok" or not isinstance(data.get("routes"), list):
        return {}
    return data


def alternative_route_options(response: Dict[str, Any], *, endpoints=None) -> List[Dict[str, Any]]:
    """Keep only distinct, finite, geometry-backed provider route candidates."""
    data = route_payload(response)
    out, seen = [], set()
    for route in data.get("routes", [])[:3]:
        if not isinstance(route, dict):
            continue
        distance, duration = route.get("distance"), route.get("duration")
        if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
               for v in (distance, duration)):
            continue
        geometry = route.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") != "LineString":
            continue
        coordinates = geometry.get("coordinates")
        if not isinstance(coordinates, list) or not 2 <= len(coordinates) <= 100000:
            continue
        if not all(isinstance(p, list) and len(p) == 2
                   and all(type(v) in (int, float) and math.isfinite(v) for v in p)
                   and -180 <= p[0] <= 180 and -90 <= p[1] <= 90 for p in coordinates):
            continue
        # A valid polyline alone does not prove it connects the requested
        # endpoints in the correct order. Permit a bounded road-network snap.
        if endpoints is not None:
            try:
                origin, destination = endpoints
                def near(point, target):
                    return haversine_km({"lat":point[1],"lon":point[0]},
                                        {"lat":target[0],"lon":target[1]}) <= 1.0
                if not near(coordinates[0], origin) or not near(coordinates[-1], destination):
                    continue
            except (TypeError, ValueError, KeyError, IndexError):
                continue
        key = tuple((round(p[0], 5), round(p[1], 5)) for p in coordinates)
        if len(set(key)) < 2 or key in seen:
            continue
        seen.add(key)
        summaries = []
        legs = route.get("legs")
        for leg in legs[:10] if isinstance(legs, list) else []:
            summary = leg.get("summary") if isinstance(leg, dict) else None
            if isinstance(summary, str) and 0 < len(summary) <= 250 and not any(ord(c) < 32 for c in summary):
                summaries.append(summary)
        out.append({"distance_km": round(distance / 1000, 1),
                    "duration_minutes": max(1, round(duration / 60)),
                    "road_summary": "; ".join(dict.fromkeys(summaries))[:500]})
    return out


def route_distance(route_result: Dict[str,Any]) -> Optional[float]:
    try:
        raw=route_result.get("routes",[{}])[0].get("distance",0)
        if type(raw) not in (int,float) or not math.isfinite(raw) or raw <= 0:
            return None
        return round(raw/1000,1)
    except Exception: return None

def route_duration_minutes(route_result: Dict[str,Any]) -> Optional[int]:
    try:
        sec=route_result.get("routes",[{}])[0].get("duration",0)
        if type(sec) not in (int,float) or not math.isfinite(sec) or sec <= 0:
            return None
        return max(1,round(sec/60))
    except Exception: return None

def _near_line(point: Dict[str,float], a: Dict[str,float], b: Dict[str,float], corridor_km: float) -> bool:
    # Equirectangular projection is sufficient for candidate ranking at Vietnam scale.
    lat0=math.radians((a["lat"]+b["lat"])/2)
    def xy(p): return (math.radians(p["lon"])*math.cos(lat0)*6371.0088, math.radians(p["lat"])*6371.0088)
    ax,ay=xy(a); bx,by=xy(b); px,py=xy(point)
    dx,dy=bx-ax,by-ay; denom=dx*dx+dy*dy
    t=max(0,min(1,((px-ax)*dx+(py-ay)*dy)/denom)) if denom else 0
    q={"lat": math.degrees((ay+t*dy)/6371.0088), "lon": math.degrees((ax+t*dx)/(6371.0088*math.cos(lat0)))}
    return haversine_km(point,q) <= corridor_km

def corridor_candidates(origin: Dict[str,Any], destination: Dict[str,Any], places: Iterable[Dict[str,Any]], corridor_km: float=20, limit: int=12) -> List[Dict[str,Any]]:
    a=_point(origin); b=_point(destination)
    if not a or not b: return []
    out=[]
    for item in places:
        p=_point(item)
        if not p or norm(item.get("name")) in {norm(origin.get("name")),norm(destination.get("name"))}: continue
        if _near_line(p,a,b,corridor_km):
            # Rank by closeness to the geometric corridor and destination neutrality.
            out.append({"name":item.get("name"),"lat":p["lat"],"lon":p["lon"],"province":item.get("province") or item.get("region"),"distance_from_origin_km":haversine_km(a,p)})
    out.sort(key=lambda x:x["distance_from_origin_km"])
    return out[:limit]

def plan_stop(origin: Dict[str,Any], destination: Dict[str,Any], *, departure: Optional[str]=None, stop_hour: float=12.0, route_result: Optional[Dict[str,Any]]=None, places: Iterable[Dict[str,Any]]=(), stop_window_minutes: int=60) -> Dict[str,Any]:
    a=_point(origin); b=_point(destination)
    if not a or not b: return {"ok":False,"reason":"MISSING_COORDINATES"}
    road_km=route_distance(route_result or {})
    drive_min=route_duration_minutes(route_result or {})
    straight=haversine_km(a,b)
    if not road_km:
        # Never present this as road distance. Used only to place a rough geographic window.
        road_km=round(straight*1.25,1)
        distance_type="GEOGRAPHIC_ESTIMATE"
    else:
        distance_type="LIVE_ROAD_ROUTE"
    if not drive_min:
        # Conservative planning estimate only; real traffic and breaks can differ.
        drive_min=round((road_km/55.0)*60)
        duration_type="PLANNING_ESTIMATE"
    else: duration_type="LIVE_ROUTE_DURATION"
    dep=None
    if departure:
        try: dep=datetime.fromisoformat(departure.replace("Z","+00:00"))
        except Exception: dep=None
    if dep:
        target=dep+timedelta(minutes=stop_window_minutes/2)
        # Interpret stop_hour in local travel-day time.
        target=target.replace(hour=int(stop_hour),minute=int((stop_hour%1)*60),second=0,microsecond=0)
        if target < dep: target += timedelta(days=1)
        elapsed=max(0,(target-dep).total_seconds()/60)
    else:
        elapsed=drive_min*0.5
    fraction=max(0,min(1,elapsed/drive_min)) if drive_min else .5
    corridor=corridor_candidates(origin,destination,places,corridor_km=25,limit=12)
    # Prefer candidates around the desired elapsed fraction of the trip.
    target_km=road_km*fraction
    corridor.sort(key=lambda x: abs(x["distance_from_origin_km"]-target_km))
    candidates=corridor[:6]
    return {"ok":True,"origin":origin.get("name"),"destination":destination.get("name"),"straight_line_km":straight,"distance_km":road_km,"distance_type":distance_type,"duration_minutes":drive_min,"duration_type":duration_type,"estimated_stop_fraction":round(fraction,2),"estimated_stop_distance_km":round(target_km,1),"stop_window":f"{int(stop_hour):02d}:{int((stop_hour%1)*60):02d} ± {stop_window_minutes//2} phút","corridor_candidates":candidates,"note":"Điểm ăn thực tế phải được kiểm tra dịch vụ, bãi xe, giờ mở cửa và tình trạng LIVE trước khi chốt."}

def classify_temporal_change(previous: Any, current: Any) -> str:
    if previous is None: return "NEW"
    if previous == current: return "UNCHANGED"
    return "CHANGED"

def freshness(updated_at: Optional[str], now: Optional[datetime]=None) -> Dict[str,Any]:
    if not updated_at: return {"status":"UNKNOWN","age_minutes":None}
    try:
        t=datetime.fromisoformat(updated_at.replace("Z","+00:00")); n=now or datetime.now(timezone.utc)
        mins=max(0,(n-t).total_seconds()/60)
    except Exception: return {"status":"UNKNOWN","age_minutes":None}
    status="FRESH" if mins<=60 else "AGING" if mins<=360 else "STALE"
    return {"status":status,"age_minutes":round(mins,1)}
