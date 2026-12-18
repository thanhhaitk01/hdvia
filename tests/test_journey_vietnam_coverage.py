from journey_engine import JourneyIntelligenceEngine
from journey_engine.engine import OPEN_API_ADAPTER


def test_known_vietnam_tourism_hub_is_not_silently_dropped(monkeypatch):
    monkeypatch.setattr(OPEN_API_ADAPTER, "route", lambda coords: {"ok": False})
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    # The clean foundation intentionally has no coordinate index. Inject a
    # synthetic record only for this route fixture, never the old warehouse.
    calls=[]
    def fixture_geocoder(name):
        calls.append(name)
        return {"name": "QA provider alias", "lat": 22.0, "lon": 106.0,
                "source": "hdvia-coordinate-index", "route_ready": True} if name == "Bản Giốc" else None
    e.geocoder=fixture_geocoder
    r=e.analyze('VN coverage', 'Ngày 1: Bản Giốc → Hà Nội')
    assert "Bản Giốc" in calls
    assert r['days'][0]['places'] == ['Bản Giốc', 'Hà Nội']
    assert r['geocode_provider_status']['Bản Giốc']['provider'] == 'hdvia-coordinate-index'
    assert r['days'][0]['distance_km'] > 0
    assert r['days'][0]['routing_confidence'] == 'ESTIMATE'


def test_catalogued_landmark_is_recognized_without_false_route_precision():
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    e.geocoder=e._persistent_coordinate
    r=e.analyze('VN coverage', 'Ngày 1: Bản Giốc')
    assert r['days'][0]['places'] == ['Bản Giốc']
    assert r['days'][0]['distance_km'] is None
    assert r['days'][0]['routing_confidence'] == 'UNKNOWN'
    assert r['geocode_provider_status']['Bản Giốc']['state'] == 'ERROR'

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


def test_catalogued_geocode_uses_injected_provider_and_preserves_identity(monkeypatch):
    calls=[]
    supplied={"name":"QA provider alias","lat":22.0,"lon":106.0,"source":"qa-geocoder"}
    def geocode(name):
        calls.append(name)
        return supplied if name == "Bản Giốc" else None
    def reject_live(*args, **kwargs):
        raise AssertionError("The injected resolver must own all coordinate lookup")
    e=JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=geocode)
    monkeypatch.setattr(e,"_open_api_geocoder",reject_live)
    result=e.detect_places("Bản Giốc")
    assert calls == ["Bản Giốc"]
    assert [r["name"] for r in result] == ["Bản Giốc"]
    assert result[0]["source"] == "qa-geocoder"
    assert result[0]["route_ready"] is True
    assert supplied == {"name":"QA provider alias","lat":22.0,"lon":106.0,"source":"qa-geocoder"}


def test_catalogued_geocode_rejects_non_geographic_provider(monkeypatch):
    e=JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: {
        "name":"QA person","lat":22.0,"lon":106.0,"entity_type":"person"})
    monkeypatch.setattr(e,"_open_api_geocoder",lambda _: None)
    rows=e.detect_places("Bản Giốc")
    assert len(rows)==1 and rows[0]["name"]=="Bản Giốc"
    assert rows[0]["lat"] is None and rows[0]["route_ready"] is False


def test_single_resolved_stop_has_zero_travel_distance():
    e=JourneyIntelligenceEngine(weather_provider=lambda _: [], geocoder=lambda _: {
        "name":"QA provider alias","lat":22.0,"lon":106.0,"source":"qa-geocoder"})
    r=e.analyze("QA one stop", "Ngày 1: Bản Giốc")
    assert r["days"][0]["places"] == ["Bản Giốc"]
    assert r["days"][0]["distance_km"] == 0
