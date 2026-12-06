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
