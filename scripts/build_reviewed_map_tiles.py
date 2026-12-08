"""Offline, reviewed-only GeoJSON tile pack. Runtime integration is separate.
Builds a local SQLite archive, not public static files. Never modifies source.
"""
import argparse
import gzip
import hashlib
import json
import math
import os
import sqlite3
import tempfile
from pathlib import Path
from shapely.geometry import shape, box, mapping
from shapely.strtree import STRtree
from build_reviewed_map_bundle import compile_bundle, MAX_INPUT

LEVELS=(5,8,11)
MAX_TILE_RAW=512*1024
MAX_TILE_COMPRESSED=128*1024
MAX_PACK_BYTES=128*1024*1024
MAX_CELLS=30000
MIN_Z={"commune":8,"road":8,"rail":8,"place":8}
REGION=(95,5,120,26)

def minimum_zoom(props, family):
    # Only explicitly reviewed administrative point labels may appear
    # in the overview. Ordinary destinations keep their existing threshold.
    if (props.get("layer") == "place"
            and props.get("map_category") == "administrative_place"
            and props.get("kind") in ("province", "archipelago")
            and family == {"Point"}):
        return 5
    return MIN_Z.get(props["layer"], 0)

def project(x,y,z):
    n=2**z
    return ((x+180)/360*n,(1-math.asinh(math.tan(math.radians(y)))/math.pi)/2*n)

def inverse(x,y,z):
    n=2**z
    return x/n*360-180, math.degrees(math.atan(math.sinh(math.pi*(1-2*y/n))))

def tile_bounds(z,x,y):
    left,top=inverse(x,y,z)
    right,bottom=inverse(x+1,y+1,z)
    return box(left,bottom,right,top)

def cell_range(bounds,z):
    left,bottom,right,top=bounds
    a,b=project(left,top,z)
    c,d=project(right,bottom,z)
    n=2**z
    return (max(0,min(n-1,math.floor(a))),max(0,min(n-1,math.floor(b))),
            max(0,min(n-1,math.floor(c))),max(0,min(n-1,math.floor(d))))

def parts(geom,family):
    if geom.is_empty:
        return
    if geom.geom_type in family:
        yield geom
    elif geom.geom_type in ("GeometryCollection","MultiPolygon","MultiLineString","MultiPoint"):
        for child in geom.geoms:
            yield from parts(child,family)

