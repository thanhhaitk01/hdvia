"""Isolated route and image inventory checks. No provider calls."""
import json

import pytest

from geo_temporal_intelligence import alternative_route_options, geometry_matches_endpoints, plan_stop
import media_warehouse as warehouse


A = [108.10, 16.0]
B = [108.106, 16.0]  # About 640 m away, so both endpoint snap zones overlap.
ORIGIN = dict(lat=A[1], lon=A[0])
DESTINATION = dict(lat=B[1], lon=B[0])
ENDS = ((A[1], A[0]), (B[1], B[0]))


def route(points, label="Road A"):
    return dict(distance=800, duration=150, legs=[dict(summary=label)],
                geometry=dict(type="LineString", coordinates=points))


def envelope(*routes):
    return dict(ok=True, status_code=200, data=dict(code="Ok", routes=list(routes)))


@pytest.mark.parametrize("points,allowed", [
    ([A, B], True),
    ([[108.101, 16.0], [108.105, 16.0]], True),
    ([B, A], False),
    ([[108.105, 16.0], [108.101, 16.0]], False),
    ([A, B, A], False),
])
def test_snap_radius_does_not_authorize_reversed_short_routes(points, allowed):
    item = route(points)
    assert geometry_matches_endpoints(item["geometry"], ORIGIN, DESTINATION) is allowed
    assert bool(alternative_route_options(envelope(item), endpoints=ENDS)) is allowed
    stop = plan_stop(ORIGIN, DESTINATION, route_result=envelope(item)["data"])
    assert (stop["distance_type"] == "LIVE_ROAD_ROUTE") is allowed


def test_duplicate_vertices_do_not_create_another_road():
    items = envelope(route([A, B]), route([A, A, B, B], "A duplicate"),
                     route([A, [108.103, 16.001], B], "Road B"))
    opts = alternative_route_options(items, endpoints=ENDS)
    assert [o["road_summary"] for o in opts] == ["Road A", "Road B"]


def test_malformed_metric_does_not_discard_subsequent_evidence():
    items = envelope(dict(route([A, B]), distance=10**400), route([A, B], "Road B"))
    assert [o["road_summary"] for o in alternative_route_options(items, endpoints=ENDS)] == ["Road B"]


@pytest.mark.parametrize("source_license,approved", [
    ("CC BY-SA 4.0", False), ("CC BY-NC 4.0", False), ("CC0", True),
])
def test_media_audit_reports_conflicting_license_as_unapproved(
        monkeypatch, tmp_path, source_license, approved):
    record = warehouse.build_media_record(
        entity_id="qa:test", entity_name="Test",
        candidate=dict(url="https://img.example/a.jpg", source_url="https://example.org/item",
                       license="CC0"),
        score=97, confidence="HIGH",
        evidence=dict(visual_verification=dict(status="VERIFIED", score=97, verdict="MATCH",
                                               observed_subjects=["Test"], contradictions=[])))
    record["provenance"] = {"license": source_license}
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps({"records": [record]}), encoding="utf-8")
    monkeypatch.setattr(warehouse, "MEDIA_INDEX", path)
    assert warehouse.media_is_publishable(record) is approved
    audit = warehouse.audit_inventory("Test")
    assert audit["publishable"] == int(approved)
    assert audit["issue_counts"].get("REUSE_RIGHTS_NOT_APPROVED", 0) == int(not approved)
    assert audit["external_calls"] == 0


@pytest.mark.parametrize("points,allowed", [
    ([A, B, A], True),
    ([B, A, B], True),  # Both snapped ends are the same point within 1 km.
    ([A, B], False),  # Different ends, even though both are within 1 km.
    ([A, A, A], False),
    ([[108.13, 16.0], A, [108.13, 16.0]], False),
])
def test_round_trip_requires_a_closed_nontrivial_line_within_snap_radius(points, allowed):
    item = route(points)
    assert geometry_matches_endpoints(item["geometry"], ORIGIN, ORIGIN) is allowed
    assert bool(alternative_route_options(envelope(item), endpoints=(ENDS[0], ENDS[0]))) is allowed
    stop = plan_stop(ORIGIN, ORIGIN, route_result=envelope(item)["data"])
    assert (stop["distance_type"] == "LIVE_ROAD_ROUTE") is allowed
