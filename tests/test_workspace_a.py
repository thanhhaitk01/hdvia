from pathlib import Path
from journey_workspace_view import workspace_view

ROOT = Path(__file__).resolve().parents[1]

def test_workspace_public_projection_drops_internal_trace():
    result = {"places":[{"name":"Huế","lat":16.4,"lon":107.6,"secret":"not public"}],
              "days":[{"day":1,"places":["Huế"],"distance_km":10,"route_geometry_status":"LIVE_OSRM_GEOJSON","route_geometry":{"type":"LineString","coordinates":[[107.6,16.4],[107.7,16.5]]},"internal_trace":"hidden"}],
              "weather":{"Huế":[{"date":"2026-12-06","rain":70,"token":"hidden"}]*9},
              "risk_map":{"Huế":{"level":"HIGH","reason":"mưa","debug":"hidden"}},
              "live_data_fusion":{"destinations":{"Huế":{"marine":{"summary":{"wave_height":1.2,"trace":"hidden"}}}}},
              "raw_query":"hidden"}
    view = workspace_view(result)
    assert view["places"] == [{"name":"Huế","lat":16.4,"lon":107.6}]
    assert len(view["weather"]["Huế"]) == 7
    assert view["days"][0]["route_geometry"]["coordinates"] == [[107.6,16.4],[107.7,16.5]]
    assert "hidden" not in str(view)
    assert workspace_view(None) == {}

def test_workspace_static_and_dynamic_share_stable_sections():
    template=(ROOT/"templates/journey.html").read_text()
    chat=(ROOT/"static/hdvia-journey-chat.js").read_text()
    css=(ROOT/"static/hdvia-workspace-a.css").read_text()
    for key in ("journey-assistant","journey-map","journey-itinerary","journey-knowledge","journey-analysis"):
        assert template.count('id="'+key+'"') == 1
        assert 'href="#'+key+'"' in template
    assert "workspace-itinerary-content" in chat
    assert "hdvia:workspace-result" in chat
    assert 'id="journey-tools" class="workspace-a-context"' in template
    assert ".workspace-a-context:not([open]) > .workspace-a-context-content {display:none}" in css
    assert "grid-template-columns:minmax(0,1.4fr) minmax(0,1fr)" in css
    assert "@media(max-width:800px)" in css


def test_invalid_route_geometry_is_not_joined_across_missing_coordinates():
    row={"day":1,"route_geometry_status":"LIVE_OSRM_GEOJSON","route_geometry":{"type":"LineString","coordinates":[[107,16],[None,16],[108,17]]}}
    view=workspace_view({"days":[row]},3)
    assert view["journey_id"]==3
    assert view["days"][0]["route_geometry_status"]=="GEOMETRY_UNAVAILABLE"
    assert "route_geometry" not in view["days"][0]

def test_feedback_and_map_are_explicit_actions():
    app=(ROOT/"app.py").read_text()
    js=(ROOT/"static/hdvia-workspace-a.js").read_text()
    assert 'def journey_feedback_api():\n    if not require_csrf()' in app
    assert 'AND user_id=?' in app[app.index("def journey_feedback_api"):app.index('@app.get("/admin/phan-quyen")')]
    assert 'https://tile.openstreetmap.org/' not in js
    assert 'https://www.openstreetmap.org/?' not in js
    assert 'https://maps.opengis.vn/' not in js
    assert 'maps.opengis.vn' not in app
    assert 'tile.openstreetmap.org' not in app
    map_js=(ROOT/"static/hdvia-journey-map.js").read_text()
    assert 'placeDetail(place)' in map_js
    assert 'Chọn tuyến theo ngày' in map_js
    assert 'Màu cảnh báo' in map_js
    assert 'Bản đồ nền chưa sẵn sàng' in map_js
    assert 'feedbackJourney===id' in js


def test_mobile_forecasts_start_collapsed_without_hiding_risk_section():
    js = (ROOT / "static/hdvia-workspace-a.js").read_text(encoding="utf8")
    assert 'details.open=!window.matchMedia("(max-width: 800px)").matches' in js
    assert 'const risk=section("canh-bao","Cảnh báo an toàn")' in js

