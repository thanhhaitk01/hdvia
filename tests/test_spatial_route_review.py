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
                                   origin={"lat":.5,"lon":.2},destination={"lat":.5,"lon":.2},
                                   expected_crossings=["QA:A","QA:B","QA:A"])
    assert [x["code"] for x in receipt["intervals"]]==["QA:A","QA:B","QA:A"]
    assert receipt["release_sha256"]==sha
    assert receipt["complete_coverage"] is True
    assert receipt["public_display"] is False
    assert receipt["publication_authorized"] is False
    assert receipt["crossings_match"] is True
    shorter = trace_reviewed_route(str(tmp_path),sha,r,level="commune",
                                   origin={"lat":.5,"lon":.2},destination={"lat":.5,"lon":.2},
                                   expected_crossings=["QA:A","QA:B"])
    assert shorter["status"] == "HOLD_CROSSING_MISMATCH"
    assert shorter["crossings_match"] is False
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


def test_national_map_admission_crosschecks_approved_snapshot(tmp_path):
    from scripts.build_reviewed_map_bundle import REQUIRED_REVIEWS, compile_bundle

    provinces = [{"code":f"{i:02}","name":f"Tỉnh QA {i}"} for i in range(1,35)]
    communes = [{"code":f"{i:05}","name":f"Đơn vị QA {i}","type":kind,
                 "province_code":provinces[i%34]["code"]}
                for i,kind in enumerate(["xã"]*2599+["phường"]*709+["đặc khu"]*13,10000)]
    boundary = lambda row: {**feature(row["code"], 108, 109),"properties":{**row,"kind":row.get("type")}}
    points = [{"type":"Feature","geometry":{"type":"Point","coordinates":[108,16]},
               "properties":{"name":name,"code":f"QA-{i}","kind":"archipelago",
                             "map_category":"administrative_place","coordinate_scope":"cartographic_label_anchor_only"}}
              for i,name in enumerate(["Hoàng Sa","Trường Sa"])]
    reference = {"status":"OFFICIAL_VERIFIED","version":"synthetic","source":"synthetic",
                 "reviewer":"synthetic","provinces":provinces,"communes":communes}

    def layer(name, rows):
        pin = directory_payload(name, {"type":"FeatureCollection","features":rows})
        return {"id":name,"file":name,"sha256":pin,"status":"APPROVED","license":"synthetic",
                "source_url":"https://example.invalid/source","license_url":"https://example.invalid/license",
                "attribution":"synthetic"}

    def directory_payload(name, data):
        raw = json.dumps(data,ensure_ascii=False).encode()
        (tmp_path/name).write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    pin = directory_payload("register.json",reference)
    manifest = {"status":"APPROVED_FOR_PUBLICATION","version":"synthetic",
                "reviews":{key:{"status":"PASS","evidence":"synthetic","reviewer":"synthetic"}
                           for key in REQUIRED_REVIEWS},
                "national_administrative_reference":{"file":"register.json","sha256":pin},
                "layers":[layer("province",[boundary(row) for row in provinces]),
                          layer("commune",[boundary(row) for row in communes]),layer("place",points)]}
    observed=json.loads(compile_bundle(manifest,tmp_path))["hdvia"]["administrative_coverage"]
    assert observed == {"scope":"VN_NATIONAL","reference_sha256":pin,"reference_version":"synthetic",
                        "provinces":34,"communes":3321}
    manifest["layers"][2]=layer("place",points[:1])
    with pytest.raises(ValueError,match="archipelago"):
        compile_bundle(manifest,tmp_path)
    manifest["layers"][1]=layer("commune",[boundary(row) for row in communes[:-1]])
    with pytest.raises(ValueError,match="approved commune identities"):
        compile_bundle(manifest,tmp_path)
    directory_payload("register.json",{**reference,"status":"PENDING"})
    with pytest.raises(ValueError,match="reference checksum"):
        compile_bundle(manifest,tmp_path)
