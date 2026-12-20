"""Pure Open-Meteo multi-location planning and response validation.

No HTTP, credentials, cost authorization or provider freshness assertion.
Returned coordinates describe grid cells, not the exact requested landmarks.
Ambiguous correspondence is held rather than assigned by proximity/order.
"""
import math
from weather_tour_analysis import daily_rows,align_forecast_slots,FIELDS

def _coord(lat,lon):
    return (type(lat) in (int,float) and type(lon) in (int,float)
            and math.isfinite(lat) and math.isfinite(lon)
            and -90<=lat<=90 and -180<=lon<=180)

def batch_parameters(points):
    if not isinstance(points,list) or not 2<=len(points)<=8:
        raise ValueError("Two to eight reviewed points required")
    ids=set()
    for point in points:
        if (not isinstance(point,dict) or not isinstance(point.get("id"),str)
                or not point["id"] or point["id"] in ids
                or not _coord(point.get("lat"),point.get("lon"))):
            raise ValueError("Invalid point")
        ids.add(point["id"])
    return {"latitude":",".join(str(p["lat"]) for p in points),
            "longitude":",".join(str(p["lon"]) for p in points),
            "timezone":"Asia/Ho_Chi_Minh","forecast_days":7,
            "temperature_unit":"celsius","wind_speed_unit":"kmh","precipitation_unit":"mm",
            "daily":",".join(FIELDS.values())}

def validate_batch(points,body,today):
    batch_parameters(points)
    hold={"state":"HOLD_BATCH_LOCATION_OR_RESPONSE","locations":{},
          "live_verified":False,"publication_authorized":False,"external_calls":0}
    if not isinstance(body,list) or len(body)!=len(points):
        return hold
    result={}
    for p,row in zip(points,body):
        if (not isinstance(row,dict) or row.get("error") or
                not _coord(row.get("latitude"),row.get("longitude")) or
                row.get("utc_offset_seconds")!=25200 or
                row.get("timezone") not in {"Asia/Ho_Chi_Minh","Asia/Saigon"}):
            return hold
        # Narrow pilot acceptance bound, not a provider resolution guarantee.
        # Close points must use the existing individual forecast path.
        matching=[x["id"] for x in points
                  if abs(x["lat"]-row["latitude"])<=0.1 and
                     abs(x["lon"]-row["longitude"])<=0.1]
        if matching!=[p["id"]]:
            return hold
        units=row.get("daily_units")
        expected={"time":"iso8601","temperature_2m_min":"°C","temperature_2m_max":"°C",
                  "wind_speed_10m_max":"km/h","precipitation_probability_max":"%",
                  "precipitation_sum":"mm","weather_code":"wmo code"}
        if not isinstance(units,dict) or any(units.get(k)!=v for k,v in expected.items()):
            return hold
        days=daily_rows(row.get("daily"),today)
        if not days:
            return hold
        result[p["id"]]=align_forecast_slots(days,today)
    return {**hold,"state":"BATCH_SHAPE_VALIDATED_NOT_LIVE","locations":result}