def test_geography_candidates_are_quarantined_and_valid():
    import json
    registry=json.loads((ROOT/"data/maps/layer_registry.json").read_text())
    assert registry["policy"]["default"]=="DENY_PUBLIC_DISPLAY"
    assert registry["policy"]["paid_api"] is False
    assert registry["policy"]["external_basemap_fallback"] is False
    if (ROOT/"VERSION").read_text().strip()=="1.0.0":
        # The explicitly clean release has withdrawn historical candidate data.
        # A candidate unexpectedly reappearing must FAIL this test.
        assert not (ROOT/"data/maps/physical-v1.candidate.geojson").exists()
        assert not (ROOT/"static/maps/physical-v1.candidate.geojson").exists()
        assert "physical-v1.candidate.geojson" not in (ROOT/"static/hdvia-workspace-a.js").read_text()
        return
    candidate=json.loads((ROOT/"data/maps/physical-v1.candidate.geojson").read_text())
    assert candidate["hdvia"]["status"]=="PENDING_VISUAL_REVIEW"
    assert len(candidate["features"]) > 0
    assert not (ROOT/"static/maps/physical-v1.candidate.geojson").exists()
    for f in candidate["features"]:
        assert f["geometry"]["type"]=="LineString"
        assert f["properties"]["layer"] in {"coastline","river"}
        assert len(f["geometry"]["coordinates"])>=2
        for x,y in f["geometry"]["coordinates"]:
            assert 95<=x<=120 and 5<=y<=26
    assert "physical-v1.candidate.geojson" not in (ROOT/"static/hdvia-workspace-a.js").read_text()

def test_candidate_admin_index_has_unique_codes_and_valid_hierarchy():
    import json
    from collections import Counter
    data=json.loads((ROOT/"data/maps/admin-index-v1.candidate.json").read_text())
    if (ROOT/"VERSION").read_text().strip()=="1.0.0":
        assert data["status"]=="HOLD_NO_REVIEWED_DATA"
        assert data["provinces"]==data["communes"]==data["source_blobs"]==[]
        assert not (ROOT/"static/maps/admin-index-v1.candidate.json").exists()
        return
    assert data["status"]=="PENDING_SOURCE_CROSSCHECK"
    assert "creativecommons.org/licenses/by/4.0/" in data["license"]
    provinces=data["provinces"]
    communes=data["communes"]
    assert len(provinces)==len({p["code"] for p in provinces})==34
    assert len(communes)==len({c["code"] for c in communes})==3321
    counts=Counter(c["province_code"] for c in communes)
    assert counts=={p["code"]:p["commune_count"] for p in provinces}
    assert not (ROOT/"static/maps/admin-index-v1.candidate.json").exists()


def test_coordinate_candidates_remain_private_and_exclude_uncertain_points():
    import json
    from collections import Counter
    if (ROOT/"VERSION").read_text().strip()=="1.0.0":
        assert not (ROOT/"data/maps/admin-points-v1.candidate.geojson").exists()
        assert not (ROOT/"static/maps/admin-points-v1.candidate.geojson").exists()
        assert "admin-points-v1.candidate.geojson" not in (ROOT/"static/hdvia-workspace-a.js").read_text()
        return
    doc=json.loads((ROOT/"data/maps/admin-points-v1.candidate.geojson").read_text())
    index=json.loads((ROOT/"data/maps/admin-index-v1.candidate.json").read_text())
    features=doc["features"]
    assert doc["hdvia"]["status"]=="PENDING_POSITION_VERIFICATION"
    assert len(features)==3220
    provinces={r["code"]:r for r in index["provinces"]}
    communes={r["code"]:r for r in index["communes"]}
    seen=set()
    commune_coords=[]
    for f in features:
        row=f["properties"]
        code=row["code"]
        assert f["geometry"]["type"]=="Point"
        x,y=f["geometry"]["coordinates"]
        assert 95<=x<=120 and 5<=y<=26
        assert (row["level"],code) not in seen
        seen.add((row["level"],code))
        assert row["status"]=="PENDING_POSITION_VERIFICATION"
        if row["level"]==2:
            assert communes[code]["name"]==row["name"]
            assert communes[code]["province_code"]==row["province_code"]
            assert communes[code]["kind"]!="Đặc khu"
            commune_coords.append((x,y))
        else:
            assert provinces[code]["name"]==row["name"]
    assert all(n==1 for n in Counter(commune_coords).values())
    assert not (ROOT/"static/maps/admin-points-v1.candidate.geojson").exists()
    assert "admin-points-v1.candidate.geojson" not in (ROOT/"static/hdvia-workspace-a.js").read_text()


