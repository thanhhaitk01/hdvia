"""Acquire higher-detail Natural Earth physical/transport candidates.
No political boundary layers, no automatic approval, no production publication.
"""
import hashlib
import io
import json
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from html import escape
import shapefile
from shapely.geometry import shape, box, mapping

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"qa/map-physical-candidates"
REGION=(95,5,120,26)
CLIP=box(*REGION)
BASE="https://naturalearth.s3.amazonaws.com/"
LICENSE="https://www.naturalearthdata.com/about/terms-of-use/"
SOURCES=[
 ("coastline","10m_physical","ne_10m_coastline","LineString"),
 ("island","10m_physical","ne_10m_minor_islands","Polygon"),
 ("river","10m_physical","ne_10m_rivers_lake_centerlines","LineString"),
 ("lake","10m_physical","ne_10m_lakes","Polygon"),
 ("road","10m_cultural","ne_10m_roads","LineString"),
 ("rail","10m_cultural","ne_10m_railroads","LineString"),
 ("terrain","10m_physical","ne_10m_geography_regions_elevation_points","Point"),
]
LIMIT=32*1024*1024
TOTAL=128*1024*1024

def download(url,budget):
    with urlopen(Request(url,headers={"User-Agent":"HDVIA geographic review/1.0"}),timeout=40) as resp:
        if urlparse(resp.geturl()).hostname!="naturalearth.s3.amazonaws.com":
            raise ValueError("unexpected host")
        raw=resp.read(min(LIMIT,budget)+1)
    if len(raw)>min(LIMIT,budget):
        raise ValueError("download budget exceeded")
    return raw

def parts(g,family):
    if g.is_empty:return
    if g.geom_type==family:
        yield g
    elif g.geom_type in ("MultiPoint","MultiPolygon","MultiLineString","GeometryCollection"):
        for child in g.geoms:
            yield from parts(child,family)

def read_layer(raw,layer,family):
    features=[]
    invalid=0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if n.lower().endswith(".shp")]
        if len(names)!=1:raise ValueError("expected one shapefile")
        stem=names[0][:-4]
        needed=[stem+x for x in (".shp",".shx",".dbf")]
        if sum(z.getinfo(n).file_size for n in needed)>128*1024*1024:
            raise ValueError("uncompressed data exceeds budget")
        with shapefile.Reader(shp=io.BytesIO(z.read(needed[0])),shx=io.BytesIO(z.read(needed[1])),dbf=io.BytesIO(z.read(needed[2])),encodingErrors="replace") as reader:
            for sr in reader.iterShapeRecords():
                shp=sr.shape
                bbox=getattr(shp,"bbox",None)
                if bbox and not (bbox[0]<=120 and bbox[2]>=95 and bbox[1]<=26 and bbox[3]>=5):
                    continue
                try:
                    geom=shape(shp.__geo_interface__)
                    if not geom.intersects(CLIP):continue
                    if not geom.is_valid:
                        invalid+=1
                        continue
                    for g in parts(geom.intersection(CLIP),family):
                        if not g.is_valid:
                            invalid+=1
                            continue
                        # No political identifiers or names copied.
                        features.append({"type":"Feature","properties":{"layer":layer},"geometry":mapping(g)})
                except Exception:
                    invalid+=1
    return features,invalid

def preview(features,path):
    w,h=900,820
    def xy(p):
        return (25+(p[0]-95)*34,40+(26-p[1])*34)
    def line(coords):
        return " ".join(f"{x:.1f},{y:.1f}" for x,y in map(xy,coords))
    styles={"coastline":"#abcdd5","island":"#9cbab8","river":"#57b5e6","lake":"#57b5e6","road":"#d5bc80","rail":"#bdb0cf","terrain":"#8bd1a2"}
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#082638"/>',
         '<text x="25" y="24" fill="white" font-size="16">HDVIA Maps – dữ liệu địa lý ứng viên / CHƯA NGHIỆM THU</text>']
    for f in features:
        layer=f["properties"]["layer"];g=f["geometry"];c=styles[layer]
        if g["type"]=="LineString":
            out.append(f'<polyline points="{line(g["coordinates"])}" fill="none" stroke="{c}" stroke-width="{1.4 if layer=="coastline" else .65}"/>')
        elif g["type"]=="Polygon":
            out.append(f'<polygon points="{line(g["coordinates"][0])}" fill="{c}" fill-opacity=".28" stroke="{c}" stroke-width=".5"/>')
        elif g["type"]=="Point":
            x,y=xy(g["coordinates"]);out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="1.7" fill="{c}"/>')
    out+=['<text x="25" y="778" fill="#c0d4dd" font-size="13">Natural Earth 1:10 triệu · Tổng quát hóa · Không phải bản đồ địa giới hoặc chỉ đường.</text>',
          '<text x="25" y="798" fill="#c0d4dd" font-size="12">Không thể hiện chủ quyền; cần kiểm duyệt địa lý, biển đảo và độ đầy đủ trước khi công bố.</text></svg>']
    path.write_text("".join(out),encoding="utf-8")

