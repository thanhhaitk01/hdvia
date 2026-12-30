"""Independent archive/live draft reconciliation must never grant publication."""
import hashlib,importlib,json,zipfile,pytest
from pathlib import Path

def engine():
    s=importlib.util.find_spec("qa.archived_source_reconciliation")
    assert s is not None,"missing archive source reconciliation engine"
    return importlib.import_module(s.name)

def mark(prefix="",**kw):
    d={"ma":"n123","ten":"Điểm mẫu","ma_xa":"00001","ma_tinh":"01","id_05":35555,
       "vido":21.0,"kinhdo":105.0,"url":"https://www.openstreetmap.org/node/123/history/1",
       "locator":"n123 v1","license":"ODbL-1.0","provider":"OpenStreetMap","source_id":"1",
       "source_date":"2026-12-26","confidence":None,"luu_y":None}
    d.update(kw)
    return {prefix+k:v for k,v in d.items()}

def pair(**kw):
    r={"id_kho":375295,"ma_ung_vien":"candidate:van:20261227:l06-000001","met":1040,
       "huong":"Đông","ra_soat_ten":None,"publication_authorized":0,
       **mark("a_"),**mark("b_",ma="g234",ten="Mốc khác",id_05=35556,kinhdo=105.01,
       url="https://www.geonames.org/234/",locator="VN/234",provider="GeoNames",
       source_id="234",license="CC-BY-4.0")}
    r.update(kw);return r

def poi(**kw):
    r={"id_kho":35555,"ma_ung_vien":"candidate:van:20261227:l05-n123","publication_authorized":0,**mark()}
    r.update(kw);return r

def live_pair(row):
    a=row["a_id_05"] if row["a_id_05"] is not None else [row["a_ma"],1,row["a_kinhdo"],row["a_vido"]]
    payload={"candidate_id":row["ma_ung_vien"],"a":a,"b5":row["b_id_05"],
             "content":f"≈ {row['met']} m đường chim bay, hướng {row['huong']}.",
             "province_codes":sorted({row['a_ma_tinh'],row['b_ma_tinh']}),
             "status":"CANDIDATE","review_only":True,"manual_review_required":True,
             "verified":False,"publication_authorized":False,"import_authorized":False,
             "execution_authorized":False,"rights_status":"PENDING_REVIEW"}
    return {"id":str(row["id_kho"]),"status":"CANDIDATE","payload_json":json.dumps(payload),
            "question":f"{row['a_ten']} ({row['a_ma_xa']}) → {row['b_ten']} ({row['b_ma_xa']}) về hướng nào, cách bao xa?"}

def test_exact_pair_recovers_two_locators_but_never_route_or_publication():
    e=engine();r=pair();out=e.review_live_pair(live_pair(r),r)
    assert out["state"]=="ARCHIVE_LINKED_REVIEW_ONLY" and len(out["source_leads"])==2
    assert out["source_leads"][0]["locator"]=="n123 v1"
    assert out["publication_authorized"] is False and out["route_authorized"] is False
    assert out["execution_authorized"] is False and out["independent_source_verified"] is False
    assert e.review_live_pair(live_pair(r),pair(b_id_05=35557))["state"]=="HOLD_ARCHIVE_MISMATCH"
    wrong=live_pair(r);p=json.loads(wrong["payload_json"]);p["publication_authorized"]=True;wrong["payload_json"]=json.dumps(p)
    assert e.review_live_pair(wrong,r)["state"]=="HOLD_POLICY"

def test_new_a_is_a_source_reference_not_a_candidate_id():
    e=engine();r=pair(a_id_05=None)
    good=e.review_live_pair(live_pair(r),r)
    assert good["state"]=="ARCHIVE_LINKED_REVIEW_ONLY" and good["source_leads"][0]["lot05_id"] is None
    altered=live_pair(r);p=json.loads(altered["payload_json"]);p["a"][2]+=0.5;altered["payload_json"]=json.dumps(p)
    assert e.review_live_pair(altered,r)["state"]=="HOLD_ARCHIVE_MISMATCH"

def test_collection_locator_is_not_record_verification_and_invalid_source_holds():
    e=engine();r=pair(a_ma="oabc",a_url="https://stac.overturemaps.org/x/collection.json",
        a_locator="GERS abc",a_provider="meta",a_license="CDLA-Permissive-2.0")
    out=e.review_live_pair(live_pair(r),r)
    assert out["source_leads"][0]["state"]=="COLLECTION_LOCATOR_REVIEW"
    assert not out["independent_source_verified"]
    for bad in [pair(a_locator=""),pair(a_license="unknown"),pair(a_url="http://example.invalid")]:
        assert e.review_live_pair(live_pair(bad),bad)["state"]=="HOLD_SOURCE_METADATA"

