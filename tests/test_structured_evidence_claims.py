from evidence_engine import EvidenceEngine
from source_research_engine import SourceResearchEngine


def test_open_meteo_daily_forecast_becomes_normalized_weather_claim():
    payload = {
        "timezone": "Asia/Ho_Chi_Minh",
        "daily": {
            "time": ["2026-12-05", "2026-12-06"],
            "weather_code": [2, 61],
            "temperature_2m_max": [27.0, 25.0],
            "temperature_2m_min": [21.0, 20.0],
            "precipitation_probability_max": [10, 80],
            "wind_speed_10m_max": [12.0, 18.0],
        },
    }
    observation = SourceResearchEngine._observation(
        "open_meteo", "Huế", "Dự báo thời tiết Huế", {"data": payload}, domain="WEATHER"
    )
    assert observation["normalization"] == "OPEN_METEO_DAILY_FORECAST_V1"
    assert '"forecast_days":2' in observation["claim_value"]
    result = EvidenceEngine().assess([observation], domain="WEATHER")
    assert result["status"] == "VERIFIED"
    assert result["confidence"] == 0.85


def test_open_meteo_incomplete_payload_is_not_promoted_as_claim():
    observation = SourceResearchEngine._observation(
        "open_meteo", "Huế", "Dự báo thời tiết Huế",
        {"data": {"daily": {"time": ["2026-12-05"], "temperature_2m_max": [27]}}},
        domain="WEATHER",
    )
    assert "claim_value" not in observation
    result = EvidenceEngine().assess([observation], domain="WEATHER")
    assert result["status"] != "VERIFIED"


def test_route_claim_uses_only_explicit_distance_and_duration():
    payload = {"routes": [{"distance": 12500, "duration": 1800, "geometry": "ignored"}]}
    observation = SourceResearchEngine._observation(
        "osrm", "Huế", "Khoảng cách tuyến", {"data": payload}, domain="ROUTE"
    )
    assert observation["normalization"] == "OSRM_ROUTE_METRICS_V1"
    assert '"distance_m":12500' in observation["claim_value"]
    result = EvidenceEngine().assess([observation], domain="ROUTE")
    assert result["status"] == "VERIFIED"


def test_search_payloads_remain_unverified_without_domain_extractor():
    observation = SourceResearchEngine._observation(
        "wikipedia", "Huế", "Lịch sử Huế",
        {"data": {"query": {"search": [{"title": "Huế"}]}}}, domain="HISTORY"
    )
    assert "claim_value" not in observation
    result = EvidenceEngine().assess([observation], domain="HISTORY")
    assert result["status"] != "VERIFIED"
