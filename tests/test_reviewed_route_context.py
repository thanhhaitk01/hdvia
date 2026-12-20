"""Fixed synthetic transport and admin review snapshots. No provider or database."""
from datetime import datetime, timezone
from hashlib import sha256
import json

import pytest

from map_release import RELEASE_PATH, ROUTE_REVIEW_PATH, reviewed_route_context, route_geometry_sha256


ORIGIN = {"entity_id": "qa:start", "name": "Bến Giả Lập", "lat": .5, "lon": .2}
DESTINATION = {"entity_id": "qa:end", "name": "Đồi Giả Lập", "lat": .5, "lon": 1.8}
ROUTE = {"type": "LineString", "coordinates": [[.2,.5],[1.8,.5]]}
CLOCK = datetime(2035, 6, 11, 2, tzinfo=timezone.utc)
DAY = "2035-06-11"
SOURCE = {"url": "https://example.invalid/review", "license": "CC BY 4.0", "attribution": "Fixture"}
MAP_CREDIT = {"layer":"commune", "source_url": SOURCE["url"], "credit":SOURCE["attribution"], "license":SOURCE["license"]}


def directory_file(root, name, payload):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload).encode()
    path.write_bytes(raw)
    return sha256(raw).hexdigest()


def shape(code, name, x0, x1):
    return {"type": "Feature", "properties": {"code": code, "name": name, "layer": "commune"},
            "geometry": {"type": "Polygon", "coordinates": [[[x0,0],[x1,0],[x1,1],[x0,1],[x0,0]]]}}


def notice(kind, starts, expires):
    return {"kind":kind, "status":"REVIEWED", "detail":f"{kind} giả lập",
            "source":SOURCE, "issued_at":f"{DAY}T{starts}+00:00", "valid_until":f"{DAY}T{expires}+00:00"}


@pytest.fixture
def prepared(tmp_path):
    boundary = directory_file(tmp_path, RELEASE_PATH, {
        "type": "FeatureCollection", "hdvia": {"status": "APPROVED_FOR_PUBLICATION",
                                               "version":"fixture", "attribution":[MAP_CREDIT]},
        "features": [shape("QA1","Xã Lam giả lập",0,1), shape("QA2","Xã Phong giả lập",1,2)],
    })
    doc = {"schema":"hdvia-route-review-v1", "status":"APPROVED_FOR_GUIDE_REFERENCE",
           "boundary_sha256":boundary, "routes":[{
               "status":"REVIEWED_FOR_GUIDE_REFERENCE", "endpoint_ids":["qa:start","qa:end"],
               "geometry_sha256":route_geometry_sha256(ROUTE), "admin_level":"commune",
               "coverage":"REVIEWED_COMPLETE", "crossings":["QA1","QA2"],
               "crossing_source":SOURCE, "boundary_valid_from":"2035-01-01",
               "boundary_valid_through":"2035-12-31",
               "notices":[notice("congestion","01:50:00","02:10:00"),
                          notice("single_access","00:00:00","20:00:00"),
                          notice("vehicle_restriction","00:00:00","20:00:00")],
           }]}
    def resolve(*, day=DAY, geometry=ROUTE, origin=ORIGIN, dest=DESTINATION, pin=None):
        pin = directory_file(tmp_path, ROUTE_REVIEW_PATH, doc) if pin is None else pin
        return reviewed_route_context(str(tmp_path), boundary, pin, geometry, origin, dest, travel_date=day, now=CLOCK)
    return doc, resolve


def test_bound_road_review_returns_ordered_admin_and_timed_notices(prepared):
    _, resolve = prepared
    context = resolve()
    assert context["crossings"] == [{"code":"QA1","name":"Xã Lam giả lập"},{"code":"QA2","name":"Xã Phong giả lập"}]
    assert context["crossing_source"] == SOURCE
    assert [row["kind"] for row in context["notices"]] == ["congestion","single_access","vehicle_restriction"]
    assert resolve(day="2035-06-12")["notices"] == []
    assert resolve(day="2036-01-01") == {}


