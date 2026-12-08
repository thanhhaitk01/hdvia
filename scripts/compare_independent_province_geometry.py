"""Compare independent provincial geometry to candidate island communes. Research only."""
import io,json,hashlib,zipfile
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"qa/map-independent-review"
HDX="https://data.humdata.org/dataset/3cb544a9-9d04-4f54-94e2-93230efd8ceb/resource/048a6012-a8c2-4fa9-be87-cb6c01e9afbf/download/vnm_admin_boundaries.geojson.zip"
MAX=256*1024*1024
MAX_MEMBER=256*1024*1024
AREA=Transformer.from_crs("EPSG:4326","EPSG:6933",always_xy=True).transform
CASES={"21607":"52","30781":"91","30811":"91","20333":"48","22736":"56"}
def fetch(url):
    origin=urlparse(url)
    allowed={"data.humdata.org","s3.us-east-1.amazonaws.com"} if origin.hostname=="data.humdata.org" else {"tinhthanhpho.com","www.tinhthanhpho.com"}
    def check(target):
        u=urlparse(target)
        if u.scheme!="https" or u.hostname not in allowed or u.username or u.password or u.port not in (None,443):
            raise ValueError("unreviewed download host: "+str(u.hostname))
    class ReviewedRedirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            check(newurl)
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    check(url)
    limit=MAX if origin.hostname=="data.humdata.org" and "/download/" in origin.path else 64*1024*1024
    with build_opener(ReviewedRedirect()).open(Request(url,headers={"User-Agent":"HDVIA geographic review/1.0"}),timeout=45) as r:
        check(r.geturl())
        size=r.headers.get("Content-Length")
        if size and int(size)>limit:raise ValueError("declared download size exceeds budget: "+size)
        raw=r.read(limit+1)
    if len(raw)>limit:raise ValueError("download limit: "+str(limit))
    return raw
