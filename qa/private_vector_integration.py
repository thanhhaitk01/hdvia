"""Actual app routes + local pack + ephemeral PostgreSQL quota. REFERENCE ONLY."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit,quote
from concurrent.futures import ThreadPoolExecutor
import hashlib, json, os, sqlite3, gzip, psycopg

from basemap_provider import Protomaps, read_manifest
from basemap_private_bundle import BUNDLE_PATH
from qa.assistant_browser import local_website
from qa.basemap_fixture import KEY, ORIGIN, write_manifest
from qa.build_private_vector_bundle import build

port=int(os.environ["QA_PG_PORT"])
admin=f"postgresql://postgres:local_ci_fixture_only@127.0.0.1:{port}/hdvia_map_quota_qa"
runtime=f"postgresql://map_quota_runtime:local_ci_fixture_only@127.0.0.1:{port}/hdvia_map_quota_qa"
with psycopg.connect(admin,autocommit=True) as db:
    assert db.execute("SELECT current_database()").fetchone()[0]=="hdvia_map_quota_qa"
    db.execute(Path("qa/private_vector_quota_fixture.sql").read_text())
    print("POSTGRES",db.execute("SHOW server_version").fetchone()[0])

def configure(requests,bytes_,month=True):
    with psycopg.connect(admin) as db:
        db.execute("DELETE FROM map_quota.budget")
        db.execute("INSERT INTO map_quota.budget(kind,bucket,limit_requests,limit_bytes) VALUES ('day',(clock_timestamp() AT TIME ZONE 'UTC')::date,%s,%s)",(requests,bytes_))
        if month:
            db.execute("INSERT INTO map_quota.budget(kind,bucket,limit_requests,limit_bytes) VALUES ('month',date_trunc('month',clock_timestamp() AT TIME ZONE 'UTC')::date,%s,%s)",(requests,bytes_))
def counters():
    with psycopg.connect(admin) as db:
        return {k:[r,b] for k,r,b in db.execute("SELECT kind,used_requests,used_bytes FROM map_quota.budget ORDER BY kind")}

cases=[]
def ok(name):
    cases.append(name);print("PASS",name,flush=True)

with TemporaryDirectory(prefix="hdvia-private-vector-qa-") as tmp:
    root=Path(tmp); pack=root/BUNDLE_PATH
    archive=next(Path("reference").rglob("vietnam-z10.reference.pmtiles"))
    bundle_sha=build(archive,pack,"map-assets")
    print("PACK",bundle_sha,pack.stat().st_size)
    styles={t:json.loads(Path("styles-out",t+".json").read_text()) for t in ("light","dark")}
    from basemap_provider import REVIEW_FIELDS
    doc={"revision":1,"provider":"protomaps","origin":ORIGIN,"status":"APPROVED_FOR_DISPLAY","maxzoom":10,
         "valid_until":"2099-01-01T00:00:00Z","reviews":dict.fromkeys(REVIEW_FIELDS,"DISPOSABLE REFERENCE QA ONLY"),
         "delivery":"private_bundle","private_bundle_sha256":bundle_sha,"styles":styles}
    _,pin=write_manifest(root,doc)
    approved=read_manifest(str(root),pin)
    assert approved and approved.private_bundle_sha256==bundle_sha
    ok("actual Vietnamese manifest and private pack accepted only in temporary fixture")
    with local_website(root/"runtime") as (origin,cookies,_,_,_):
        from app import app
        auth={"Cookie":cookies["GUIDE"]["name"]+"="+cookies["GUIDE"]["value"]}
        def get(path, headers=auth, method="GET"):
            try:
                with urlopen(Request(origin+path,headers=headers,method=method),timeout=10) as r:
                    return r.status,r.read(),dict(r.headers)
            except HTTPError as e:
                with e:return e.code,e.read(),dict(e.headers)
        with (patch("app.BASE",str(root)),patch.dict(app.config,HDVIA_BASEMAP_SHA256=pin),
              patch.dict(os.environ,HDVIA_BASEMAP_STOP="0",HDVIA_BASEMAP_HOSTS=urlsplit(origin).netloc,
                         HDVIA_PROTOMAPS_ORIGIN_TOKEN=KEY,HDVIA_PROTOMAPS_ORIGIN=ORIGIN),
              patch("basemap_private_bundle.database_url",return_value=runtime),
              patch.object(Protomaps,"fetch",side_effect=AssertionError("outbound fetch forbidden"))):
            configure(1000,100000000)
            base=f"/api/v1/basemap/{pin}"
            assert get(base+"/status")[0]==204
            style=get(base+"/style/light")
            assert style[0]==200 and style[2]["Cache-Control"]=="no-store"
            s=json.loads(style[1])["style"]
            tile_template=s["sources"]["protomaps"]["tiles"][0]
            tile=tile_template.format(z=8,x=203,y=112)
            with sqlite3.connect(pack) as db:
                expected=gzip.decompress(db.execute("SELECT payload FROM resources JOIN blobs ON blob_id=id WHERE path='/basemap/tiles/8/203/112.pbf'").fetchone()[0])
            assert expected and get(tile,{},method="GET")[0]==404
            assert get(tile,auth|{"Host":"wrong.example"})[0]==404
            assert get(tile,method="HEAD")[0]==405
            assert get(tile.replace(pin,"0"*64))[0]==404
            assert counters()=={"day":[0,0],"month":[0,0]}
            ok("anonymous, wrong host, wrong pin and HEAD denied before reservation")
            res=get(tile)
            assert res[0]==200 and res[1]==expected and res[2]["Cache-Control"]=="no-store"
            assert KEY.encode() not in res[1] and res[2]["Content-Type"].startswith("application/vnd.mapbox-vector-tile")
            assert counters()=={"day":[1,len(expected)],"month":[1,len(expected)]}
            ok("actual authenticated route returns exact real vector tile and reserves exact payload")
            glyph=s["glyphs"].format(fontstack=quote("Noto Sans Regular"),range="0-255")
            sprite=s["sprite"]+".png"
            g=get(glyph);p=get(sprite)
            assert g[0]==p[0]==200 and g[1]==Path("map-assets/fonts/Noto Sans Regular/0-255.pbf").read_bytes()
            assert p[1]==Path("map-assets/sprites/v4/light.png").read_bytes()
            total=len(expected)+len(g[1])+len(p[1])
            assert counters()=={"day":[3,total],"month":[3,total]}
            ok("real glyph and sprite served through same quota")
            assert get(tile_template.format(z=10,x=0,y=0))[0:2]==(200,b"")
            assert get(s["glyphs"].format(fontstack="Unknown",range="0-255"))[0]==404
            assert counters()=={"day":[4,total+1],"month":[4,total+1]}
            ok("empty vector tile still consumes one reservation, missing glyph denied")
            configure(5,100000000)
            with ThreadPoolExecutor(max_workers=4) as pool:
                replies=list(pool.map(lambda _:get(tile)[0],range(20)))
            assert replies.count(200)==5 and replies.count(429)==15,replies
            assert counters()=={"day":[5,5*len(expected)],"month":[5,5*len(expected)]}
            ok("20 concurrent HTTP calls across independent quota transactions respect global request cap")
            configure(100,len(expected)*2+len(expected)//2)
            with ThreadPoolExecutor(max_workers=4) as pool:
                replies=list(pool.map(lambda _:get(tile)[0],range(12)))
            assert replies.count(200)==2 and replies.count(429)==10,replies
            assert counters()=={"day":[2,2*len(expected)],"month":[2,2*len(expected)]}
            ok("global byte cap respected through actual HTTP route")
            configure(10,100000000,month=False)
            assert get(tile)[0]==429 and counters()=={"day":[0,0]}
            ok("missing month bucket fails closed")
            configure(10,100000000)
            with patch("basemap_private_bundle.database_url",return_value=runtime.replace(f":{port}/",":1/")):
                assert get(tile)[0]==503
            assert counters()=={"day":[0,0],"month":[0,0]}
            ok("database unreachable fails closed")
            with patch.dict(os.environ,HDVIA_BASEMAP_STOP="1"):
                assert get(base+"/status")[0]==404 and get(tile)[0]==404 and get(base+"/style/light")[0]==404
            assert counters()=={"day":[0,0],"month":[0,0]}
            ok("STOP=1 blocks status/style/tile and makes no reservation")
            assert get("/data/maps/releases/private-vector-v1.sqlite")[0]==404
            assert get("/static/data/maps/releases/private-vector-v1.sqlite")[0]==404
            ok("no raw archive public route")
            # Simulate changed immutable package; release pin must stop all requests.
            with pack.open("r+b") as stream:
                stream.seek(-1,2);b=stream.read(1);stream.seek(-1,2);stream.write(bytes([b[0]^1]))
            assert get(base+"/status")[0]==404 and get(tile)[0]==404
            assert counters()=={"day":[0,0],"month":[0,0]}
            ok("archive tampering revokes map access")
report={"status":"QA_ONLY_REFERENCE_NOT_APPROVED","cases":cases,"total":len(cases),
        "candidate_base":"d31d3196c8d3b657d494d82ae48c1e85343f3853","private_pack_sha256":bundle_sha,
        "live_deployment":False,"production_write":False,"limits":"fixture only; body byte cap not total hosting billing cap"}
Path("private-vector-result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
print("PRIVATE_VECTOR_INTEGRATION",json.dumps(report))
