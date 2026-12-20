"""Offline route/administrative polygon prototype. Never use unreviewed candidates in production."""
from math import isfinite
from shapely.geometry import LineString, Point, shape, box
from shapely.strtree import STRtree
from shapely.errors import GEOSException
from itertools import islice

MAX_FEATURES=10000
MAX_INTERSECTIONS=200000
MAX_SEGMENT_CANDIDATES=256
MAX_INTERVALS=20000

def _coordinate(value):
    if not isinstance(value, (tuple, list)) or len(value) < 2:
        raise ValueError("invalid coordinate")
    x, y = value[:2]
    if any(isinstance(n, bool) or not isinstance(n, (int,float)) or not isfinite(n) for n in (x,y)):
        raise ValueError("invalid coordinate")
    if not (-180 <= x <= 180 and -85 <= y <= 85):
        raise ValueError("outside supported coordinate extent")
    return x,y

def _line_parts(geometry):
    if geometry.geom_type == "LineString":
        if geometry.length > 0:
            yield geometry
    elif geometry.geom_type in ("MultiLineString", "GeometryCollection"):
        for part in geometry.geoms:
            yield from _line_parts(part)

class CandidateRouteIndex:
    """Research only. STRtree keeps work local to intersected polygons."""
    def __init__(self, features):
        self.rows = []
        self.geometries = []
        seen = set()
        for feature in islice(features, MAX_FEATURES+1):
            if len(self.rows)>=MAX_FEATURES:
                raise ValueError("feature budget exceeded")
            props = feature["properties"]
            code = props.get("code")
            name = props.get("name")
            if (not isinstance(code,str) or not code.strip() or code in seen
                    or not isinstance(name,str) or not name.strip()):
                raise ValueError("missing or duplicate administrative code")
            geometry = shape(feature["geometry"])
            if geometry.geom_type not in ("Polygon","MultiPolygon") or not geometry.is_valid or geometry.is_empty:
                raise ValueError("invalid administrative geometry")
            seen.add(code)
            self.rows.append({"code": code, "name": name})
            self.geometries.append(geometry)
        self.tree = STRtree(self.geometries)

    def trace(self, route):
        if route.get("type") != "LineString":
            raise ValueError("expected LineString")
        raw = route.get("coordinates")
        if not isinstance(raw,(list,tuple)) or not 2 <= len(raw) <= 20000:
            raise ValueError("route outside supported size")
        coordinates = [_coordinate(p) for p in raw]
        if any(abs(a[0]-b[0]) > 180 for a,b in zip(coordinates,coordinates[1:])):
            raise ValueError("antimeridian crossing unsupported")
        intervals = []
        work = 0
        # Segment order preserves retracing and loop order. A midpoint of a
        # partition must be inside exactly one polygon to claim a crossing.
        for segment_number, (a,b) in enumerate(zip(coordinates,coordinates[1:])):
            if a == b:
                continue
            segment = LineString([a,b])
            cuts = {0.0, 1.0}
            candidates = []
            hits=self.tree.query(segment, predicate="intersects")
            work+=len(hits)
            if len(hits)>MAX_SEGMENT_CANDIDATES or work>MAX_INTERSECTIONS:
                raise ValueError("intersection budget exceeded")
            for idx in hits:
                idx = int(idx)
                poly = self.geometries[idx]
                for line in _line_parts(segment.intersection(poly)):
                    lo = segment.project(Point(line.coords[0]), normalized=True)
                    hi = segment.project(Point(line.coords[-1]), normalized=True)
                    lo,hi = sorted((lo,hi))
                    if hi-lo > 1e-12:
                        cuts.update((lo,hi))
                        candidates.append((lo,hi,idx))
                        if len(candidates)>MAX_SEGMENT_CANDIDATES:
                            raise ValueError("partition budget exceeded")
            cuts = sorted(cuts)
            work+=len(cuts)*max(1,len(candidates))
            if work>MAX_INTERSECTIONS:
                raise ValueError("partition budget exceeded")
            for lo,hi in zip(cuts,cuts[1:]):
                if hi-lo <= 1e-12:
                    continue
                mid = (lo+hi)/2
                point = segment.interpolate(mid, normalized=True)
                covered = sorted({idx for start,end,idx in candidates if start <= mid <= end})
                interior = [idx for idx in covered if self.geometries[idx].contains(point)]
                if len(covered)==1 and len(interior)==1:
                    idx = interior[0]
                    item = {"status":"CANDIDATE_CROSSING", **self.rows[idx]}
                elif covered:
                    item = {"status":"BOUNDARY_OR_OVERLAP", "candidate_codes":[self.rows[idx]["code"] for idx in covered]}
                else:
                    item = {"status":"UNCOVERED"}
                signature = tuple(sorted((k,tuple(v) if isinstance(v,list) else v) for k,v in item.items()))
                if intervals and intervals[-1]["_key"]==signature:
                    intervals[-1]["end"]=[segment_number,hi]
                else:
                    if len(intervals)>=MAX_INTERVALS:
                        raise ValueError("interval budget exceeded")
                    intervals.append({**item, "start":[segment_number,lo], "end":[segment_number,hi], "_key":signature})
        for row in intervals:
            row.pop("_key")
        return {"status":"RESEARCH_ONLY", "public_display":False, "intervals":intervals,
                "complete_coverage":bool(intervals) and all(r["status"]=="CANDIDATE_CROSSING" for r in intervals)}

