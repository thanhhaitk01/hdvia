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
    if features:preview(features,OUT/"preview-unreviewed.svg")
    if any(r.get("error") or r.get("invalid_or_skipped") for r in report["layers"]):
        raise SystemExit(1)

if __name__=="__main__":main()
