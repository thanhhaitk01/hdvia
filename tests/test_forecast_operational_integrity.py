from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from api_adapters import OpenAPIAdapter
from journey_engine.engine import JourneyIntelligenceEngine
from tests.test_weather_shared import sample
from tour_briefing import attach_tour_briefing
from weather_tour_analysis import LOCAL, context_forecast_state


def test_transport_requests_local_dates_and_metric_units(monkeypatch):
    import public_apis

    get = Mock(return_value={"ok": False})
    monkeypatch.setattr(public_apis.PublicProvider, "get", get)
    monkeypatch.setattr(public_apis, "_WEATHER_COOLDOWN_UNTIL", 0)
    public_apis.weather(16.05, 108.2)
    path, parameters = get.call_args.args
    assert path == "/v1/forecast"
    assert parameters["timezone"] == "Asia/Ho_Chi_Minh"
    assert parameters["forecast_days"] == 7
    assert [parameters[key] for key in ("temperature_unit", "wind_speed_unit", "precipitation_unit")] == [
        "celsius", "kmh", "mm"
    ]


@pytest.mark.parametrize("field, value", [("timezone", "UTC"), ("longitude", 109.0), ("utc_offset_seconds", 0)])
def test_unusable_provider_scope_is_never_cached(monkeypatch, field, value):
    adapter = OpenAPIAdapter()
    adapter.live_weather = True
    payload = sample(start=datetime.now(LOCAL).date())
    payload["data"][field] = value
    provider = Mock(return_value=payload)
    monkeypatch.setattr("api_adapters.open_meteo_weather", provider)
    for _ in range(2):
        result = adapter.weather(16.05, 108.2)
        assert result["ok"] is False and "data" not in result
        assert result["failure_class"] == "WEATHER_SCOPE_OR_DATA_INVALID"
    assert provider.call_count == 2


def test_request_crossing_vietnam_midnight_does_not_return_yesterdays_forecast(monkeypatch):
    adapter = OpenAPIAdapter()
    adapter.live_weather = True
    before = datetime(2026, 12, 12, 16, 59, 59, tzinfo=timezone.utc).timestamp()
    clock = Mock(return_value=before)
    monkeypatch.setattr("api_adapters.time.time", clock)

    def provider(*args):
        if clock.return_value == before:
            clock.return_value = before + 2
            return sample(start=date(2026, 12, 12))
        return {"ok": False, "provider": "open_meteo", "failure_class": "HTTP_ERROR", "status_code": 503}

    monkeypatch.setattr("api_adapters.open_meteo_weather", provider)
    result = adapter.weather(16.05, 108.2)
    assert result["failure_class"] == "WEATHER_LOCAL_DAY_CHANGED" and "data" not in result
    result = adapter.weather(16.05, 108.2)
    assert result["failure_class"] == "HTTP_ERROR" and "data" not in result


def test_partial_provider_data_retains_null_and_exact_dates(monkeypatch):
    today = datetime.now(LOCAL).date()
    payload = sample(start=today)
    daily = payload["data"]["daily"]
    daily["precipitation_probability_max"][1] = 101
    daily["wind_speed_10m_max"][1] = -1
    adapter = OpenAPIAdapter()
    adapter.live_weather = True
    monkeypatch.setattr("api_adapters.open_meteo_weather", Mock(return_value=payload))
    result = adapter.weather(16.05, 108.2)
    assert result["forecast_coverage"] == "PARTIAL"
    rows = result["data"]["daily"]
    assert rows["time"][1] == (today + timedelta(days=1)).isoformat()
    assert rows["precipitation_probability_max"][:3] == [30, None, 30]
    assert rows["wind_speed_10m_max"][:3] == [10, None, 10]


def test_itinerary_thunder_heat_and_outage_reach_the_same_day_and_guide(monkeypatch):
    today = datetime.now(LOCAL).date()
    dates = [(today + timedelta(days=i)).isoformat() for i in range(3)]

    def weather(place):
        base = {"code": 0, "rain": 4, "wind": 5, "tmin": 21, "tmax": 27}
        return {
            "Đà Nẵng": [{"date": dates[0], **base, "code": 95}, {"date": dates[1], **base}],
            "Hội An": [{"date": dates[1], **base, "tmax": 38}, {"date": dates[0], **base}],
            "Huế": [{"date": dates[1], **base}],
        }[place["name"]]

    monkeypatch.setattr("official_hazard_alerts.read_reviewed_snapshot", lambda: {})
    itinerary = ("Ngày 1\n08:00–09:00: Tham quan Đà Nẵng.\n"
                 "Ngày 2\n08:00–09:00: Tham quan Hội An.\n"
                 "Ngày 3\n08:00–09:00: Tham quan Huế.")
    engine = JourneyIntelligenceEngine(weather_provider=weather)
    result = engine.analyze("Hồ sơ QA", itinerary, start_date=today.isoformat())
    assert result["operations"]["kind"] == "SUPPLIED_TOUR"
    attach_tour_briefing(result, {})
    impacts = result["weather_impact"]
    assert [row["level"] for row in impacts] == ["HIGH", "MEDIUM", "UNKNOWN"]
    assert [row["forecast_dates"] for row in impacts] == [[dates[0]], [dates[1]], []]
    assert result["weather_provider_status"]["Huế"] == "ERROR"
    plans = result["plan_b"]
    for index, day in enumerate(result["operations"]["days"]):
        assert day["guide_briefing"]["handoff"]["conditional_backup"] == [
            plans[index]["action"], plans[index]["plan_c"]
        ]
    assert not next(check for check in result["tour_quality"]["checks"] if check["id"] == "weather_coverage")["passed"]


def test_archived_weather_cannot_claim_live_on_same_day():
    current = datetime(2026, 12, 12, 9, tzinfo=LOCAL)
    fresh = {"fetched_at": (current - timedelta(minutes=2)).isoformat(), "provider_state": "CACHE"}
    old = {"fetched_at": (current - timedelta(hours=2)).isoformat(), "provider_state": "LIVE"}
    assert context_forecast_state([fresh], current) == "CACHE"
    assert context_forecast_state([old], current) == "REFERENCE"
    assert context_forecast_state([fresh, old], current) == "REFERENCE"


def test_unknown_calendar_slots_do_not_reuse_mutable_responses():
    from weather_tour_analysis import align_forecast_slots

    result = align_forecast_slots([], "2026-12-20")
    result[0].update(provider_state="LIVE", rain=0)
    fresh = align_forecast_slots([], "2026-12-20")
    assert fresh[0]["provider_state"] == "ERROR"
    assert fresh[0]["rain"] is None
    assert align_forecast_slots([], "2026-12-21")[0]["date"] == "2026-12-21"
