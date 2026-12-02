"""Deterministic QA for HDVIA external-provider freshness states.

Covers LIVE -> CACHE -> PROVIDER ERROR without requiring real internet calls,
then verifies Journey Intelligence remains structurally usable when external
weather/status inputs are degraded.
"""
import time

from api_adapters import OpenAPIAdapter
from journey_intelligence_2_4 import JourneyIntelligence24


def main():
    adapter = OpenAPIAdapter()
    adapter.cache_ttl = 1

    calls = {"n": 0}

    def provider():
        calls["n"] += 1
        if calls["n"] == 1:
            return {"ok": True, "provider": "qa_provider", "data": {"value": 42}}
        return {"ok": False, "provider": "qa_provider", "error": "simulated provider outage"}

    key = "qa:live-cache-error"
    first = adapter._cached(key, provider, ttl=1)
    assert first["ok"] is True
    assert first["freshness"]["state"] == "LIVE"

    second = adapter._cached(key, provider, ttl=1)
    assert second["ok"] is True
    assert second["freshness"]["state"] == "CACHE"
    assert calls["n"] == 1

    time.sleep(1.1)
    third = adapter._cached(key, provider, ttl=1)
    assert third["ok"] is False
    assert third["freshness"]["state"] == "ERROR"
    assert third["cache"] == "miss"
    assert third["error"] == "simulated provider outage"

    journey = JourneyIntelligence24().plan(
        "Da Nang",
        "Hue",
        2,
        [{
            "name": "Hue",
            "historical_relevance": 1,
            "route_fit": 1,
            "visitability": 1,
            "weather_score": 0.4,
            "status_score": 0.7,
        }],
        weather={"Hue": {"ok": False, "freshness": {"state": "ERROR"}}},
        status={"resolved_places": 1},
    )

    assert journey["version"] == "2.4.2.3"
    assert journey["candidate_count"] == 1
    assert "ranked_stops" in journey and journey["ranked_stops"]
    assert "selection_rule" in journey
    assert journey["weather_checked"] is True
    assert journey["status_checked"] is True
    assert 0 <= journey["ranked_stops"][0]["journey_score"] <= 1

    print("HDVIA PROVIDER STATE QA")
    print("LIVE=PASS")
    print("CACHE=PASS")
    print("PROVIDER_ERROR=PASS")
    print("JOURNEY_STRUCTURE_ON_DEGRADED_EXTERNAL_DATA=PASS")
    print("ALL=PASS")


if __name__ == "__main__":
    main()
