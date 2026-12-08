from pathlib import Path
from journey_workspace_view import workspace_view

ROOT = Path(__file__).resolve().parents[1]

def test_workspace_public_projection_drops_internal_trace():
    result = {"places":[{"name":"Huế","lat":16.4,"lon":107.6,"secret":"not public"}],
              "days":[{"day":1,"places":["Huế"],"distance_km":10,"route_geometry_status":"LIVE_OSRM_GEOJSON","route_geometry":{"type":"LineString","coordinates":[[107.6,16.4],[107.7,16.5]]},"internal_trace":"hidden"}],
              "weather":{"Huế":[{"date":"2026-12-06","rain":70,"token":"hidden"}]*9},
              "risk_map":{"Huế":{"level":"HIGH","reason":"mưa","debug":"hidden"}},
              "live_data_fusion":{"destinations":{"Huế":{"marine":{"summary":{"wave_height":1.2,"trace":"hidden"}}}}},
              "raw_query":"hidden"}
    view = workspace_view(result)
    assert view["places"] == [{"name":"Huế","lat":16.4,"lon":107.6}]
    assert len(view["weather"]["Huế"]) == 7
    assert view["days"][0]["route_geometry"]["coordinates"] == [[107.6,16.4],[107.7,16.5]]
    assert "hidden" not in str(view)
    assert workspace_view(None) == {}

def test_workspace_static_and_dynamic_share_stable_sections():
    template=(ROOT/"templates/journey.html").read_text()
    chat=(ROOT/"static/hdvia-journey-chat.js").read_text()
    css=(ROOT/"static/hdvia-workspace-a.css").read_text()
    for key in ("journey-assistant","journey-map","journey-itinerary","journey-knowledge","journey-analysis"):
        assert template.count('id="'+key+'"') == 1
        assert 'href="#'+key+'"' in template
    assert "workspace-itinerary-content" in chat
    assert "hdvia:workspace-result" in chat
    assert "grid-template-columns:minmax(168px,.58fr) minmax(0,2.1fr) minmax(250px,1fr)" in css
    assert "@media(max-width:800px)" in css


def test_invalid_route_geometry_is_not_joined_across_missing_coordinates():
    row={"day":1,"route_geometry_status":"LIVE_OSRM_GEOJSON","route_geometry":{"type":"LineString","coordinates":[[107,16],[None,16],[108,17]]}}
    view=workspace_view({"days":[row]},3)
    assert view["journey_id"]==3
    assert view["days"][0]["route_geometry_status"]=="GEOMETRY_UNAVAILABLE"
    assert "route_geometry" not in view["days"][0]

def test_feedback_and_map_are_explicit_actions():
    app=(ROOT/"app.py").read_text()
    js=(ROOT/"static/hdvia-workspace-a.js").read_text()
    assert 'def journey_feedback_api():\n    if not require_csrf()' in app
    assert 'AND user_id=?' in app[app.index("def journey_feedback_api"):app.index('@app.get("/admin/phan-quyen")')]
    assert 'let view={...initial},enabled=false' in js
    assert 'https://tile.openstreetmap.org/' not in js
    assert 'https://www.openstreetmap.org/?' not in js
    assert 'https://maps.opengis.vn/raster/main/' in js
    assert 'const reviewedBasemap = mapRoot.dataset.basemap === "opengis-reviewed"' in js
    assert 'if(enabled && reviewedBasemap)' in js
    assert 'if(reviewedBasemap)' in js
    assert 'tile.openstreetmap.org' not in app
    assert 'os.environ.get("HDVIA_REVIEWED_BASEMAP", "") == "opengis-reviewed"' in app
    assert 'data-basemap=' in (ROOT/"templates/journey.html").read_text()
    assert 'link.addEventListener("click"' in js
    assert '© OpenStreetMap contributors' in js
    assert 'feedbackJourney===id' in js


def test_mobile_forecasts_start_collapsed_without_hiding_risk_section():
    js = (ROOT / "static/hdvia-workspace-a.js").read_text(encoding="utf8")
    assert 'details.open=!window.matchMedia("(max-width: 800px)").matches' in js
    assert 'const risk=section("canh-bao","Cảnh báo an toàn")' in js