def test_optional_google_companion_is_review_gated_and_separate():
    app=(ROOT/"app.py").read_text(encoding="utf-8")
    html=(ROOT/"templates/journey.html").read_text(encoding="utf-8")
    js=(ROOT/"static/hdvia-google-companion.js").read_text(encoding="utf-8")
    local=(ROOT/"static/hdvia-workspace-a.js").read_text(encoding="utf-8")
    assert 'os.environ.get("HDVIA_GOOGLE_MAPS_REVIEWED", "") == "1"' in app
    assert 'os.environ.get("HDVIA_GOOGLE_EMBED_REVIEWED", "") == "1"' in app
    assert "{% if config.get('HDVIA_GOOGLE_MAPS_REVIEWED') %}" in html
    assert 'data-reviewed="1"' in html
    assert 'root.dataset.reviewed !== "1"' in js
    assert 'window.confirm(' in js
    assert 'if (permit()) window.open' in js
    assert 'if(!p || !permit()) return' in js
    assert 'https://www.google.com/maps/embed/v1/view' in js
    assert 'language:"vi",region:"VN"' in js
    assert 'preview.replaceChildren()' in js
    assert 'fetch(' not in js
    assert 'google.com/maps' not in local
    assert 'frame-src' in app


def test_reviewed_bundle_reader_fails_closed(tmp_path):
    import json
    import hashlib
    from map_release import read_reviewed_bundle, RELEASE_PATH
    path=tmp_path / RELEASE_PATH
    path.parent.mkdir(parents=True)
    payload={"type":"FeatureCollection","hdvia":{"status":"APPROVED_FOR_PUBLICATION","version":"fixture","attribution":[{"credit":"fixture","license":"fixture"}]},"features":[{"type":"Feature","properties":{"layer":"river"},"geometry":{"type":"LineString","coordinates":[[107,16],[108,17]]}}]}
    raw=json.dumps(payload).encode()
    path.write_bytes(raw)
    sha=hashlib.sha256(raw).hexdigest()
    assert read_reviewed_bundle(str(tmp_path),"")==None
    assert read_reviewed_bundle(str(tmp_path),"0"*64)==None
    assert read_reviewed_bundle(str(tmp_path),sha)==raw
    payload["hdvia"]["status"]="PENDING_VISUAL_REVIEW"
    raw=json.dumps(payload).encode()
    path.write_bytes(raw)
    assert read_reviewed_bundle(str(tmp_path),hashlib.sha256(raw).hexdigest()) is None

def test_local_map_release_is_opt_in_and_does_not_load_candidates():
    map_js=(ROOT/"static/hdvia-journey-map.js").read_text(encoding="utf8")
    template=(ROOT/"templates/journey.html").read_text(encoding="utf8")
    legacy=(ROOT/"qa/browser/reviewed-map-fixtures.js").read_text(encoding="utf8")
    assert 'APPROVED_FOR_PUBLICATION' in legacy and 'drawReviewedLayer' in legacy
    assert 'const url="/api/v1/maps/view/"+key+"?v="+version' in legacy
    assert 'data-basemap-pin=' in template and "HDVIA_BASEMAP_SHA256" in template
    assert 'cache:"no-store"' in map_js and 'request.abort()' in map_js
    assert '/api/v1/maps/view/' not in map_js and ".candidate.geojson" not in map_js
    assert 'reviewed-map-fixtures.js' not in template



