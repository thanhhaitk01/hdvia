"""Synthetic administrative geometry only; no real place or source access."""
import hashlib
import json
import pytest

from map_release import RELEASE_PATH
from scripts.map_route_crossing import CandidateRouteIndex


def feature(code, x0, x1, layer="commune"):
    return {"type":"Feature","properties":{"code":code,"name":code,"layer":layer},
            "geometry":{"type":"Polygon","coordinates":[
                [[x0,0],[x1,0],[x1,1],[x0,1],[x0,0]]]}}


def route(*points):
    return {"type":"LineString","coordinates":[list(p) for p in points]}


def pack(root, features):
    path = root / RELEASE_PATH
    path.parent.mkdir(parents=True,exist_ok=True)
    raw = json.dumps({"type":"FeatureCollection","hdvia":{
        "status":"APPROVED_FOR_PUBLICATION","version":"synthetic",
        "attribution":[{"layer":"commune","credit":"synthetic","license":"fixture"}]},
        "features":features}).encode()
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest(), path


def test_spatial_review_binds_exact_release_and_route_in_order(tmp_path):
    from scripts.map_route_crossing import trace_reviewed_route
    sha, path = pack(tmp_path,[feature("QA:A",0,1),feature("QA:B",1,2),
                               feature("QA:P",0,2,"province")])
    r = route((.2,.5),(1.8,.5),(.2,.5))
    receipt = trace_reviewed_route(str(tmp_path),sha,r,level="commune",
                                   origin={"lat":.5,"lon":.2},destination={"lat":.5,"lon":.2})
    assert [x["code"] for x in receipt["intervals"]]==["QA:A","QA:B","QA:A"]
    assert receipt["release_sha256"]==sha
    assert receipt["complete_coverage"] is True
    assert receipt["public_display"] is False
    assert receipt["publication_authorized"] is False
    assert receipt["route_sha256"] == hashlib.sha256(json.dumps(r,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    path.unlink()
    assert trace_reviewed_route(str(tmp_path),sha,r,level="commune",
        origin={"lat":.5,"lon":.2},destination={"lat":.5,"lon":.2})["intervals"]==[]


def test_spatial_review_gaps_or_wrong_endpoints_never_accept(tmp_path):
    from scripts.map_route_crossing import trace_reviewed_route
    sha,_=pack(tmp_path,[feature("QA:A",0,.8),feature("QA:B",1.2,2)])
    r=route((.2,.5),(1.8,.5))
    args={"origin":{"lat":.5,"lon":.2},"destination":{"lat":.5,"lon":1.8}}
    receipt=trace_reviewed_route(str(tmp_path),sha,r,level="commune",**args)
    assert receipt["status"]=="HOLD_INCOMPLETE_COVERAGE"
    assert [x["status"] for x in receipt["intervals"]]==["CANDIDATE_CROSSING","UNCOVERED","CANDIDATE_CROSSING"]
    assert trace_reviewed_route(str(tmp_path),sha,r,level="commune",
        origin=args["destination"],destination=args["origin"])["intervals"]==[]


def test_crossing_budget_never_returns_partial_crossings(monkeypatch):
    import scripts.map_route_crossing as spatial
    index=CandidateRouteIndex([feature("QA:A",0,1),feature("QA:B",1,2)])
    monkeypatch.setattr(spatial,"MAX_INTERSECTIONS",1,raising=False)
    with pytest.raises(ValueError,match="budget"):
        index.trace(route((.2,.5),(1.8,.5)))
