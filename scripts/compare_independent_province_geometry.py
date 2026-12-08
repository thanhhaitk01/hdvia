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
    for p in ("tỉnh ","thành phố ","tp. ","tp ","xã ","phường ","đặc khu "):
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
        ref_parent_to_code={}
        unmatched_islands={}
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
                    ref_parent_to_code[props.get("adm1_pcode")]=matches[0]
                    report["match_details"].append(detail)
                    continue
                detail["reason"]="invalid geometry"
            else:detail["reason"]="unmatched, ambiguous or duplicate; do not assign automatically"
            report["unmatched_reference_features"].append(detail)
            if props.get("adm1_pcode") in ("XPI","XSI"):
                unmatched_islands[props["adm1_pcode"]]=shape(f["geometry"])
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
        # Export only matched reference geometry for internal cartographic QA.
        # Keep original geometry unchanged and never write to public release paths.
        from shapely.geometry import mapping
        from shapely.prepared import prep
        from collections import Counter
        export_meta={"status":"REFERENCE_ONLY","public_display":False,"source":report["source"],
                     "archive_sha256":report["sha256"],"license":"CC BY-IGO",
                     "attribution":"OCHA HDX / General Statistics Office of Vietnam; names matched to Địa Chỉ Việt (CC BY 4.0)",
                     "limitations":"Incomplete reference, excludes two external archipelago classifications and two missing mainland communes. Not an official map or approved geographic release."}
        province_features=[{"type":"Feature","properties":{"layer":"province","code":code,"name":provinces[code],
                            "reference_code":next(k for k,v in ref_parent_to_code.items() if v==code)},
                            "geometry":mapping(g)} for code,g in sorted(mapped.items())]
        province_file=OUT/"hdx-provinces.reference-only.geojson"
        province_file.write_text(json.dumps({"type":"FeatureCollection","hdvia":export_meta,"features":province_features},
                                 ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        del province_features
        prepared={code:prep(g) for code,g in mapped.items()}
        export_rows=[]
        parent_differences=[]
        export_counts=Counter()
        # Independently inventory the second administrative level. Match names
        # only within a verified parent; never auto-assign external island codes.
        from collections import defaultdict, Counter
        by_parent_name=defaultdict(list)
        for ward in index["communes"]:
            by_parent_name[(ward["province_code"],norm(ward["name"]))].append(ward)
        level2={"status":"REFERENCE_ONLY","source_member":"vnm_admin2.geojson",
                "matches":0,"valid_matched_geometries":0,"unmatched_count":0,
                "ambiguous_count":0,"duplicate_matches":[],"unmatched_examples":[],
                "invalid_matched_codes":[],"special_reference_records":[],"target_cases":[]}
        report["level2"]=level2
        aliases_doc=json.loads((ROOT/"data/maps/hdx-commune-name-variants-20261208.json").read_text())
        if aliases_doc["source_archive_sha256"]!=report["sha256"]:
            raise ValueError("reference archive changed; re-review exact aliases")
        aliases={a["reference_code"]:a for a in aliases_doc["aliases"]}
        index_by_code={w["code"]:w for w in index["communes"]}
        level2["recorded_variants_applied"]=[]
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            member="vnm_admin2.geojson"
            if member not in z.namelist() or z.getinfo(member).file_size>MAX_MEMBER:
                level2["error"]="missing or oversize level-2 GeoJSON"
            else:
                doc2=json.loads(z.read(member))
                if doc2.get("type")!="FeatureCollection":raise ValueError("invalid level-2 collection")
                level2["reference_feature_count"]=len(doc2["features"])
                level2["property_fields"]=sorted({k for f in doc2["features"] for k in f["properties"]})
                seen=Counter()
                ref_codes=Counter()
                for f in doc2["features"]:
                    props=f["properties"]
                    parent=ref_parent_to_code.get(props.get("adm1_pcode"))
                    names=[v for k,v in props.items() if k.lower() in ("adm2_name","adm2_name1","adm2_name2","adm2_name3") and isinstance(v,str) and v.strip()]
                    ref_code=props.get("adm2_pcode")
                    if ref_code:ref_codes[ref_code]+=1
                    detail={"reference_code":ref_code,"parent_reference_code":props.get("adm1_pcode"),"names":names}
                    if props.get("adm1_pcode") in ("XPI","XSI") or ref_code in ("XPI","XSI"):
                        level2["special_reference_records"].append(detail)
                    candidates={w["code"]:w for nm in names for w in by_parent_name.get((parent,norm(nm)),[])}
                    alias=aliases.get(ref_code)
                    if not candidates and alias and alias["parent_reference_code"]==props.get("adm1_pcode") and alias["source_name"] in names and alias["province_code"]==parent:
                        ward=index_by_code.get(alias["code"])
                        if ward and ward["province_code"]==parent and ward["name"]==alias["canonical_name"]:
                            candidates={ward["code"]:ward}
                            level2["recorded_variants_applied"].append(ward["code"])
                    if len(candidates)!=1:
                        level2["unmatched_count"]+=1
                        if len(candidates)>1:level2["ambiguous_count"]+=1
                        if len(level2["unmatched_examples"])<100:level2["unmatched_examples"].append(detail)
                        continue
                    code,ward=next(iter(candidates.items()))
                    seen[code]+=1
                    g=shape(f["geometry"])
                    if g.is_empty or not g.is_valid or g.geom_type not in ("Polygon","MultiPolygon"):
                        level2["invalid_matched_codes"].append(code)
                        continue
                    level2["valid_matched_geometries"]+=1
                    export_rows.append({"type":"Feature","properties":{"layer":"commune","code":code,"name":ward["name"],
                                        "province_code":parent,"reference_code":ref_code},"geometry":f["geometry"]})
                    export_counts[parent]+=1
                    if not prepared[parent].covers(g):
                        ag=transform(AREA,g)
                        ratio=ag.difference(transform(AREA,mapped[parent])).area/ag.area if ag.area else None
                        parent_differences.append({"code":code,"province_code":parent,"outside_parent_ratio":ratio})
                    if code in CASES:
                        area=transform(AREA,g)
                        level2["target_cases"].append({**detail,"code":code,"candidate_name":ward["name"],
                           "outside_reference_parent_ratio":area.difference(transform(AREA,mapped[parent])).area/area.area if area.area else None})
                level2["matches"]=len(seen)
                level2["duplicate_matches"]=[c for c,n in seen.items() if n>1]
                level2["duplicate_reference_codes"]=[c for c,n in ref_codes.items() if n>1]
                level2["missing_index_codes"]=sorted({w["code"] for w in index["communes"]}-set(seen))
                level2["missing_index_records"]=[w for w in index["communes"] if w["code"] in level2["missing_index_codes"]]
                level2["parent_containment"]={"tested":len(export_rows),"not_fully_covered":len(parent_differences),
                     "outside_over_0_1_percent":sum(1 for r in parent_differences if r["outside_parent_ratio"] is not None and r["outside_parent_ratio"]>0.001),
                     "outside_over_50_percent":sum(1 for r in parent_differences if r["outside_parent_ratio"] is not None and r["outside_parent_ratio"]>0.5)}
                (OUT/"parent-containment-details.json").write_text(json.dumps(parent_differences,ensure_ascii=False),encoding="utf-8")
                if level2["duplicate_matches"] or level2["invalid_matched_codes"] or len(mapped)!=34:
                    raise ValueError("reference export blocked by nonunique or invalid matches")
                ward_file=OUT/"hdx-communes.reference-only.geojson"
                with ward_file.open("w",encoding="utf-8") as out:
                    out.write('{"type":"FeatureCollection","hdvia":')
                    json.dump({**export_meta,"missing":level2["missing_index_records"]},out,ensure_ascii=False,separators=(",",":"))
                    out.write(',"features":[')
                    for i,f in enumerate(export_rows):
                        if i:out.write(",")
                        json.dump(f,out,ensure_ascii=False,separators=(",",":"))
                    out.write("]}")
                report["reference_exports"]=[]
                for file,count in ((province_file,len(mapped)),(ward_file,len(export_rows))):
                    with file.open("rb") as handle: checksum=hashlib.file_digest(handle,"sha256").hexdigest()
                    report["reference_exports"].append({"name":file.name,"features":count,"bytes":file.stat().st_size,"sha256":checksum})
                report["reference_communes_by_province"]=dict(export_counts)
                del export_rows,doc2
        # Independently examine the two mainland records absent in HDX.
        # No substitutions, clipping, or publication.
        report["missing_mainland_candidates"]=[]
        for code,parent in (("03176","11"),("15013","38")):
            row={"code":code,"province_code":parent}
            try:
                ward=index_by_code[code]
                row["name"]=ward["name"]
                raw_wards=fetch("https://tinhthanhpho.com/data/wards-"+parent+".geojson")
                row["source_sha256"]=hashlib.sha256(raw_wards).hexdigest()
                doc_wards=json.loads(raw_wards)
                fs=[f for f in doc_wards["features"] if str(f["properties"].get("code")).zfill(5)==code]
                if len(fs)!=1:raise ValueError("candidate not unique")
                g=shape(fs[0]["geometry"])
                row["valid"]=g.is_valid and not g.is_empty and g.geom_type in ("Polygon","MultiPolygon")
                if not row["valid"]:raise ValueError("candidate invalid")
                area=transform(AREA,g)
                if area.area<=0:raise ValueError("zero area")
                row["outside_reference_parent_ratio"]=area.difference(transform(AREA,mapped[parent])).area/area.area
                row["candidate_area_sqkm_diagnostic"]=area.area/1e6
                row["status"]="REVIEW_ONLY"
            except Exception as exc:row["error"]=str(exc)[:250]
            report["missing_mainland_candidates"].append(row)
        # External reference islands are kept separate; compare only the
        # geometry, not the external classification or sovereignty.
        report["archipelago_reference_geometry_diagnostics"]=[]
        for code,ref in (("20333","XPI"),("22736","XSI")):
            if ref not in unmatched_islands:continue
            try:
                parent=CASES[code]
                wards=json.loads(fetch("https://tinhthanhpho.com/data/wards-"+parent+".geojson"))
                f=next(f for f in wards["features"] if str(f["properties"].get("code")).zfill(5)==code)
                a=transform(AREA,shape(f["geometry"]))
                b=transform(AREA,unmatched_islands[ref])
                report["archipelago_reference_geometry_diagnostics"].append({"code":code,"reference_code":ref,"candidate_area_outside_reference_ratio":a.difference(b).area/a.area,
                    "note":"Geometry diagnostic only; no legal or political classification is adopted."})
            except Exception as exc:report["archipelago_reference_geometry_diagnostics"].append({"code":code,"error":str(exc)[:200]})
        # All geometry exports are quarantine artifacts; no public paths.
    except Exception as exc:report["error"]=str(exc)[:400]
    (OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({**report,"level2":{k:(len(v) if k=="missing_index_codes" else v) for k,v in report.get("level2",{}).items()}},ensure_ascii=False),flush=True)
    if report.get("error") or report.get("matched_provinces")!=34 or any(r.get("error") for r in report["cases"]):raise SystemExit(1)
if __name__=="__main__":main()