def encode_tile(meta,z,x,y,features):
    body={"type":"FeatureCollection","hdvia":meta,"tile":[z,x,y],"features":features}
    raw=json.dumps(body,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    if len(raw)>MAX_TILE_RAW:
        raise ValueError(f"tile {z}/{x}/{y} exceeds raw budget; review a lower-density source")
    zipped=gzip.compress(raw,compresslevel=6,mtime=0)
    if len(zipped)>MAX_TILE_COMPRESSED:
        raise ValueError(f"tile {z}/{x}/{y} exceeds compressed budget")
    return raw,zipped

def write_pack(manifest,root,output):
    # Only the existing reviewed-source compiler can admit source geometry.
    blob=compile_bundle(manifest,root,max_bytes=MAX_INPUT)
    doc=json.loads(blob)
    source_meta=doc["hdvia"]
    if output.exists():
        raise ValueError("output exists; use a new release filename")
    geometries,rows=[],[]
    for f in doc["features"]:
        geom=shape(f["geometry"])
        a,b,c,d=geom.bounds
        if not (REGION[0]<=a<=c<=REGION[2] and REGION[1]<=b<=d<=REGION[3]):
            raise ValueError("feature outside reviewed HDVIA region")
        props=f["properties"]
        layer=props["layer"]
        # Clip original administrative outlines, not polygon fills: no fake
        # administrative border along an artificial tile boundary.
        if layer in ("province","commune") and geom.geom_type in ("Polygon","MultiPolygon"):
            geom=geom.boundary
        family=({"LineString"} if geom.geom_type in ("LineString","MultiLineString") else
                {"Polygon"} if geom.geom_type in ("Polygon","MultiPolygon") else {"Point"})
        geometries.append(geom)
        rows.append((props,family))
    tree=STRtree(geometries)
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix=".tile-pack-",suffix=".sqlite",dir=output.parent)
    os.close(fd)
    temp=Path(name)
    count=total=0
    try:
        db=sqlite3.connect(temp)
        try:
            db.executescript("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL); CREATE TABLE tiles (z INTEGER NOT NULL,x INTEGER NOT NULL,y INTEGER NOT NULL,body BLOB NOT NULL,sha256 TEXT NOT NULL,raw_bytes INTEGER NOT NULL,PRIMARY KEY(z,x,y)) WITHOUT ROWID;")
            metadata={"format":"HDVIA_GEOJSON_TILE_PACK_V1","status":"PENDING_TILE_VISUAL_REVIEW",
                      "source_bundle_sha256":hashlib.sha256(blob).hexdigest(),"levels":LEVELS,
                      "source_meta":source_meta,"geometry_note":"Administrative outlines clipped without artificial tile borders. Polygon fills may have clip edges; renderer must not stroke those edges."}
            db.executemany("INSERT INTO metadata VALUES (?,?)",[(k,json.dumps(v,ensure_ascii=False)) for k,v in metadata.items()])
            # Enumerate the bounded Vietnam region at each supported level,
            # querying the spatial index offline rather than in user requests.
            for z in LEVELS:
                x0,y0,x1,y1=cell_range(REGION,z)
                if (x1-x0+1)*(y1-y0+1)>MAX_CELLS:
                    raise ValueError("grid budget exceeded")
                for x in range(x0,x1+1):
                    for y in range(y0,y1+1):
                        tile=tile_bounds(z,x,y)
                        features=[]
                        for idx in sorted(int(i) for i in tree.query(tile,predicate="intersects")):
                            props,family=rows[idx]
                            if z<minimum_zoom(props,family):
                                continue
                            for geom in parts(geometries[idx].intersection(tile),family):
                                if not geom.is_valid:
                                    raise ValueError("invalid derived geometry")
                                feature_props=dict(props)
                                if "Polygon" in family:
                                    feature_props["tile_clipped_fill"]=True
                                features.append({"type":"Feature","properties":feature_props,"geometry":mapping(geom)})
                        if not features:
                            continue
                        raw,compressed=encode_tile({"status":"PENDING_TILE_VISUAL_REVIEW","version":source_meta["version"]},z,x,y,features)
                        total+=len(compressed)
                        count+=1
                        if total>MAX_PACK_BYTES or count>MAX_CELLS:
                            raise ValueError("archive budget exceeded")
                        db.execute("INSERT INTO tiles VALUES (?,?,?,?,?,?)",(z,x,y,compressed,hashlib.sha256(raw).hexdigest(),len(raw)))
            if not count:
                raise ValueError("no tiles generated")
            db.commit()
        finally:
            db.close()
        if temp.stat().st_size>MAX_PACK_BYTES:
            raise ValueError("archive including index exceeds storage budget")
        os.replace(temp,output)
    finally:
        if temp.exists():
            temp.unlink()
    return {"tiles":count,"compressed_payload_bytes":total,"archive_bytes":output.stat().st_size,
            "archive_sha256":hashlib.sha256(output.read_bytes()).hexdigest(),"published":False,
            "status":"PENDING_TILE_VISUAL_REVIEW"}