def test_shard_fingerprint_delimiters_and_counts():
    e=engine();r=pair()
    f=e.pair_fields(r)
    assert f[2]=="old:35555" and f[3]=="35556"
    sf=e.shard_hashes([r],lot=6,expected_count=1)
    assert sf[0]["sha256"]==hashlib.sha256("\x1f".join(f).encode()).hexdigest()
    good={**sf[0],"held":1};bad={**good,"sha256":"0"*64}
    assert e.compare_shards(sf,[good])["matched_records"]==1
    assert e.compare_shards(sf,[bad])["matched_records"]==0
    assert e.compare_shards(sf,[{**good,"held":0}])["matched_records"]==0
    with pytest.raises(ValueError):e.shard_hashes([pair(a_ten="x\x1fy")],lot=6,expected_count=1)
    with pytest.raises(ValueError):e.shard_hashes([r,r],lot=6,expected_count=2)

def test_geodesic_independent_distance_and_heading():
    e=engine();distance,bearing=e.inverse_wgs84(0,0,0,1)
    assert distance==pytest.approx(111319.4908,abs=.02)
    assert bearing==pytest.approx(90,abs=.001)
    assert e.direction(bearing)=="Đông"
    back=e.inverse_wgs84(0,1,0,0);assert e.direction(back[1])=="Tây"
    assert e.inverse_wgs84(0,0,0,0)[0]==0

def test_archive_requires_hash_manifest_and_review_boundary(tmp_path):
    e=engine()
    def create(name,flags,corrupt=False):
        path=tmp_path/name
        data={"HDVIA-L05-L06.sqlite":b"tiny", "Kiem-tra.json":json.dumps(flags).encode()}
        manifest="\n".join(f"{('0'*64 if corrupt else hashlib.sha256(v).hexdigest())}  {k}" for k,v in data.items())
        with zipfile.ZipFile(path,"w") as z:
            for k,v in data.items():z.writestr(k,v)
            z.writestr("SHA256SUMS.txt",manifest)
        return path,hashlib.sha256(path.read_bytes()).hexdigest()
    flag={"scope":"INTERNAL_SOURCE_LOOKUP_ONLY","publication_authorized":False,"execution_authorized":False,"import_authorized":False}
    p,h=create("good.zip",flag)
    with e.verified_package(p,h) as (db,meta):
        assert db.read_bytes()==b"tiny" and meta["verified_entries"]==2
    assert not db.exists()
    for name,f,corrupt in [("bad.zip",flag,True),("publish.zip",dict(flag,publication_authorized=True),False)]:
        p,h=create(name,f,corrupt)
        with pytest.raises(ValueError):
            with e.verified_package(p,h):pass

def test_archive_leads_integrate_into_intake_without_promoting_raw_candidate():
    from datetime import datetime,timezone
    e=engine();r=pair();live={**live_pair(r),"place":"Thành phố Hà Nội","domain":"GEOGRAPHY"}
    a=e.review_live_pair(live,r)
    report={"sample":[a],**e.HOLD}
    review=e.integrate_intake([live],report,approved=[],gaps=[],now=datetime(2026,12,29,tzinfo=timezone.utc))
    item=review["records"][0]
    assert item["lane"]=="REVIEW_ARCHIVE_SOURCE_LEADS"
    assert item["lane_before_archive"]=="NEEDS_SOURCE"
    assert item["source_lead_count"]==0 and item["archive_source_lead_count"]==2
    assert review["archive_reclassified"]==1 and review["published"]==0
    assert item["publication_authorized"] is False and item["execution_authorized"] is False
    changed=dict(live,question=live["question"]+" Sai khác")
    assert e.integrate_intake([changed],report,approved=[],gaps=[],now=datetime(2026,12,29,tzinfo=timezone.utc))["archive_reclassified"]==0

def test_explicit_license_aliases_preserve_license_identity():
    e=engine()
    baseline=e.poi_fields(poi(license="CC-BY-4.0"))
    assert e.poi_fields(poi(license="CC BY 4.0"))==baseline
    assert e.poi_fields(poi(license="CC0-1.0"))!=baseline

def test_new_a_fingerprint_binds_version_coordinates_and_confidence():
    e=engine()
    r=pair(a_id_05=None)
    assert e.new_a_fields(r)==["375295","n123","1","105.000000","21.000000","-"]
    o=pair(a_id_05=None,a_ma="oabc",a_confidence=.7)
    assert e.new_a_fields(o)==["375295","oabc","-","105.000000","21.000000","0.700000"]
    with pytest.raises(ValueError):e.new_a_fields(pair())