def preflight_tile_budget(features, candidate_db=None):
    """Estimate exact candidate tile payloads without making an approved pack.

    Reuse production clipping, zoom levels and byte limits. Output metrics
    only; this check is not geographic, rights, sovereignty or visual review.
    """
    import gzip
    import sqlite3
    from collections import Counter
    from shapely.strtree import STRtree
    import build_reviewed_map_tiles as tiles

    geometries = [shape(f["geometry"]) for f in features]
    tree = STRtree(geometries)
    summary = {"status": "CANDIDATE_ONLY", "public_display": False,
               "raw_limit_bytes": tiles.MAX_TILE_RAW,
               "compressed_limit_bytes": tiles.MAX_TILE_COMPRESSED,
               "archive_limit_bytes": tiles.MAX_PACK_BYTES,
               "levels": [], "total_compressed_payload_bytes": 0}
    meta = {"status": "PENDING_TILE_VISUAL_REVIEW", "version": "physical-v2-candidate"}
    # The review database is intentionally NOT a production tile pack. The
    # runtime cannot admit this format, even if copied to its release path.
    if candidate_db is not None:
        if candidate_db.exists():
            raise ValueError("candidate database already exists")
        with sqlite3.connect(candidate_db) as db:
            db.executescript("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL); "
                             "CREATE TABLE tiles (z INTEGER NOT NULL,x INTEGER NOT NULL,y INTEGER NOT NULL,"
                             "body BLOB NOT NULL,sha256 TEXT NOT NULL,raw_bytes INTEGER NOT NULL,"
                             "PRIMARY KEY(z,x,y)) WITHOUT ROWID;")
            db.execute("INSERT INTO metadata VALUES (?,?)",
                       ("format", json.dumps("HDVIA_CANDIDATE_TILE_QA_ONLY")))
    for z in tiles.LEVELS:
        x0, y0, x1, y1 = tiles.cell_range(REGION, z)
        if (x1-x0+1)*(y1-y0+1) > tiles.MAX_CELLS:
            raise ValueError("candidate preflight grid exceeds budget")
        row = {"zoom": z, "nonempty_tiles": 0, "max_raw_bytes": 0,
               "max_compressed_bytes": 0, "over_budget_tiles": 0,
               "compressed_payload_bytes": 0, "largest_raw_tile_layers": {}}
        pending = []
        for x in range(x0, x1+1):
            for y in range(y0, y1+1):
                cell = tiles.tile_bounds(z, x, y)
                selected = []
                for idx in sorted(int(i) for i in tree.query(cell, predicate="intersects")):
                    layer = features[idx]["properties"]["layer"]
                    if z < tiles.MIN_Z.get(layer, 0):
                        continue
                    original = geometries[idx]
                    family = {"LineString"} if original.geom_type == "LineString" else (
                        {"Polygon"} if original.geom_type == "Polygon" else {"Point"})
                    for geom in tiles.parts(original.intersection(cell), family):
                        if not geom.is_valid:
                            raise ValueError("invalid clipped candidate geometry")
                        props = {"layer": layer}
                        if family == {"Polygon"}:
                            props["tile_clipped_fill"] = True
                        selected.append({"type": "Feature", "properties": props,
                                         "geometry": mapping(geom)})
                if not selected:
                    continue
                raw = json.dumps({"type": "FeatureCollection", "hdvia": meta,
                                  "tile": [z,x,y], "features": selected},
                                 ensure_ascii=False, separators=(",",":"),
                                 allow_nan=False).encode()
                compressed = gzip.compress(raw, compresslevel=6, mtime=0)
                size, zipped = len(raw), len(compressed)
                if candidate_db is not None:
                    # Accumulate one zoom level per transaction below.
                    pending.append((z,x,y,compressed,hashlib.sha256(raw).hexdigest(),size))
                row["nonempty_tiles"] += 1
                row["compressed_payload_bytes"] += zipped
                if size > row["max_raw_bytes"]:
                    row["max_raw_bytes"] = size
                    row["largest_raw_tile_layers"] = dict(Counter(
                        f["properties"]["layer"] for f in selected))
                row["max_compressed_bytes"] = max(row["max_compressed_bytes"], zipped)
                if size > tiles.MAX_TILE_RAW or zipped > tiles.MAX_TILE_COMPRESSED:
                    row["over_budget_tiles"] += 1
        if candidate_db is not None:
            with sqlite3.connect(candidate_db) as db:
                db.executemany("INSERT INTO tiles VALUES (?,?,?,?,?,?)", pending)
        summary["levels"].append(row)
        summary["total_compressed_payload_bytes"] += row["compressed_payload_bytes"]
    summary["individual_tile_budget_pass"] = bool(features) and all(
        not row["over_budget_tiles"] for row in summary["levels"])
    summary["compressed_payload_budget_pass"] = (
        summary["total_compressed_payload_bytes"] <= tiles.MAX_PACK_BYTES)
    if candidate_db is not None:
        with sqlite3.connect(candidate_db) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            count = db.execute("SELECT count(*) FROM tiles").fetchone()[0]
        expected = sum(row["nonempty_tiles"] for row in summary["levels"])
        summary["candidate_archive"] = {
            "format": "HDVIA_CANDIDATE_TILE_QA_ONLY", "tiles": count,
            "bytes": candidate_db.stat().st_size,
            "sha256": hashlib.sha256(candidate_db.read_bytes()).hexdigest(),
            "integrity": integrity, "public_display": False,
            "budget_pass": integrity == "ok" and count == expected
                           and candidate_db.stat().st_size <= tiles.MAX_PACK_BYTES}
    summary["limitations"] = ("Multi-tile viewport size, other layers, "
                              "actual release metadata and device rendering require separate tests.")
    return summary

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    features=[];report={"status":"PENDING_GEOGRAPHIC_AND_SOVEREIGNTY_REVIEW","public_display":False,"source":"Natural Earth","license":"Public Domain","license_url":LICENSE,"coverage":REGION,"scale":"1:10000000","layers":[]}
    total=0
    for layer,category,name,family in SOURCES:
        url=BASE+category+"/"+name+".zip"
        row={"layer":layer,"url":url}
        try:
            raw=download(url,TOTAL-total);total+=len(raw)
            selected,invalid=read_layer(raw,layer,family)
            row.update(sha256=hashlib.sha256(raw).hexdigest(),source_bytes=len(raw),features=len(selected),invalid_or_skipped=invalid)
            if not selected:row["error"]="no features found"
            features.extend(selected)
        except Exception as exc:
            row["error"]=str(exc)[:300]
        report["layers"].append(row)
        print(json.dumps(row,ensure_ascii=False),flush=True)
    report["features"]=len(features)
    (OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    (OUT/"physical-v2.candidate.geojson").write_text(json.dumps({"type":"FeatureCollection","hdvia":report,"features":features},ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    if features:
        preview(features, OUT/"preview-unreviewed.svg")
        budget = preflight_tile_budget(features, OUT/"candidate-tiles.sqlite")
        (OUT/"tile-budget-preflight.json").write_text(
            json.dumps(budget, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"tile_budget_preflight": budget}, ensure_ascii=False), flush=True)
        if (not budget["individual_tile_budget_pass"] or not budget["compressed_payload_budget_pass"]
                or not budget["candidate_archive"]["budget_pass"]):
            raise SystemExit(1)
    if any(r.get("error") or r.get("invalid_or_skipped") for r in report["layers"]):
        raise SystemExit(1)

if __name__=="__main__":main()
