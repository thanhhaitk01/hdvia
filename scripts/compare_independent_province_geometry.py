"""Compare independent provincial geometry to candidate island communes. Research only."""
import io,json,hashlib,zipfile
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"qa/map-independent-review"
HDX="https://data.humdata.org/dataset/3cb544a9-9d04-4f54-94e2-93230efd8ceb/resource/048a6012-a8c2-4fa9-be87-cb6c01e9afbf/download/vnm_admin_boundaries.geojson.zip"
MAX=64*1024*1024
AREA=Transformer.from_crs("EPSG:4326","EPSG:6933",always_xy=True).transform
CASES={"21607":"52","30781":"91","30811":"91","20333":"48","22736":"56"}
def fetch(url):
    with urlopen(Request(url,headers={"User-Agent":"HDVIA geographic review/1.0"}),timeout=45) as r:
        host=urlparse(r.geturl()).hostname or ""
        if not (host=="data.humdata.org" or host=="tinhthanhpho.com" or host=="www.tinhthanhpho.com"):
            raise ValueError("unreviewed redirect host: "+host)
        raw=r.read(MAX+1)
    if len(raw)>MAX:raise ValueError("download limit")
    return raw
def norm(s):
    import unicodedata
    s=unicodedata.normalize("NFC",str(s or "")).casefold().strip()
    for p in ("tỉnh ","thành phố "):
        if s.startswith(p):s=s[len(p):]
    return s
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    report={"status":"REVIEW_ONLY","public_display":False,"source":HDX,"license_reference":"https://dt.gov.vn/about","license_note":"CC BY-IGO reported by national culture data portal; primary HDX terms still to be verified","cases":[]}
    try:
        raw=fetch(HDX)
        report["sha256"]=hashlib.sha256(raw).hexdigest()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names=[n for n in z.namelist() if n.lower().endswith((".geojson",".json")) and z.getinfo(n).file_size<=128*1024*1024]
            collections=[]
            for name in names:
                doc=json.loads(z.read(name))
                if doc.get("type")=="FeatureCollection" and len(doc.get("features",[]))==34:
                    collections.append((name,doc))
            if len(collections)!=1:raise ValueError("cannot identify unique 34-feature provincial collection")
            name,doc=collections[0]
        report["collection"]=name
        report["property_fields"]=sorted({k for f in doc["features"] for k in f["properties"]})
        index=json.loads((ROOT/"data/maps/admin-index-v1.candidate.json").read_text())
        provinces={p["code"]:p["name"] for p in index["provinces"]}
        mapped={}
        for f in doc["features"]:
            candidates={norm(v) for v in f["properties"].values() if isinstance(v,str)}
            matches=[c for c,n in provinces.items() if norm(n) in candidates]
            if len(matches)==1 and matches[0] not in mapped:
                g=shape(f["geometry"])
                if g.is_valid and not g.is_empty:mapped[matches[0]]=g
        report["matched_provinces"]=len(mapped)
        report["unmatched_codes"]=sorted(set(provinces)-set(mapped))
        report["source_bounds"]=[min(g.bounds[0] for g in mapped.values()),min(g.bounds[1] for g in mapped.values()),max(g.bounds[2] for g in mapped.values()),max(g.bounds[3] for g in mapped.values())] if mapped else None
        for code,parent in CASES.items():
            row={"code":code,"province_code":parent}
            try:
                if parent not in mapped:raise ValueError("parent not matched")
                wards=json.loads(fetch("https://tinhthanhpho.com/data/wards-"+parent+".geojson"))
                fs=[f for f in wards["features"] if str(f["properties"].get("code")).zfill(5)==code]
                if len(fs)!=1:raise ValueError("ward not uniquely identified")
                g=shape(fs[0]["geometry"])
                if not g.is_valid or g.is_empty:raise ValueError("ward invalid")
                a,b=transform(AREA,g),transform(AREA,mapped[parent])
                row["outside_parent_ratio"]=a.difference(b).area/a.area
                row["name"]=fs[0]["properties"].get("name")
                row["note"]="Diagnostic only; not legal boundary evidence"
            except Exception as exc:row["error"]=str(exc)[:300]
            report["cases"].append(row)
        # Preserve reference metadata only; no geometry goes into public paths.
    except Exception as exc:report["error"]=str(exc)[:400]
    (OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False),flush=True)
    if report.get("error") or report.get("matched_provinces")!=34 or any(r.get("error") for r in report["cases"]):raise SystemExit(1)
if __name__=="__main__":main()