def test_reviewed_view_selects_only_visible_layers_and_rejects_bad_grid(tmp_path):
    import json, hashlib, pytest
    from map_release import RELEASE_PATH, read_reviewed_view, _project
    path=tmp_path / RELEASE_PATH
    path.parent.mkdir(parents=True)
    def f(layer,x,y):
        return {"type":"Feature","properties":{"layer":layer},"geometry":{"type":"Point","coordinates":[x,y]}}
    doc={"type":"FeatureCollection","hdvia":{"status":"APPROVED_FOR_PUBLICATION","version":"fixture","attribution":[{"credit":"fixture","license":"fixture"}]},"features":[f("river",108,16),f("commune",108,16),f("river",0,0)]}
    raw=json.dumps(doc).encode()
    path.write_bytes(raw)
    sha=hashlib.sha256(raw).hexdigest()
    for zoom,expected in [(5,["river"]),(10,["river","commune"])]:
        a,b=_project(108,16)
        n=2**zoom
        x,y=int(a*n),int(b*n)
        view=json.loads(read_reviewed_view(str(tmp_path),sha,zoom,x,y,x,y))
        assert [row["properties"]["layer"] for row in view["features"]]==expected
        assert view["grid"]==[zoom,x,y,x,y]
    assert read_reviewed_view(str(tmp_path),"",5,0,0,0,0) is None
    with pytest.raises(ValueError):
        read_reviewed_view(str(tmp_path),sha,12,0,0,100,100)


def test_tile_archive_review_and_view(tmp_path):
    import gzip, hashlib, json, sqlite3
    import pytest
    from map_tile_release import ARCHIVE_PATH, REVIEW_PATH, REVIEWS, read_tile_view
    sha=lambda raw:hashlib.sha256(raw).hexdigest()
    path=tmp_path/ARCHIVE_PATH
    path.parent.mkdir(parents=True)
    source={"status":"APPROVED_FOR_PUBLICATION","version":"test-fixture","attribution":[{"layer":"river","credit":"fixture","license":"fixture"}]}
    tile={"type":"FeatureCollection","hdvia":{"version":"test-fixture","status":"PENDING_TILE_VISUAL_REVIEW"},"tile":[5,25,14],"features":[{"type":"Feature","properties":{"layer":"river"},"geometry":{"type":"LineString","coordinates":[[108,16],[108.1,16.1]]}}]}
    raw=json.dumps(tile).encode()
    with sqlite3.connect(path) as db:
        db.executescript("CREATE TABLE metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL); CREATE TABLE tiles (z INTEGER,x INTEGER,y INTEGER,body BLOB,sha256 TEXT,raw_bytes INTEGER,PRIMARY KEY(z,x,y));")
        meta={"format":"HDVIA_GEOJSON_TILE_PACK_V1","status":"PENDING_TILE_VISUAL_REVIEW","source_meta":source,"source_bundle_sha256":"a"*64,"levels":[5,8,11]}
        db.executemany("INSERT INTO metadata VALUES (?,?)",[(k,json.dumps(v)) for k,v in meta.items()])
        db.execute("INSERT INTO tiles VALUES (?,?,?,?,?,?)",(5,25,14,gzip.compress(raw),sha(raw),len(raw)))
    review={"status":"APPROVED_FOR_PUBLICATION","archive_sha256":sha(path.read_bytes()),"source_bundle_sha256":"a"*64,"reviews":{k:{"status":"PASS","reviewer":"test fixture only","evidence":"synthetic"} for k in REVIEWS}}
    review_path=tmp_path/REVIEW_PATH
    raw=json.dumps(review).encode()
    review_path.write_bytes(raw)
    version=sha(raw)
    result=json.loads(read_tile_view(str(tmp_path),version,5,25,14,25,14))
    assert result["features"]==tile["features"]
    assert result["hdvia"]==source
    assert json.loads(read_tile_view(str(tmp_path),version,5,0,0,0,0))["features"]==[]
    assert read_tile_view(str(tmp_path),"0"*64,5,25,14,25,14) is None
    with pytest.raises(ValueError):
        read_tile_view(str(tmp_path),version,6,0,0,0,0)
    review["reviews"]["tile_visual_review"]["status"]="PENDING"
    raw=json.dumps(review).encode()
    review_path.write_bytes(raw)
    assert read_tile_view(str(tmp_path),sha(raw),5,25,14,25,14) is None
    assert read_tile_view(str(tmp_path),version,5,25,14,25,14) is None
    review["reviews"]["tile_visual_review"]["status"]="PASS"
    review["archive_sha256"]="b"*64
    raw=json.dumps(review).encode()
    review_path.write_bytes(raw)
    assert read_tile_view(str(tmp_path),sha(raw),5,25,14,25,14) is None
    # Restore the approved manifest, then withdraw the archive itself.
    review["archive_sha256"]=sha(path.read_bytes())
    review_path.write_bytes(json.dumps(review).encode())
    assert read_tile_view(str(tmp_path),version,5,25,14,25,14) is not None
    path.unlink()
    assert read_tile_view(str(tmp_path),version,5,25,14,25,14) is None