def self_test():
    import unittest
    from build_reviewed_map_bundle import REQUIRED_REVIEWS
    class Test(unittest.TestCase):
        def setUp(self):
            self.tmp=tempfile.TemporaryDirectory()
            self.root=Path(self.tmp.name)
            # Artificial fixture within the supported coordinate extent.
            source={"type":"FeatureCollection","features":[{"type":"Feature","properties":{"code":"TEST"},"geometry":{"type":"Polygon","coordinates":[[[108,16],[108.2,16],[108.2,16.2],[108,16.2],[108,16]]]}}]}
            raw=json.dumps(source).encode()
            (self.root/"fixture.json").write_bytes(raw)
            self.manifest={"status":"APPROVED_FOR_PUBLICATION","version":"test-fixture","reviews":{k:{"status":"PASS","evidence":"synthetic","reviewer":"test-only"} for k in REQUIRED_REVIEWS},"layers":[{"id":"province","status":"APPROVED","file":"fixture.json","sha256":hashlib.sha256(raw).hexdigest(),"license":"fixture","attribution":"fixture"}]}
        def tearDown(self):
            self.tmp.cleanup()
        def test_pack(self):
            out=self.root/"pack.sqlite"
            result=write_pack(self.manifest,self.root,out)
            self.assertFalse(result["published"])
            self.assertGreater(result["tiles"],0)
            with sqlite3.connect(out) as db:
                rows=db.execute("SELECT body,sha256,raw_bytes FROM tiles").fetchall()
                for body,sha,size in rows:
                    raw=gzip.decompress(body)
                    self.assertEqual(len(raw),size)
                    self.assertEqual(hashlib.sha256(raw).hexdigest(),sha)
                    doc=json.loads(raw)
                    self.assertEqual(doc["hdvia"]["status"],"PENDING_TILE_VISUAL_REVIEW")
                    self.assertTrue(all(f["geometry"]["type"]=="LineString" for f in doc["features"]))
        def test_overview_administrative_labels(self):
            def point(name, kind, category, x):
                return {"type":"Feature","properties":{"name":name,"kind":kind,
                        "map_category":category},"geometry":{"type":"Point","coordinates":[x,16]}}
            features=[point("Fixture province","province","administrative_place",108),
                      point("Fixture archipelago","archipelago","administrative_place",108.2),
                      point("Fixture commune","commune","administrative_place",108.4),
                      point("Fixture tourist point","province","heritage",108.6)]
            raw=json.dumps({"type":"FeatureCollection","features":features}).encode()
            (self.root/"fixture.json").write_bytes(raw)
            self.manifest["layers"][0].update(id="place",sha256=hashlib.sha256(raw).hexdigest())
            out=self.root/"labels.sqlite"
            write_pack(self.manifest,self.root,out)
            with sqlite3.connect(out) as db:
                def names_at(z):
                    return {f["properties"]["name"] for (body,) in
                            db.execute("SELECT body FROM tiles WHERE z=?",(z,))
                            for f in json.loads(gzip.decompress(body))["features"]}
                self.assertEqual(names_at(5),{"Fixture province","Fixture archipelago"})
                self.assertEqual(names_at(8),{f["properties"]["name"] for f in features})
            self.assertEqual(minimum_zoom({"layer":"place","kind":"province",
                             "map_category":"administrative_place"},{"Polygon"}),8)
        def test_unapproved(self):
            self.manifest["status"]="PENDING"
            with self.assertRaises(ValueError):
                write_pack(self.manifest,self.root,self.root/"pack.sqlite")
        def test_zoom_grid(self):
            for z in LEVELS:
                x,y=project(108,16,z)
                tile=tile_bounds(z,int(x),int(y))
                from shapely.geometry import Point
                self.assertTrue(tile.covers(Point(108,16)))
        def test_budget(self):
            with self.assertRaises(ValueError):
                encode_tile({},5,1,1,[{"payload":"x"*(MAX_TILE_RAW+1)}])
    if not unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Test)).wasSuccessful():
        raise SystemExit(1)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--manifest",type=Path)
    parser.add_argument("--input-dir",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not all((args.manifest,args.input_dir,args.output)):
        parser.error("manifest, input-dir and output required")
    print(json.dumps(write_pack(json.loads(args.manifest.read_text(encoding="utf-8")),args.input_dir,args.output)))

if __name__=="__main__":
    main()