def norm(s):
    import unicodedata
    s=unicodedata.normalize("NFC",str(s or "")).casefold().strip()
    for p in ("tỉnh ","thành phố "):
        if s.startswith(p):s=s[len(p):]
    return s
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    report={"status":"REVIEW_ONLY","public_display":False,"source":HDX,"license_reference":"https://dt.gov.vn/about","license_note":"CC BY-IGO identified by the HDX catalog; review attribution and dataset-specific notices before publication","cases":[]}
    try:
        attempts=[]
        urls=[]
        # Resolve current resource URLs from the publisher's catalog first.
        for endpoint in ("https://data.humdata.org/api/3/action/package_show?id=cod-ab-vnm",
                         "https://data.humdata.org/api/3/action/package_show?id=3cb544a9-9d04-4f54-94e2-93230efd8ceb"):
            try:
                meta=json.loads(fetch(endpoint))
                dataset=meta["result"]
                if dataset.get("name")!="cod-ab-vnm":raise ValueError("wrong dataset")
                report["catalog_license"]={k:dataset.get(k) for k in ("license_id","license_title","license_url")}
                for res in dataset.get("resources",[]):
                    u=res.get("url","")
                    fmt=str(res.get("format","")).lower()
                    label=str(res.get("name","")).lower()
                    if urlparse(u).scheme=="https" and urlparse(u).hostname=="data.humdata.org" and ("geojson" in fmt+" "+label or "shp" in fmt+" "+label or "shapefile" in fmt+" "+label):
                        urls.append(u)
                if urls:break
            except Exception as exc:attempts.append({"url":endpoint,"error":str(exc)[:250]})
        urls.extend([HDX,"https://data.humdata.org/dataset/3cb544a9-9d04-4f54-94e2-93230efd8ceb/resource/cb274bdf-f332-48bd-bfcc-d6fe3a5e4334/download/vnm_admin_boundaries.shp.zip"])
        report["attempts"]=attempts
        def collection(raw):
            import shapefile
            candidates=[]
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                all_names=z.namelist()
                inventory={"members":[{"name":n,"bytes":z.getinfo(n).file_size} for n in all_names[:100]],"collections":[]}
                report.setdefault("archive_inventory",[]).append(inventory)
                province_names=[n for n in all_names if n.lower().endswith((".geojson",".json",".shp")) and any(k in n.lower() for k in ("adm1","adm_1","admin1","admin_1","province"))]
                for name in (province_names or all_names):
                    if z.getinfo(name).file_size>MAX_MEMBER:
                        inventory["collections"].append({"name":name,"status":"oversize"})
                        continue
                    if name.lower().endswith((".geojson",".json")):
                        doc=json.loads(z.read(name))
                        inventory["collections"].append({"name":name,"type":doc.get("type"),"features":len(doc.get("features",[])),"fields":list(doc["features"][0].get("properties",{})) if doc.get("features") else []})
                        if doc.get("type")=="FeatureCollection" and len(doc.get("features",[])) in (34,36):
                            candidates.append((name,doc))
                    elif name.lower().endswith(".shp"):
                        stem=name[:-4]
                        required=[stem+ext for ext in (".shp",".shx",".dbf",".prj")]
                        if not all(n in z.namelist() for n in required):
                            inventory["collections"].append({"name":name,"status":"missing companion"})
                            continue
                        if sum(z.getinfo(n).file_size for n in required)>MAX_MEMBER:continue
                        from pyproj import CRS
                        crs=CRS.from_wkt(z.read(required[3]).decode("utf-8"))
                        if not crs.equals(CRS.from_epsg(4326),ignore_axis_order=True):
                            inventory["collections"].append({"name":name,"status":"CRS mismatch","crs":crs.to_string()})
                            continue
                        with shapefile.Reader(shp=io.BytesIO(z.read(required[0])),shx=io.BytesIO(z.read(required[1])),dbf=io.BytesIO(z.read(required[2])),encodingErrors="replace") as reader:
                            inventory["collections"].append({"name":name,"features":len(reader),"fields":[f[0] for f in reader.fields]})
                            if len(reader) in (34,36):
                                candidates.append((name,{"type":"FeatureCollection","features":[sr.__geo_interface__ for sr in reader.iterShapeRecords()]}))
            if len(candidates)!=1:raise ValueError("cannot identify unique WGS84 provincial reference collection")
            return candidates[0]
        # Prefer GeoJSON: parse the province member only when filenames identify it.
        urls=list(dict.fromkeys(urls))
        urls.sort(key=lambda u:0 if "geojson" in u.lower() else 1)
        # Only current catalog resources; obsolete 404 URLs are not retried.
        for url in [u for u in urls if "048a6012-a8c2" not in u and "cb274bdf-f332" not in u][:2]:
            try:
                raw=fetch(url)
                name,doc=collection(raw)
                report["source"]=url
                report["sha256"]=hashlib.sha256(raw).hexdigest()
                break
            except Exception as exc:attempts.append({"url":url,"error":str(exc)[:250]})
        else:raise ValueError("no accessible validated provincial reference archive")
        report["collection"]=name
        report["property_fields"]=sorted({k for f in doc["features"] for k in f["properties"]})
        index=json.loads((ROOT/"data/maps/admin-index-v1.candidate.json").read_text())
        provinces={p["code"]:p["name"] for p in index["provinces"]}
        mapped={}
        report["reference_feature_count"]=len(doc["features"])
        report["unmatched_reference_features"]=[]
        report["match_details"]=[]
        for f in doc["features"]:
            props=f["properties"]
            names=[v for k,v in props.items() if k.lower() in ("adm1_name","adm1_name1","adm1_name2","adm1_name3") and isinstance(v,str) and v.strip()]
            candidates={norm(v) for v in names}
            matches=[c for c,n in provinces.items() if norm(n) in candidates]
            detail={"reference_code":props.get("adm1_pcode"),"names":names,"matches":matches,"type":props.get("adm1_type")}
            if len(matches)==1 and matches[0] not in mapped:
                g=shape(f["geometry"])
                if g.is_valid and not g.is_empty:
                    mapped[matches[0]]=g
                    report["match_details"].append(detail)
                    continue
                detail["reason"]="invalid geometry"
            else:detail["reason"]="unmatched, ambiguous or duplicate; do not assign automatically"
            report["unmatched_reference_features"].append(detail)
        report["matched_provinces"]=len(mapped)
        report["publication_block"]="Reference extras and all geographic discrepancies require independent review; no automatic merge."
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