def test_reviewed_map_cache_detects_withdrawal_and_recovery(tmp_path):
    import hashlib, json
    from map_release import RELEASE_PATH, read_reviewed_bundle, read_reviewed_view
    p = tmp_path / RELEASE_PATH
    p.parent.mkdir(parents=True)
    raw = json.dumps({"type":"FeatureCollection","hdvia":{"status":"APPROVED_FOR_PUBLICATION",
        "version":"fixture","attribution":[{"credit":"fixture","license":"fixture"}]},
        "features":[{"type":"Feature","properties":{"layer":"river"},
                     "geometry":{"type":"Point","coordinates":[0,0]}}]}).encode()
    sha = hashlib.sha256(raw).hexdigest()
    root = str(tmp_path)
    # A missing artifact must not be cached forever.
    assert read_reviewed_bundle(root,sha) is None
    p.write_bytes(raw)
    assert read_reviewed_bundle(root,sha)==raw
    assert read_reviewed_view(root,sha,0,0,0,0,0) is not None
    # Both warmed caches must reject a withdrawn or changed artifact.
    p.write_bytes(raw + b" ")
    assert read_reviewed_bundle(root,sha) is None
    assert read_reviewed_view(root,sha,0,0,0,0,0) is None
    p.write_bytes(raw)
    assert read_reviewed_view(root,sha,0,0,0,0,0) is not None
    p.unlink()
    assert read_reviewed_view(root,sha,0,0,0,0,0) is None


def test_map_http_rechecks_local_release_on_retry(monkeypatch, tmp_path):
    import hashlib
    import json
    import app as web
    from map_release import RELEASE_PATH

    path = tmp_path / RELEASE_PATH
    path.parent.mkdir(parents=True)
    doc = {"type": "FeatureCollection",
           "hdvia": {"status": "APPROVED_FOR_PUBLICATION", "version": "fixture",
                     "attribution": [{"layer": "river", "credit": "fixture", "license": "fixture"}]},
           "features": [{"type": "Feature", "properties": {"layer": "river"},
                         "geometry": {"type": "Point", "coordinates": [0, 0]}}]}
    monkeypatch.setattr(web, "BASE", str(tmp_path))
    monkeypatch.setitem(web.app.config, "HDVIA_MAP_TILE_RELEASE_SHA256", "")
    client = web.app.test_client()

    def pin(document):
        raw = json.dumps(document).encode()
        path.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        monkeypatch.setitem(web.app.config, "HDVIA_MAP_RELEASE_SHA256", digest)
        return "/api/v1/maps/view/0/0/0/0/0?v=" + digest

    view = pin(doc)
    bundle = "/api/v1/maps/reviewed-bundle"
    status = "/api/v1/maps/release-status?v=" + view.split("?v=")[1]
    response = client.get(status)
    assert response.status_code == 204 and response.cache_control.no_store
    assert client.get(status.replace(view.split("?v=")[1], "0" * 64)).status_code == 404
    for url in (view, bundle):
        response = client.get(url)
        assert response.status_code == 200
        assert response.get_json()["features"] == doc["features"]
        assert response.cache_control.no_store
    path.unlink()
    for url in (view, bundle, status):
        response = client.get(url)
        assert response.status_code == 404
        assert response.cache_control.no_store
    doc["features"][0]["properties"] = None
    assert client.get(pin(doc)).status_code == 404
    assert client.get(bundle).status_code == 404
    doc["features"][0]["properties"] = {"layer": "river"}
    doc["hdvia"]["attribution"] = [None]
    assert client.get(pin(doc)).status_code == 404
    assert client.get(bundle).status_code == 404
