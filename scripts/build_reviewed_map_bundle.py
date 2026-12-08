"""Compile reviewed geographic layers into a small, deterministic local bundle.
No network calls; no candidate is automatically approved or published.
Run only with a separately reviewed manifest and source directory.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from shapely.geometry import shape, mapping

REQUIRED_REVIEWS = ("license_review", "geographic_review", "vietnam_sovereignty_review", "desktop_mobile_review")
MAX_INPUT = 128 * 1024 * 1024
MAX_BUNDLE = 2 * 1024 * 1024
ALLOWED_LAYERS = {"border", "coastline", "river", "lake", "province", "commune", "road", "rail", "terrain", "island", "place"}
ALLOWED_PLACE_CATEGORIES = {"natural_attraction","heritage","historical_site","religious_site","museum","cultural_site","traditional_village","scenic_viewpoint","public_landmark","tourism_attraction","administrative_place","transport_infrastructure"}
ALLOWED_GEOMETRIES = {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}

def digest(data):
    return hashlib.sha256(data).hexdigest()

def local_path(root, name):
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        raise ValueError("relative local paths only")
    resolved = (root / name).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("path outside input directory")
    return resolved

def compile_bundle(manifest, root, *, max_bytes=MAX_BUNDLE):
    if type(max_bytes) is not int or not 0 < max_bytes <= MAX_INPUT:
        raise ValueError("invalid compilation budget")
    if manifest.get("status") != "APPROVED_FOR_PUBLICATION":
        raise ValueError("manifest has not been approved")
    for gate in REQUIRED_REVIEWS:
        review = manifest.get("reviews", {}).get(gate, {})
        if review.get("status") != "PASS" or not review.get("evidence") or not review.get("reviewer"):
            raise ValueError("missing independent review: " + gate)
    version = manifest.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("missing version")
    layers = manifest.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError("no approved layers")
    features, attribution, seen = [], [], set()
    total_input=0
    for layer in layers:
        layer_id = layer["id"]
        if layer_id in seen or layer_id not in ALLOWED_LAYERS:
            raise ValueError("unsupported or repeated layer")
        seen.add(layer_id)
        if layer.get("status") != "APPROVED" or not layer.get("license") or not layer.get("attribution"):
            raise ValueError("unapproved layer or missing rights metadata")
        source = local_path(root, layer["file"])
        total_input += source.stat().st_size
        if total_input > MAX_INPUT:
            raise ValueError("aggregate input exceeds byte budget")
        blob = source.read_bytes()
        if digest(blob) != layer.get("sha256"):
            raise ValueError("checksum mismatch")
        data = json.loads(blob)
        if data.get("type") != "FeatureCollection" or not isinstance(data.get("features"), list):
            raise ValueError("invalid collection")
        for f in data["features"]:
            geo = f.get("geometry") or {}
            if geo.get("type") not in ALLOWED_GEOMETRIES:
                raise ValueError("unsupported geometry")
            geom = shape(geo)
            if not geom.is_valid or geom.is_empty or not all(math.isfinite(n) for n in geom.bounds):
                raise ValueError("invalid source geometry")
            x0,y0,x1,y1 = geom.bounds
            if not (-180<=x0<=x1<=180 and -85<=y0<=y1<=85):
                raise ValueError("out-of-range geometry")
            props = f.get("properties") or {}
            clean = {"layer": layer_id}
            if layer_id == "place":
                category = props.get("map_category")
                if not isinstance(category,str) or category not in ALLOWED_PLACE_CATEGORIES:
                    raise ValueError("place category missing or outside tourism map scope")
                if props.get("partner_id") or props.get("business_id") or props.get("is_partner") or props.get("is_business"):
                    raise ValueError("partner/business records belong in directory only")
                clean["map_category"] = category
                # Derived label anchors are not factual destination positions.
                # Preserve this distinction through all approved pack formats.
                if props.get("coordinate_scope") == "cartographic_label_anchor_only":
                    if (category != "administrative_place" or geom.geom_type != "Point"
                            or props.get("kind") not in ("province", "commune", "archipelago")
                            or not isinstance(props.get("code"), str) or not props["code"].strip()
                            or not isinstance(props.get("name"), str) or not props["name"].strip()):
                        raise ValueError("invalid cartographic label anchor")
                    clean["coordinate_scope"] = "cartographic_label_anchor_only"
            for field in ("code","name","kind"):
                if isinstance(props.get(field), str):
                    clean[field] = props[field][:200]
            features.append({"type":"Feature","properties":clean,"geometry":mapping(geom)})
        credit={"layer":layer_id,"license":layer["license"],"credit":layer["attribution"],"sha256":layer["sha256"]}
        # Preserve reviewed source links and adaptation disclosures in every
        # release format; never accept executable or ambiguous URL schemes.
        from urllib.parse import urlsplit
        for key in ("source_url","license_url"):
            if key in layer:
                value=layer[key]
                if not isinstance(value,str) or any(c.isspace() for c in value):
                    raise ValueError("invalid attribution URL")
                parsed=urlsplit(value)
                if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ValueError("attribution URL must be a public HTTPS link")
                credit[key]=value
        if "modification_note" in layer:
            note=layer["modification_note"]
            if not isinstance(note,str) or not note.strip() or len(note)>1000:
                raise ValueError("invalid adaptation disclosure")
            credit["modification_note"]=note
        attribution.append(credit)
    output = {"type":"FeatureCollection","hdvia":{"version":version,"status":"APPROVED_FOR_PUBLICATION","attribution":attribution},"features":features}
    payload = json.dumps(output, ensure_ascii=False, separators=(",",":"), allow_nan=False).encode("utf-8")
    if len(payload) > max_bytes:
        raise ValueError("bundle exceeds compilation budget; never silently truncate")
    return payload

def self_test():
    import tempfile
    import unittest
    from copy import deepcopy
    class Test(unittest.TestCase):
        def setUp(self):
            self.tmp=tempfile.TemporaryDirectory()
            self.root=Path(self.tmp.name)
            data={"type":"FeatureCollection","features":[{"type":"Feature","properties":{"name":"Fixture","untrusted":"hidden"},"geometry":{"type":"LineString","coordinates":[[107,16],[108,17]]}}]}
            blob=json.dumps(data).encode()
            (self.root/"fixture.json").write_bytes(blob)
            self.manifest={"status":"APPROVED_FOR_PUBLICATION","version":"test","reviews":{k:{"status":"PASS","evidence":"synthetic fixture","reviewer":"test-only"} for k in REQUIRED_REVIEWS},"layers":[{"id":"river","status":"APPROVED","file":"fixture.json","sha256":digest(blob),"license":"fixture","attribution":"fixture"}]}
        def tearDown(self):
            self.tmp.cleanup()
        def test_build(self):
            output=json.loads(compile_bundle(self.manifest,self.root))
            self.assertEqual(output["features"][0]["properties"],{"layer":"river","name":"Fixture"})
        def test_place_scope(self):
            self.manifest["layers"][0]["id"]="place"
            for category,partner,allowed in (("hotel",False,False),("restaurant",False,False),("shopping",False,False),(None,False,False),("heritage",True,False),("heritage",False,True)):
                data={"type":"FeatureCollection","features":[{"type":"Feature","properties":{"name":"Fixture","map_category":category,"is_partner":partner},"geometry":{"type":"Point","coordinates":[108,16]}}]}
                blob=json.dumps(data).encode()
                (self.root/"fixture.json").write_bytes(blob)
                self.manifest["layers"][0]["sha256"]=digest(blob)
                if allowed:
                    result=json.loads(compile_bundle(self.manifest,self.root))
                    self.assertEqual(result["features"][0]["properties"]["map_category"],"heritage")
                else:
                    with self.assertRaises(ValueError): compile_bundle(self.manifest,self.root)
        def test_cartographic_label_scope(self):
            self.manifest["layers"][0]["id"]="place"
            props={"name":"Fixture province","code":"TEST","kind":"province",
                   "map_category":"administrative_place",
                   "coordinate_scope":"cartographic_label_anchor_only"}
            def write(category):
                props["map_category"]=category
                data={"type":"FeatureCollection","features":[{"type":"Feature",
                      "properties":props,"geometry":{"type":"Point","coordinates":[108,16]}}]}
                blob=json.dumps(data).encode()
                (self.root/"fixture.json").write_bytes(blob)
                self.manifest["layers"][0]["sha256"]=digest(blob)
            write("administrative_place")
            result=json.loads(compile_bundle(self.manifest,self.root))
            self.assertEqual(result["features"][0]["properties"]["coordinate_scope"],
                             "cartographic_label_anchor_only")
            write("heritage")
            with self.assertRaises(ValueError):
                compile_bundle(self.manifest,self.root)
        def test_attribution_links_and_adaptation(self):
            layer=self.manifest["layers"][0]
            layer.update(source_url="https://example.org/source",license_url="https://creativecommons.org/licenses/by/3.0/igo/",modification_note="Adapted for cartographic display")
            credit=json.loads(compile_bundle(self.manifest,self.root))["hdvia"]["attribution"][0]
            for key in ("source_url","license_url","modification_note"):
                self.assertEqual(credit[key],layer[key])
            for bad in ("javascript:alert(1)","http://example.org","https://user:password@example.org","https://example.org/ bad"):
                layer["source_url"]=bad
                with self.assertRaises(ValueError): compile_bundle(self.manifest,self.root)
        def test_candidate_denied(self):
            self.manifest["status"]="PENDING_VISUAL_REVIEW"
            with self.assertRaises(ValueError): compile_bundle(self.manifest,self.root)
        def test_review_required(self):
            del self.manifest["reviews"]["vietnam_sovereignty_review"]
            with self.assertRaises(ValueError): compile_bundle(self.manifest,self.root)
        def test_checksum(self):
            self.manifest["layers"][0]["sha256"]="bad"
            with self.assertRaises(ValueError): compile_bundle(self.manifest,self.root)
        def test_path_escape(self):
            self.manifest["layers"][0]["file"]="../fixture.json"
            with self.assertRaises(ValueError): compile_bundle(self.manifest,self.root)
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
    blob=compile_bundle(json.loads(args.manifest.read_text(encoding="utf-8")),args.input_dir)
    # Build artifact only; this command does not deploy to a public path.
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(blob)
    print(json.dumps({"bytes":len(blob),"sha256":digest(blob),"published":False}))

if __name__=="__main__":
    main()