@pytest.mark.parametrize("change", ["review_missing", "pin_mismatch", "route", "identity", "orientation", "map", "duplicate"])
def test_route_never_borrows_unrelated_or_ambiguous_evidence(prepared, change):
    doc, resolve = prepared
    if change == "review_missing":
        doc["routes"][0]["status"] = "REVIEW_REQUIRED"
    elif change == "pin_mismatch":
        resolve()
        assert resolve(pin="f"*64) == {}
    elif change == "route":
        assert resolve(geometry={**ROUTE,"coordinates":[[.2,.5],[.6,.2],[1.8,.5]]}) == {}
    elif change == "identity":
        assert resolve(origin={**ORIGIN,"entity_id":"qa:lookalike"}) == {}
    elif change == "orientation":
        assert resolve(geometry={**ROUTE,"coordinates":ROUTE["coordinates"][::-1]},
                       origin=DESTINATION,dest=ORIGIN) == {}
    elif change == "map":
        doc["boundary_sha256"] = "f" * 64
    else:
        doc["routes"].append(doc["routes"][0])
    if change in {"review_missing","map","duplicate"}:
        assert resolve() == {}


def test_withdrawal_and_bad_admin_do_not_promote_geometry(prepared, tmp_path):
    doc, resolve = prepared
    assert resolve()["crossings"]
    doc["routes"][0]["crossings"] = ["QA1","UNKNOWN"]
    assert "crossings" not in resolve()
    doc["routes"][0]["crossings"] = ["QA1","QA2"]
    doc["routes"][0]["crossing_source"] = {**SOURCE,"license":"unknown"}
    assert "crossings" not in resolve()
    (tmp_path/RELEASE_PATH).unlink()
    assert resolve() == {}


def test_stale_future_missing_rights_and_unreviewed_road_claims_stay_out(prepared):
    doc, resolve = prepared
    doc["routes"][0]["notices"].extend([
        notice("congestion","01:00:00","01:15:00"),
        notice("congestion","01:45:00","03:00:00"),
        notice("congestion","02:00:01","02:15:00"),
        {**notice("vehicle_restriction","01:00:00","10:00:00"),"source":{**SOURCE,"license":""}},
        {**notice("single_access","01:00:00","10:00:00"),"status":"HOLD"},
    ])
    assert len(resolve()["notices"]) == 3


def test_rendered_tile_review_must_point_to_the_same_boundary(prepared, tmp_path):
    import sqlite3
    from map_tile_release import ARCHIVE_PATH, REVIEW_PATH, REVIEWS

    doc, _ = prepared
    boundary = doc["boundary_sha256"]
    review_pin = directory_file(tmp_path, ROUTE_REVIEW_PATH, doc)
    archive = tmp_path / ARCHIVE_PATH
    reviews = {key: {"status":"PASS", "evidence":"Fixture", "reviewer":"Fixture"} for key in REVIEWS}
    def create_tile_pack(source_digest):
        if archive.exists():
            archive.unlink()
        with sqlite3.connect(archive) as db:
            db.execute("CREATE TABLE metadata (key TEXT, value TEXT)")
            meta = {"format":"HDVIA_GEOJSON_TILE_PACK_V1", "levels":[5,8,11],
                    "status":"PENDING_TILE_VISUAL_REVIEW", "source_bundle_sha256":source_digest,
                    "source_meta":{"status":"APPROVED_FOR_PUBLICATION", "version":"fixture",
                                   "attribution":[MAP_CREDIT]}}
            db.executemany("INSERT INTO metadata VALUES (?,?)", ((key,json.dumps(value)) for key,value in meta.items()))
        return directory_file(tmp_path, REVIEW_PATH, {
            "status":"APPROVED_FOR_PUBLICATION", "source_bundle_sha256":source_digest,
            "archive_sha256":sha256(archive.read_bytes()).hexdigest(), "reviews":reviews,
        })
    def resolve_tile(pin):
        return reviewed_route_context(str(tmp_path),boundary,review_pin,ROUTE,ORIGIN,DESTINATION,
                                      travel_date=DAY,tile_review_sha=pin,now=CLOCK)
    assert resolve_tile(create_tile_pack("c"*64)) == {}
    good = create_tile_pack(boundary)
    assert resolve_tile(good)["crossings"]
    archive.unlink()
    assert resolve_tile(good) == {}
