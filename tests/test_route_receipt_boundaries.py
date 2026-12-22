"""No network. Guard OSRM response admission and the exact 1 km endpoint bound."""
from email.message import Message
import io
import json
import math
from unittest.mock import patch

import pytest

from api_adapters import OpenAPIAdapter
from geo_temporal_intelligence import (
    alternative_route_options, geometry_matches_endpoints, haversine_km,
)
from journey_operations import events, transfer_segments


ORIGIN = dict(name="Đà Nẵng", lat=16.0544, lon=108.2022)
DEST = dict(name="Hội An", lat=15.8801, lon=108.338)
PLACES = (ORIGIN, DEST)


def leg(shift=0, side=0):
    points = [[p['lon'], p['lat']] for p in PLACES]
    points[side][1] += math.degrees(shift / 6371008.8)
    return dict(distance=30000, duration=2700, geometry=dict(type="LineString", coordinates=points))


def fake_response(payload, status=200):
    result = io.BytesIO(json.dumps(payload).encode())
    result.status = status
    result.headers = Message()
    return result


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("HDVIA_ENABLE_LIVE_ROUTING", "1")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://fixture.invalid")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "driving")
    monkeypatch.setenv("HDVIA_CACHE_TTL_ROUTE", "900")
    return OpenAPIAdapter()


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("shift,expected", [(999, True), (1001, False), (1040, False)])
def test_road_snap_uses_unrounded_distance_for_both_consumers(shift, expected, side):
    route = leg(shift, side)
    point = route["geometry"]["coordinates"][side]
    # The public display value remains equal on both sides of the threshold.
    assert haversine_km(PLACES[side], {"lon":point[0], "lat":point[1]}) == 1.0
    assert geometry_matches_endpoints(route["geometry"], ORIGIN, DEST) is expected
    payload = dict(ok=True, status_code=200, data=dict(code="Ok", routes=[route]))
    ends = tuple((p["lat"], p["lon"]) for p in PLACES)
    assert bool(alternative_route_options(payload, endpoints=ends)) is expected


@pytest.mark.parametrize("status,payload", [
    (200, {"routes": [leg()]}),
    (206, {"code": "Ok", "routes": [leg()]}),
    (200, [{"code": "Ok", "routes": [leg()]}]),
    (200, {"code":"NoRoute", "routes": [leg()]}),
    (200, {"code": "Ok", "routes": [leg(1040)]}),
], ids=["no-code", "http-partial", "array", "no-route", "outside-snap"])
def test_dated_transfer_never_uses_invalid_first_response_and_recovers(client, status, payload):
    rows = events("07:30-09:00: Xe từ Đà Nẵng đến Hội An")
    def transfer():
        return transfer_segments(rows, list(PLACES), client.route)[0]
    with patch("public_apis.urllib.request.build_opener") as opener:
        send = opener.return_value.open
        send.side_effect = [fake_response(payload, status), fake_response({"code":"Ok", "routes":[leg()]})]
        first = transfer()
        assert first["status"] == "ROAD_DATA_UNAVAILABLE"
        assert first["distance_km"] is first["duration_minutes"] is None
        assert "route_geometry" not in first
        assert transfer()["route_geometry_status"] == "OSRM_LIVE_GEOMETRY"
        assert transfer()["route_geometry_status"] == "OSRM_CACHE_GEOMETRY"
        assert send.call_count == 2
