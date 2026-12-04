from data.system.real_world_route_matrix import build_real_world_route_matrix
from journey_engine import JourneyIntelligenceEngine
import journey_engine.engine as engine_module

def _weather(_place):
    return [
        {
            "date": f"2026-12-{2+i:02d}",
            "condition": "Mưa" if i == 1 else "Trời quang",
            "code": 61 if i == 1 else 0,
            "tmin": 20, "tmax": 28,
            "rain": 60 if i == 1 else 10,
            "wind": 15,
        }
        for i in range(7)
    ]

def test_matrix_has_real_route_shapes_and_condition_variants():
    rows = build_real_world_route_matrix()
    assert len(rows) == 30 * 4
    assert len({r["route_id"] for r in rows}) == len(rows)
    assert {r["route_type"] for r in rows} >= {
        "di_san", "hai_dao", "bien_gioi", "nui_rung", "song_nuoc", "cao_nguyen", "xuyen_viet"
    }
    assert {r["condition"] for r in rows} == {"normal", "rain", "peak", "changed_plan"}

def test_ho_chi_minh_city_common_aliases_resolve_without_geocoding():
    engine = JourneyIntelligenceEngine(geocoder=lambda _name: None)
    for alias in ("TP.HCM", "TP HCM", "TPHCM", "Sài Gòn", "Sai Gon", "Saigon"):
        places = engine.detect_places(alias)
        assert places, f"unresolved Ho Chi Minh City alias: {alias}"
        assert places[0]["name"] == "TP. Hồ Chí Minh", (alias, places)


def test_langbiang_common_names_resolve_to_lam_dong_landmark(monkeypatch):
    engine = JourneyIntelligenceEngine(geocoder=lambda _name: None)
    monkeypatch.setattr(engine, "_open_api_geocoder", lambda _name: None)
    for alias in ("Langbiang", "Lang Biang", "Đỉnh Langbiang", "Núi Lang Biang"):
        places = engine.detect_places(alias)
        assert places, f"unresolved Langbiang alias: {alias}"
        assert places[0]["name"] == "Núi Langbiang", (alias, places)
        assert places[0]["province"] == "Tỉnh Lâm Đồng", (alias, places)


def test_route_matrix_executes_without_losing_days_or_places(monkeypatch):
    def fake_route(_coords):
        return {
            "ok": True,
            "provider": "qa-osrm",
            "freshness": {"state": "LIVE"},
            "data": {"routes": [{"distance": 42000, "duration": 3600}]},
        }
    monkeypatch.setattr(engine_module.OPEN_API_ADAPTER, "route", fake_route)
    engine = JourneyIntelligenceEngine(weather_provider=_weather)

    for row in build_real_world_route_matrix():
        raw = "\n".join(f"Ngày {i+1}: {row['places'][i % len(row['places'])]}" for i in range(row["days"]))
        result = engine.analyze(row["name"], raw)
        assert [d["day"] for d in result["days"]] == list(range(1, row["days"] + 1))
        assert all(d["places"] for d in result["days"]), f"{row['route_id']}: empty days={[d['day'] for d in result['days'] if not d['places']]}, raw={raw!r}"
        assert len(result["weather_impact"]) == len(result["days"])
        assert len(result["plan_b"]) == len(result["days"])
        assert all(len(result["weather"][name]) == 7 for name in result["weather"])
        assert result["quality"]["score"] >= 0
