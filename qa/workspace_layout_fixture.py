"""Isolated browser UI fixture. No real account or database."""
from pathlib import Path
import secrets
from flask import Flask, render_template
from journey_workspace_view import workspace_view

ROOT=Path(__file__).resolve().parents[1]
app=Flask(__name__,template_folder=str(ROOT/"templates"),static_folder=str(ROOT/"static"))
app.secret_key=secrets.token_bytes(32)

@app.get("/journey")
def journey():
    places=[{"name":n,"lat":lat,"lon":lon} for n,lat,lon in [("Đà Nẵng",16.04,108.20),("Hội An",15.88,108.33),("Huế",16.46,107.59)]]
    result={"title":"Hành trình mẫu 3 ngày","itinerary":"Đà Nẵng – Hội An – Huế","answer":"Dữ liệu minh họa kiểm thử giao diện.","places":places,
        "days":[{"day":i+1,"places":[p["name"]],"distance_km":30,"estimated_drive_minutes":45} for i,p in enumerate(places)],
        "weather":{p["name"]:[{"date":f"2026-12-{7+i:02}","condition":"Dữ liệu mẫu","tmax":28,"tmin":22,"rain":20,"wind":10} for i in range(7)] for p in places},
        "risk_map":{"Đà Nẵng":{"level":"UNKNOWN","reason":"Dữ liệu mẫu"}},"plan_b":[{"day":1,"action":"Phương án mẫu"}],
        "destination_context":[{"name":p["name"],"overview":"Thông tin minh họa","best_for":"Gợi ý minh họa"} for p in places]}
    return render_template("journey.html",user={"name":"QA","role":"GUIDE"},version="fixture",csrf_token="fixture-csrf",result=result,journey_error=None,workspace_data=workspace_view(result,42))

if __name__=="__main__":
    app.run(host="127.0.0.1",port=8765)
