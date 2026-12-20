"""Deterministic QA for HDVIA external-provider freshness states.

Covers LIVE -> CACHE -> PROVIDER ERROR without requiring real internet calls,
then verifies Journey Intelligence remains structurally usable when external
weather/status inputs are degraded.
"""
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import api_adapters
from api_adapters import OpenAPIAdapter
from journey_intelligence_2_4 import JourneyIntelligence24
from weather_shared import FIELDS
from weather_tour_analysis import LOCAL


def main():
    adapter = OpenAPIAdapter()
    adapter.live_weather = True
    # Weather uses the provider-specific TTL, not the adapter-wide fallback TTL.
    adapter.cache_ttls["weather"] = 1

    calls = {"count": 0}
    lat, lon = 16.0544, 108.2022
    today = datetime.now(LOCAL).date()
    dates = [(today + timedelta(days=i)).isoformat() for i in range(7)]

    def fake_provider():
        calls["count"] += 1
        if calls["count"] == 1:
            return {"ok": True, "provider": "open_meteo", "data": {
                "latitude": lat, "longitude": lon, "utc_offset_seconds": 25200,
                "timezone": LOCAL.key,
                "daily_units": {"time": "iso8601", **FIELDS},
                "daily": {
                    "time": dates, "temperature_2m_min": [21] * 7, "temperature_2m_max": [28] * 7,
                    "weather_code": [3] * 7, "precipitation_probability_max": [20] * 7,
                    "wind_speed_10m_max": [15] * 7, "precipitation_sum": [0] * 7,
                },
            }}
        return {"ok": False, "provider": "open_meteo", "error": "simulated provider outage"}

    original_provider = api_adapters.open_meteo_weather
    api_adapters.open_meteo_weather = lambda _lat, _lon, _days: fake_provider()
    try:
        live = adapter.weather(16.0544, 108.2022, 7)
        assert live["freshness"]["state"] == "LIVE", live

        cached = adapter.weather(16.0544, 108.2022, 7)
        assert cached["freshness"]["state"] == "CACHE", cached

        time.sleep(1.1)
        errored = adapter.weather(16.0544, 108.2022, 7)
        assert errored["freshness"]["state"] == "ERROR", errored
    finally:
        api_adapters.open_meteo_weather = original_provider

    journey = JourneyIntelligence24()
    result = journey.plan(
        origin="Da Nang",
        destination="Hue",
        days=2,
        candidates=[
            {
                "name": "Hue Imperial City",
                "province": "Hue",
                "category": "culture",
                "lat": 16.4637,
                "lon": 107.5909,
            }
        ],
        weather={"state": "ERROR", "provider": "fake"},
        status={"state": "ERROR", "provider": "fake"},
    )

    assert result.get("version") == "2.4.2.3", result
    assert result.get("candidate_count") == 1, result
    assert result.get("ranked_stops"), result
    assert result.get("selection_rule"), result
    assert result.get("weather_checked") is True, result
    assert result.get("status_checked") is True, result
    score = result["ranked_stops"][0].get("journey_score")
    assert isinstance(score, (int, float)) and 0 <= score <= 1, result

    print("LIVE=PASS")
    print("CACHE=PASS")
    print("PROVIDER_ERROR=PASS")
    print("JOURNEY_DEGRADED_DATA=PASS")
    print("ALL=PASS")


if __name__ == "__main__":
    main()
