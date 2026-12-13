"""Public workspace projection: only display fields, never raw internal traces."""
import math
from journey_operations import valid_leg_geometry, scoped_tour_weather
def workspace_view(result, journey_id=None):
    if not isinstance(result, dict):
        return {}
    def obj(value):
        return value if isinstance(value, dict) else {}
    def rows(value):
        return value if isinstance(value, list) else []
    def pick(row, keys):
        return {key: row[key] for key in keys if key in row and isinstance(row[key], (str, int, float, bool, type(None)))}
    def valid_pair(pair):
        return (isinstance(pair, (list, tuple)) and len(pair)>=2
                and all(isinstance(n,(int,float)) and not isinstance(n,bool) and math.isfinite(n) for n in pair[:2])
                and -180 <= pair[0] <= 180 and -90 <= pair[1] <= 90)
    places = []
    for row in rows(result.get("places")):
        if not isinstance(row,dict) or not isinstance(row.get("name"),str):
            continue
        place = {"name":row["name"]}
        if valid_pair([row.get("lon"),row.get("lat")]):
            place.update(lat=row["lat"],lon=row["lon"])
        places.append(place)
    days = []
    for row in rows(result.get("days")):
        if not isinstance(row, dict):
            continue
        item = pick(row, ("day", "distance_km", "estimated_drive_minutes", "recommended_buffer_minutes", "routing_confidence", "route_geometry_status", "interday_transfer_from", "interday_transfer_unknown"))
        item["places"] = [p for p in rows(row.get("places")) if isinstance(p, str)]
        geom = obj(row.get("route_geometry"))
        coords=rows(geom.get("coordinates"))
        if (item.get("route_geometry_status") in {"LIVE_OSRM_GEOJSON","CACHE_OSRM_GEOJSON"} and geom.get("type") == "LineString"
                and len(coords)>=2 and all(valid_pair(p) for p in coords)):
            item["route_geometry"] = {"type": "LineString", "coordinates": [p[:2] for p in coords]}
        elif item.get("route_geometry_status") in {"LIVE_OSRM_GEOJSON","CACHE_OSRM_GEOJSON"}:
            item["route_geometry_status"] = "GEOMETRY_UNAVAILABLE"
        days.append(item)
    # Supplied-tour legs are independent polylines. Never bridge a flight,
    # ferry, ambiguous transfer, or missing geometry with a straight line.
    road_segments = []
    operations = obj(result.get("operations"))
    if operations.get("kind") == "SUPPLIED_TOUR" and not result.get("pending_clarification"):
        for day in rows(operations.get("days")):
            if not isinstance(day, dict):
                continue
            for leg in rows(day.get("transfer_segments")):
                if not isinstance(leg, dict) or leg.get("modes") != ["ROAD"] or leg.get("choice"):
                    continue
                if not leg.get("origin") or not leg.get("destination"):
                    continue
                status = leg.get("route_geometry_status")
                if status not in {"OSRM_LIVE_GEOMETRY", "OSRM_CACHE_GEOMETRY"}:
                    continue
                geom = valid_leg_geometry(leg.get("route_geometry"))
                if geom and len(road_segments) < 4:
                    road_segments.append({"day": day.get("day"), "route_geometry": geom,
                                          "route_geometry_status": status})
    source_weather=obj(result.get("weather"))
    if operations.get("kind")=="SUPPLIED_TOUR":
        source_weather=scoped_tour_weather(source_weather,days,operations.get("start_date"))
    weather = {name: [pick(w, ("date", "condition", "tmax", "tmin", "rain", "wind")) for w in rows(forecast)[:7] if isinstance(w,dict)] for name,forecast in source_weather.items()}
    def alerts(value):
        fields = ("publisher","place","bulletin_id","revision","hazard_type","issued_at",
                  "valid_from","valid_to","checked_at","official_risk_level","source_url","advice")
        return [pick(row, fields) for row in rows(value) if isinstance(row,dict)]
    risks = {}
    for name, risk in obj(result.get("risk_map")).items():
        if not isinstance(risk,dict):
            continue
        official = alerts(obj(risk.get("official_alerts")).get("alerts"))
        if operations.get("kind")!="SUPPLIED_TOUR" or name in weather or official:
            risks[name] = pick(risk, ("level","reason","action"))
            if official:
                risks[name]["official_alerts"] = official
    plans = []
    for row in rows(result.get("plan_b")):
        if isinstance(row,dict):
            plan = pick(row, ("day","action","plan_c","trigger"))
            if row.get("official_alerts"):
                plan["official_alerts"] = alerts(row["official_alerts"])
            plans.append(plan)
    contexts = [pick(row, ("name","best_for")) for row in rows(result.get("destination_context")) if isinstance(row,dict)]
    marine = {}
    for name,row in obj(obj(result.get("live_data_fusion")).get("destinations")).items():
        summary = obj(obj(obj(row).get("marine")).get("summary"))
        marine[name] = {"marine":{"summary":pick(summary,("wave_height","wind_speed","wind_speed_kmh"))}}
    return {"journey_id":journey_id if isinstance(journey_id,int) and journey_id>0 else None,"places":places,"days":days,"road_segments":road_segments,"weather":weather,"risk_map":risks,"plan_b":plans,"destination_context":contexts,"live_data_fusion":{"destinations":marine}}