def trace_reviewed_route(root, expected_sha, route, *, level, origin, destination,
                         expected_crossings=None):
    """Offline spatial-review handoff; approved display is not claim approval.

    Require a checksum-pinned local release, exact route endpoints and a
    single administrative layer. Preserve loops, gaps and overlaps. When
    reviewing a proposed sidecar, compare its ordered codes to the trace.
    This receipt never permits publication, source access or knowledge writes.
    """
    import json
    from map_release import read_reviewed_bundle, route_geometry_sha256
    from geo_temporal_intelligence import geometry_matches_endpoints
    held={"status":"HOLD_SPATIAL_REVIEW","intervals":[],"complete_coverage":False,
          "public_display":False,"publication_authorized":False,
          "knowledge_write_authorized":False}
    if (level not in {"province","commune"} or not isinstance(route,dict)
            or not isinstance(origin,dict) or not isinstance(destination,dict)):
        return held
    if route.get("type")!="LineString" or not geometry_matches_endpoints(route,origin,destination):
        return held
    raw=read_reviewed_bundle(root,expected_sha)
    if raw is None:
        return held
    try:
        doc=json.loads(raw)
        features=[f for f in doc["features"] if f.get("properties",{}).get("layer")==level]
        if not features:
            return held
        traced=CandidateRouteIndex(features).trace(route)
        route_sha=route_geometry_sha256(route)
        # Recheck withdrawal before returning any candidate identities.
        if read_reviewed_bundle(root,expected_sha)!=raw:
            return held
        result={**held,**traced,"release_sha256":expected_sha,"route_sha256":route_sha,
                "admin_level":level,
                "status":"REVIEW_REQUIRED" if traced["complete_coverage"] else "HOLD_INCOMPLETE_COVERAGE"}
        if expected_crossings is not None:
            actual=[row.get("code") for row in traced["intervals"]]
            result["crossings_match"]=(traced["complete_coverage"] and actual == expected_crossings)
            if traced["complete_coverage"] and not result["crossings_match"]:
                result["status"]="HOLD_CROSSING_MISMATCH"
        return result
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,GEOSException):
        return held


def self_test():
    import unittest
    from shapely.geometry import mapping
    def f(code, geom):
        return {"properties":{"code":code,"name":code},"geometry":mapping(geom)}
    def route(*coords):
        return {"type":"LineString","coordinates":coords}
    class Test(unittest.TestCase):
        def setUp(self):
            self.index=CandidateRouteIndex([f("A",box(0,0,1,1)),f("B",box(1,0,2,1))])
        def test_order(self):
            result=self.index.trace(route((.2,.5),(1.8,.5)))
            self.assertEqual([x.get("code") for x in result["intervals"]],["A","B"])
            self.assertTrue(result["complete_coverage"])
            self.assertFalse(result["public_display"])
        def test_return(self):
            result=self.index.trace(route((.2,.5),(1.8,.5),(.2,.5)))
            self.assertEqual([x.get("code") for x in result["intervals"]],["A","B","A"])
        def test_gap(self):
            result=self.index.trace(route((-.2,.5),(2.2,.5)))
            self.assertEqual([x["status"] for x in result["intervals"]],["UNCOVERED","CANDIDATE_CROSSING","CANDIDATE_CROSSING","UNCOVERED"])
            self.assertFalse(result["complete_coverage"])
        def test_boundary(self):
            result=self.index.trace(route((1,.2),(1,.8)))
            self.assertEqual(result["intervals"][0]["status"],"BOUNDARY_OR_OVERLAP")
        def test_touch_only(self):
            result=self.index.trace(route((-.5,-.5),(0,0),(-.5,.5)))
            self.assertEqual([x["status"] for x in result["intervals"]],["UNCOVERED"])
        def test_overlap(self):
            index=CandidateRouteIndex([f("A",box(0,0,1.5,1)),f("B",box(1,0,2,1))])
            self.assertIn("BOUNDARY_OR_OVERLAP",[x["status"] for x in index.trace(route((.2,.5),(1.8,.5)))["intervals"]])
        def test_bad_coordinates(self):
            with self.assertRaises(ValueError):
                self.index.trace(route((.2,.5),(float("nan"),.5)))
        def test_duplicate(self):
            with self.assertRaises(ValueError):
                CandidateRouteIndex([f("A",box(0,0,1,1)),f("A",box(1,0,2,1))])
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Test)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)

if __name__=="__main__":
    self_test()
