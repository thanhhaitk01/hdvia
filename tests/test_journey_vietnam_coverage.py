from journey_engine import JourneyIntelligenceEngine


def test_known_vietnam_tourism_hub_is_not_silently_dropped():
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    e._open_api_geocoder = lambda _name: None
    r=e.analyze('VN coverage', 'Ngày 1: Bản Giốc → Hà Nội')
    names=r['days'][0]['places']
    assert any("bản giốc" in name.lower() for name in names) and any("hà nội" in name.lower() for name in names)
    assert any(x['code']=='PLACE_COORDINATES_REQUIRED' for x in r['validation'])
    assert r['days'][0]['distance_km'] is None


def test_catalogued_landmark_is_recognized_without_false_route_precision():
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    r=e.analyze('VN coverage', 'Ngày 1: Bản Giốc')
    assert r['days'][0]['places'] == ['Bản Giốc']
    assert r['days'][0]['distance_km'] == 0

def test_mixed_known_and_new_route_segments_are_all_resolved(monkeypatch):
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
