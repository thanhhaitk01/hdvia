from journey_engine import JourneyIntelligenceEngine
from journey_engine.engine import OPEN_API_ADAPTER


def test_known_vietnam_tourism_hub_is_not_silently_dropped(monkeypatch):
    monkeypatch.setattr(OPEN_API_ADAPTER, "route", lambda coords: {"ok": False})
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    e.geocoder=e._persistent_coordinate
    r=e.analyze('VN coverage', 'Ngày 1: Bản Giốc → Hà Nội')
    assert r['days'][0]['places'] == ['Bản Giốc', 'Hà Nội']
    assert r['geocode_provider_status']['Bản Giốc']['provider'] == 'hdvia-coordinate-index'
    assert r['days'][0]['distance_km'] > 0
    assert r['days'][0]['routing_confidence'] == 'ESTIMATE'


def test_catalogued_landmark_is_recognized_without_false_route_precision():
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    e.geocoder=e._persistent_coordinate
    r=e.analyze('VN coverage', 'Ngày 1: Bản Giốc')
    assert r['days'][0]['places'] == ['Bản Giốc']
    assert r['days'][0]['distance_km'] == 0

def test_mixed_known_and_new_route_segments_are_all_resolved(monkeypatch):
    monkeypatch.setattr(OPEN_API_ADAPTER, "route", lambda coords: {"ok": False})
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    calls=[]
    def fake_geocoder(name):
        calls.append(name)
        if name == "Điểm Mới":
            return {"name":"Điểm Mới","lat":16.2,"lon":108.1,"source":"qa-geocoder","route_ready":True}
        return None
    e.geocoder=fake_geocoder
    r=e.analyze('Mixed coverage', 'Ngày 1: Điểm Mới → Đà Nẵng')
    assert r["days"][0]["places"] == ["Điểm Mới","Đà Nẵng"]
    assert "Điểm Mới" in calls
    assert r["days"][0]["distance_km"] is not None
