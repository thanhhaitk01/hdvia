"""Unusable route responses must not block recovery until the worker TTL."""
from unittest.mock import patch

import pytest

from api_adapters import OpenAPIAdapter
from geo_temporal_intelligence import alternative_route_options

COORDS = "108.2,16.05;108.33,15.88"
LINE = [[108.2, 16.05], [108.33, 15.88]]
GOOD = dict(distance=30000, duration=2700, geometry=dict(type="LineString", coordinates=LINE))
SCALAR = dict(distance=30000, duration=2700)


def envelope(routes):
    return dict(ok=True, status_code=200, data=dict(code="Ok", routes=routes), provider="osrm")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("HDVIA_ENABLE_LIVE_ROUTING", "1")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://route.invalid")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving")
    monkeypatch.setenv("HDVIA_CACHE_TTL_ROUTE", "900")
    return OpenAPIAdapter()


@pytest.mark.parametrize("alternative", [False, True])
@pytest.mark.parametrize("bad", [
    envelope([]), envelope([None]), envelope([dict(GOOD, distance=-1)]),
    envelope([dict(GOOD, distance=True)]), envelope([dict(GOOD, duration="10")]),
    envelope([dict(GOOD, duration=float("nan"))]), envelope([dict(GOOD, geometry="invalid")]),
    envelope([dict(GOOD, geometry=dict(type="LineString", coordinates=LINE[::-1]))]),
    dict(envelope([GOOD]), status_code=503), dict(ok=False, failure_class="TIMEOUT"),
], ids=["empty", "null", "negative", "bool", "text", "nan", "geometry", "reversed", "status", "timeout"])
def test_bad_route_allows_immediate_recovery(client, bad, alternative):
    with patch("api_adapters.osrm_route", side_effect=[bad, envelope([GOOD])]) as mock:
        first = client.route(COORDS, alternatives=alternative)
        retry = client.route(COORDS, alternatives=alternative)
        cached = client.route(COORDS, alternatives=alternative)
        assert mock.call_count == 2
        assert retry["data"]["routes"] == cached["data"]["routes"] == [GOOD]
        assert first["cache"] == retry["cache"] == "miss" and cached["cache"] == "hit"
        if bad["ok"] is False:
            assert first["freshness"]["state"] == "ERROR"


def test_ordinary_metrics_and_alternative_geometry_have_separate_caches(client):
    line = [[108.201, 16.051], [108.27, 15.98], [108.33, 15.88]]
    second = dict(GOOD, distance=31000, geometry=dict(type="LineString", coordinates=line))
    responses = [envelope([SCALAR]), envelope([SCALAR]), envelope([GOOD, second])]
    with patch("api_adapters.osrm_route", side_effect=responses) as mock:
        assert client.route(COORDS)["cache"] == "miss"
        assert client.route(COORDS, alternatives=True)["cache"] == "miss"
        assert client.route(COORDS, alternatives=True)["cache"] == "miss"
        cached = client.route(COORDS, alternatives=True)
        assert cached["cache"] == "hit" and cached["freshness"]["state"] == "CACHE"
        assert len(alternative_route_options(cached, endpoints=((16.05, 108.2), (15.88, 108.33)))) == 2
        ordinary = client.route(COORDS)
        assert ordinary["cache"] == "hit" and ordinary["data"]["routes"] == [SCALAR]
        assert mock.call_count == 3


def test_alternative_with_unusable_first_option_retains_valid_second(client):
    with patch("api_adapters.osrm_route", return_value=envelope([None, GOOD])) as mock:
        assert client.route(COORDS, alternatives=True)["cache"] == "miss"
        cached = client.route(COORDS, alternatives=True)
        assert cached["cache"] == "hit" and len(alternative_route_options(cached)) == 1
        mock.assert_called_once_with(COORDS, "driving", alternatives=True)
