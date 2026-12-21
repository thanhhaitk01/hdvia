from unittest.mock import Mock, patch

from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER
from journey_operations import _coord
from journey_data_fusion import JourneyDataFusion


def test_administrative_scope_keeps_name_without_borrowing_parent_coordinates():
    weather, geo = Mock(return_value=[]), Mock(return_value=None)
    engine = JourneyIntelligenceEngine(weather_provider=weather, geocoder=geo)
    with patch.object(OPEN_API_ADAPTER, "route") as route:
        for label in ("Xã Quế Sơn, Thành phố Đà Nẵng", "Đặc khu Hoàng Sa, Đà Nẵng",
                      "Đặc khu Trường Sa, Tỉnh Khánh Hòa", "Thành phố Hà Nội"):
            result = engine.analyze("Kiểm tra", "Ngày 1: 08:00 Tham quan "+label+".")
            assert [p["name"] for p in result["places"]] == [label]
            p = result["places"][0]
            assert p["lat"] is p["lon"] is None and not p["route_ready"]
            assert p["resolution_status"] == "UNRESOLVED"
        route.assert_not_called()
    weather.assert_not_called()
    geo.assert_not_called()


def test_centroid_is_not_an_endpoint_or_a_weather_source():
    adapter = Mock()
    place = dict(name="Vùng tổng quan",lat=16,lon=108,display_only=True)
    assert _coord(place) is None
    out = JourneyDataFusion(adapter)._place(place,[{"rain":2}])
    assert out["coordinates"] is out["weather"] is None
    assert not adapter.mock_calls


def test_mixed_route_retains_normal_stops():
    engine = JourneyIntelligenceEngine(geocoder=lambda *args: None)
    stops=engine.parse_days("Ngày 1: Huế → Xã Quế Sơn, Đà Nẵng → Hội An")[0]["places"]
    assert [p["name"] for p in stops]==["Huế","Xã Quế Sơn, Đà Nẵng","Hội An"]
    assert _coord(stops[1]) is None and _coord(stops[0]) and _coord(stops[2])


def test_all_typed_province_labels_are_display_only():
    from province_data import PROVINCES_CURRENT
    engine = JourneyIntelligenceEngine(geocoder=Mock(return_value=None))
    for province in PROVINCES_CURRENT:
        name = province["name"]
        places = engine.detect_places(name)
        assert len(places) == 1 and places[0]["name"] == name
        assert _coord(places[0]) is None
    engine.geocoder.assert_not_called()


def test_no_parent_lookup_during_mixed_schedule():
    engine = JourneyIntelligenceEngine(geocoder=lambda *args: None)
    places = engine.detect_places("08:00 Tham quan Xã Quế Sơn, Đà Nẵng\n10:00 Hội An")
    assert [p["name"] for p in places] == ["Xã Quế Sơn, Đà Nẵng", "Hội An"]
    assert _coord(places[0]) is None and _coord(places[1])
