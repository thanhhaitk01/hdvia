"""Public workspace projection: only display fields, never raw internal traces."""
def workspace_view(result):
    if not isinstance(result, dict):
        return {}
    def obj(value):
        return value if isinstance(value, dict) else {}
    def rows(value):
        return value if isinstance(value, list) else []
    def pick(row, keys):
        return {key: row[key] for key in keys if key in row and isinstance(row[key], (str, int, float, bool, type(None)))}
    places = [pick(row, ("name", "lat", "lon")) for row in rows(result.get("places")) if isinstance(row, dict)]
    days = []
    for row in rows(result.get("days")):
        if not isinstance(row, dict):
            continue
        item = pick(row, ("day", "distance_km", "estimated_drive_minutes", "recommended_buffer_minutes", "routing_confidence", "route_geometry_status"))
        item["places"] = [p for p in rows(row.get("places")) if isinstance(p, str)]
        geom = obj(row.get("route_geometry"))
        if geom.get("type") == "LineString":
            item["route_geometry"] = {"type": "LineString", "coordinates": [p[:2] for p in rows(geom.get("coordinates")) if isinstance(p,list) and len(p)>=2 and all(isinstance(n,(int,float)) and not isinstance(n,bool) for n in p[:2])]}
        days.append(item)
    weather = {name: [pick(w, ("date", "condition", "tmax", "tmin", "rain", "wind")) for w in rows(forecast)[:7] if isinstance(w,dict)] for name,forecast in obj(result.get("weather")).items()}
    risks = {name: pick(risk, ("level","reason","action")) for name,risk in obj(result.get("risk_map")).items() if isinstance(risk,dict)}
    plans = [pick(row, ("day","action","plan_c","trigger")) for row in rows(result.get("plan_b")) if isinstance(row,dict)]
    contexts = [pick(row, ("name","best_for")) for row in rows(result.get("destination_context")) if isinstance(row,dict)]
    marine = {}
    for name,row in obj(obj(result.get("live_data_fusion")).get("destinations")).items():
        summary = obj(obj(obj(row).get("marine")).get("summary"))
        marine[name] = {"marine":{"summary":pick(summary,("wave_height","wind_speed","wind_speed_kmh"))}}
    return {"places":places,"days":days,"weather":weather,"risk_map":risks,"plan_b":plans,"destination_context":contexts,"live_data_fusion":{"destinations":marine}}
