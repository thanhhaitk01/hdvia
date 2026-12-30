"""Read-only L05/L06 source-lineage reconciliation. No knowledge promotion.

The archive provides source *leads*, not independently reverified record data,
current operating facts, routes, or legal clearance. All output remains held.
"""
from collections import Counter
from contextlib import contextmanager, closing
from hashlib import sha256
from pathlib import Path, PurePosixPath
from datetime import datetime
from urllib.parse import urlsplit
import argparse
import json
import math
import re
import sqlite3
import tempfile
import zipfile

from knowledge_claims import public_source_url
from qa.knowledge_intake_quality import _decode, audit_intake

VERSION="hdvia-archived-source-reconciliation-1"
BOUNDS={5:(35295,375294),6:(375295,715294)}
HOLD={"review_only":True,"publication_authorized":False,"execution_authorized":False,
      "import_authorized":False,"route_authorized":False,"independent_source_verified":False}
LICENSES={"ODbL-1.0","CC-BY-4.0","CC0-1.0","Apache-2.0","CDLA-Permissive-2.0"}
DIRECTIONS=("Bắc","Đông Bắc","Đông","Đông Nam","Nam","Tây Nam","Tây","Tây Bắc")
FIELD_SEP="\x1f";ROW_SEP="\x1e"

def _file_hash(path):
    h=sha256()
    with open(path,"rb") as stream:
        while chunk:=stream.read(1024*1024):h.update(chunk)
    return h.hexdigest()

@contextmanager
def verified_package(path,expected_sha):
    path=Path(path)
    if (not re.fullmatch(r"[a-f0-9]{64}",expected_sha) or path.stat().st_size>100_000_000
            or _file_hash(path)!=expected_sha):raise ValueError("Archive digest or size mismatch")
    with tempfile.TemporaryDirectory(prefix="hdvia-review-") as tmp,zipfile.ZipFile(path) as z:
        infos=z.infolist();names={x.filename for x in infos}
        if len(names)!=len(infos) or len(names)>50 or sum(x.file_size for x in infos)>250_000_000:
            raise ValueError("Unsafe archive inventory")
        if not {"SHA256SUMS.txt","HDVIA-L05-L06.sqlite","Kiem-tra.json"}<=names:
            raise ValueError("Missing archive files")
        if any(PurePosixPath(n).is_absolute() or ".." in PurePosixPath(n).parts or "\\" in n
               for n in names):raise ValueError("Unsafe member name")
        with z.open("SHA256SUMS.txt") as f:manifest=f.read(16385)
        if len(manifest)>16384:raise ValueError("Manifest too large")
        entries={}
        for line in manifest.decode("utf-8").splitlines():
            m=re.fullmatch(r"([a-f0-9]{64})  (.+)",line)
            if not m or m[2] in entries:raise ValueError("Invalid manifest")
            entries[m[2]]=m[1]
        if names!=set(entries)|{"SHA256SUMS.txt"}:raise ValueError("Unlisted member")
        db=Path(tmp)/"HDVIA-L05-L06.sqlite";meta=None
        for name,expected in entries.items():
            h=sha256()
            with z.open(name) as f:
                if name=="HDVIA-L05-L06.sqlite":
                    with db.open("xb") as out:
                        while chunk:=f.read(1024*1024):h.update(chunk);out.write(chunk)
                elif name=="Kiem-tra.json":
                    data=f.read(65537)
                    if len(data)>65536:raise ValueError("Metadata too large")
                    h.update(data);meta=_decode(data.decode("utf-8"))
                else:
                    while chunk:=f.read(1024*1024):h.update(chunk)
            if h.hexdigest()!=expected:raise ValueError("Manifest hash mismatch")
        if (not meta or meta.get("scope")!="INTERNAL_SOURCE_LOOKUP_ONLY" or
                any(meta.get(k) is not False for k in ("publication_authorized","execution_authorized","import_authorized"))):
            raise ValueError("Archive is not review-only")
        yield db,{"archive_sha256":expected_sha,"verified_entries":len(entries),"sqlite_sha256":entries["HDVIA-L05-L06.sqlite"],**HOLD}

def _field(s):
    if s is None:raise ValueError("Missing fingerprint field")
    s=str(s)
    if FIELD_SEP in s or ROW_SEP in s:raise ValueError("Ambiguous fingerprint field")
    return s

def _coordinate(value,is_lat):
    if (isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value)
            or abs(value)>(90 if is_lat else 180)):raise ValueError("Invalid coordinate")
    return f"{value:.6f}"

def _license(value):
    return {"ODbL 1.0":"ODbL-1.0","CC BY 4.0":"CC-BY-4.0"}.get(value,value)

def poi_fields(row):
    return [_field(v) for v in (row["id_kho"],row["ma_ung_vien"],row["url"],row["locator"],
             _license(row["license"]),_coordinate(row["vido"],True),_coordinate(row["kinhdo"],False),
             row["ma_xa"],row["ma_tinh"])]

def pair_fields(row):
    a="old:"+str(row["a_id_05"]) if row["a_id_05"] is not None else "new:"+row["a_ma"]
    question=f"{row['a_ten']} ({row['a_ma_xa']}) → {row['b_ten']} ({row['b_ma_xa']}) về hướng nào, cách bao xa?"
    content=f"≈ {row['met']} m đường chim bay, hướng {row['huong']}."
    return [_field(v) for v in (row["id_kho"],row["ma_ung_vien"],a,row["b_id_05"],content,question,
                                ",".join(sorted({row["a_ma_tinh"],row["b_ma_tinh"]})))]

def new_a_fields(row):
    if row["a_id_05"] is not None:raise ValueError("Not a new A")
    code=row["a_ma"]
    if code.startswith(("n","w")):
        version=row["a_source_id"];confidence="-"
    elif code.startswith("o") and type(row.get("a_confidence")) in (int,float):
        version="-";confidence=f"{row['a_confidence']:.6f}"
    else:raise ValueError("Unknown new A source type")
    return [_field(x) for x in (row["id_kho"],code,version,
                _coordinate(row["a_kinhdo"],False),_coordinate(row["a_vido"],True),confidence)]

def _source_lead(row,prefix):
    code=row[prefix+"ma"];url=row[prefix+"url"];locator=row[prefix+"locator"];license=_license(row[prefix+"license"])
    if not isinstance(code,str) or len(code)<2 or code[0] not in "ongw" or not public_source_url(url) or not locator or license not in LICENSES:
        raise ValueError("Incomplete source lead")
    host=urlsplit(url).hostname;path=urlsplit(url).path
    catalog=code.startswith("o")
    if catalog:
        if host!="stac.overturemaps.org" or not path.endswith("/collection.json") or code[1:] not in locator:
            raise ValueError("Unbound collection locator")
    elif code.startswith("g"):
        if host!="www.geonames.org" or not path.startswith("/"+code[1:]+"/") or code[1:] not in locator:
            raise ValueError("Unbound GeoNames record")
    else:
        path_kind="node" if code[0]=="n" else "way"
        if host!="www.openstreetmap.org" or not path.startswith("/"+path_kind+"/"+code[1:]+"/") or code not in locator:
            raise ValueError("Unbound OSM record")
    _coordinate(row[prefix+"vido"],True);_coordinate(row[prefix+"kinhdo"],False)
    return {"source_code":code,"lot05_id":row[prefix+"id_05"],"source_url":url,"locator":locator,
            "license_hint":license,"provider":row[prefix+"provider"],"state":"COLLECTION_LOCATOR_REVIEW" if catalog else "RECORD_LOCATOR_REVIEW",
            "source_date":row.get(prefix+"source_date"),"warning":row.get(prefix+"luu_y"),**HOLD}

def _held(row,p):
    return (row.get("status")=="CANDIDATE" and p.get("status")=="CANDIDATE" and
            p.get("review_only") is True and p.get("manual_review_required") is True and
            p.get("verified") is False and p.get("rights_status")=="PENDING_REVIEW" and
            all(p.get(k) is False for k in ("publication_authorized","import_authorized","execution_authorized")))

def _new_a_matches(a,row):
    if not isinstance(a,list) or len(a)!=4 or a[0]!=row["a_ma"]:return False
    if a[0].startswith(("n","w")):
        return (type(a[1]) is int and str(a[1])==row["a_source_id"] and
            _coordinate(a[2],False)==_coordinate(row["a_kinhdo"],False) and
            _coordinate(a[3],True)==_coordinate(row["a_vido"],True))
    if a[0].startswith("o"):
        return (_coordinate(a[1],False)==_coordinate(row["a_kinhdo"],False) and
                _coordinate(a[2],True)==_coordinate(row["a_vido"],True) and
                type(a[3]) in (int,float) and row["a_confidence"] is not None and
                abs(a[3]-row["a_confidence"])<=.000001)
    return False

def _intake_fingerprint(live):
    fields=[str(live.get("id","")),live.get("status"),live.get("place"),live.get("domain"),
            live.get("question"),live.get("payload_json")]
    return sha256(json.dumps(fields,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def review_live_pair(live,row):
    result={"id":str(live.get("id","")),"input_fingerprint":_intake_fingerprint(live),
            "state":"HOLD_ARCHIVE_MISMATCH","source_leads":[],**HOLD}
    try:p=_decode(live.get("payload_json"))
    except (ValueError,TypeError,RecursionError):return result
    if not _held(live,p) or row.get("publication_authorized")!=0:
        return {**result,"state":"HOLD_POLICY"}
    try:
        a=p.get("a");new=row["a_id_05"] is None
        if new and not _new_a_matches(a,row):return result
        if not new and (type(a) is not int or a!=row["a_id_05"]):return result
        if type(p.get("b5")) is not int or not isinstance(p.get("province_codes"),list):return result
        f=[_field(x) for x in (live["id"],p["candidate_id"],"new:"+a[0] if new else "old:"+str(a),
           p["b5"],p["content"],live["question"],",".join(sorted(p["province_codes"])))]
        if f!=pair_fields(row):return result
    except (KeyError,TypeError,ValueError):return result
    try:leads=[_source_lead(row,"a_"),_source_lead(row,"b_")]
    except (KeyError,ValueError,TypeError):return {**result,"state":"HOLD_SOURCE_METADATA"}
    return {**result,"state":"ARCHIVE_LINKED_REVIEW_ONLY","source_leads":leads}

def shard_hashes(rows,*,lot,expected_count=340000,inspect=None):
    start,end=BOUNDS[lot]
    if not 0<expected_count<=end-start+1:raise ValueError("Invalid expected count")
    output=[];h=sha256();n=0;total=0
    for row in rows:
        row=dict(row)
        if total>=expected_count or row["id_kho"]!=start+total or row.get("publication_authorized")!=0:
            raise ValueError("Nonconsecutive or unauthorized archived row")
        f=poi_fields(row) if lot==5 else pair_fields(row)
        if n:h.update(ROW_SEP.encode())
        h.update(FIELD_SEP.join(f).encode("utf-8"));n+=1;total+=1
        if inspect is not None:inspect(row)
        if n==10000:
            output.append({"shard":len(output),"n":n,"sha256":h.hexdigest()});h=sha256();n=0
    if total!=expected_count:raise ValueError("Incomplete archive lot")
    if n:output.append({"shard":len(output),"n":n,"sha256":h.hexdigest()})
    return output

def compare_shards(local,live):
    if len(live)!=len(local):raise ValueError("Live shard inventory mismatch")
    # Unmatched or non-held shards remain entirely unconfirmed.
    remote={}
    for r in live:
        shard=int(r["shard"])
        if shard in remote:raise ValueError("Duplicate live shard")
        remote[shard]=r
    matched=0;held=0;fail=[];counts=0
    for row in local:
        n=row["n"];counts+=n;r=remote.get(row["shard"],{});held+=int(r.get("held",0))
        if int(r.get("n",0))==n and int(r.get("held",0))==n and r.get("sha256")==row["sha256"]:
            matched+=n
        else:fail.append(row["shard"])
    return {"archive_records":counts,"matched_records":matched,"live_held_rows":held,"unconfirmed_shards":fail,**HOLD}

def inverse_wgs84(lat1,lon1,lat2,lon2):
    """Vincenty inverse on WGS84; bounded convergence, never a road route."""
    for lat,lon in ((lat1,lon1),(lat2,lon2)):_coordinate(lat,True);_coordinate(lon,False)
    if lat1==lat2 and lon1==lon2:return 0.0,0.0
    a=6378137.0;f=1/298.257223563;b=(1-f)*a
    L=math.radians((lon2-lon1+180)%360-180);lam=L
    U1=math.atan((1-f)*math.tan(math.radians(lat1)));U2=math.atan((1-f)*math.tan(math.radians(lat2)))
    su1,cu1,su2,cu2=math.sin(U1),math.cos(U1),math.sin(U2),math.cos(U2)
    for _ in range(100):
        sl,cl=math.sin(lam),math.cos(lam)
        ss=math.hypot(cu2*sl,cu1*su2-su1*cu2*cl)
        if ss==0:return 0.0,0.0
        cs=su1*su2+cu1*cu2*cl;sigma=math.atan2(ss,cs)
        sa=cu1*cu2*sl/ss;c2a=max(0.0,1-sa*sa)
        c2sm=cs-2*su1*su2/c2a if c2a>1e-15 else 0.0
        C=f/16*c2a*(4+f*(4-3*c2a))
        next_lam=L+(1-C)*f*sa*(sigma+C*ss*(c2sm+C*cs*(-1+2*c2sm*c2sm)))
        if abs(next_lam-lam)<1e-12:
            break
        lam=next_lam
    else:raise ValueError("WGS84 inverse failed to converge")
    u2=c2a*(a*a-b*b)/(b*b)
    A=1+u2/16384*(4096+u2*(-768+u2*(320-175*u2)))
    B=u2/1024*(256+u2*(-128+u2*(74-47*u2)))
    d=B*ss*(c2sm+B/4*(cs*(-1+2*c2sm*c2sm)-B/6*c2sm*(-3+4*ss*ss)*(-3+4*c2sm*c2sm)))
    bearing=math.degrees(math.atan2(cu2*sl,cu1*su2-su1*cu2*cl))%360
    return b*A*(sigma-d),bearing

def direction(bearing):
    return DIRECTIONS[int((bearing%360+22.5)//45)%8]

def audit_archive(db,live05,live06,sample,live_new_a=None):
    counts=Counter();providers=Counter();shards={};result=[];new_a_hashes={};new_a_counts=Counter()
    with closing(sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
        c.row_factory=sqlite3.Row;c.execute("PRAGMA trusted_schema=OFF");c.execute("PRAGMA query_only=ON")
        if tuple(x[0] for x in c.execute("PRAGMA integrity_check"))!=("ok",):raise ValueError("SQLite integrity failure")
        def poi(row):
            try:
                lead=_source_lead(row,"");counts["lot05_source_leads"]+=1;providers[lead["provider"]]+=1
                counts["lot05_collection_locators"]+=lead["state"]=="COLLECTION_LOCATOR_REVIEW"
                counts["lot05_warning_rows"]+=bool(lead["warning"])
            except (TypeError,ValueError,KeyError):counts["lot05_source_metadata_hold"]+=1
        def pair(row):
            counts["lot06_new_a"]+=row["a_id_05"] is None
            if row["a_id_05"] is None:
                shard=(row["id_kho"]-BOUNDS[6][0])//10000
                h=new_a_hashes.setdefault(shard,sha256())
                if new_a_counts[shard]:h.update(ROW_SEP.encode())
                h.update(FIELD_SEP.join(new_a_fields(row)).encode())
                new_a_counts[shard]+=1
            counts["lot06_similar_name"]+=bool(row["ra_soat_ten"])
            counts["lot06_endpoint_warning_rows"]+=bool(row["a_luu_y"] or row["b_luu_y"])
            try:
                leads=[_source_lead(row,"a_"),_source_lead(row,"b_")]
                counts["lot06_two_source_leads"]+=1
                counts["lot06_collection_locator_pairs"]+=any(l["state"]=="COLLECTION_LOCATOR_REVIEW" for l in leads)
            except (TypeError,ValueError,KeyError):counts["lot06_source_metadata_hold"]+=1
            try:
                d,bearing=inverse_wgs84(row["a_vido"],row["a_kinhdo"],row["b_vido"],row["b_kinhdo"])
                counts["lot06_geodesic_calculated"]+=1
                counts["lot06_distance_exact_m"]+=round(d)==row["met"]
                counts["lot06_distance_within_one_m"]+=abs(round(d)-row["met"])<=1
                counts["lot06_heading_matches"]+=direction(bearing)==row["huong"]
            except (TypeError,ValueError,KeyError):counts["lot06_geometry_hold"]+=1
        shards["lot05"]=shard_hashes(c.execute("SELECT * FROM lo05 ORDER BY id_kho"),lot=5,inspect=poi)
        shards["lot06"]=shard_hashes(c.execute("SELECT * FROM lo06 ORDER BY id_kho"),lot=6,inspect=pair)
        for live in sample:
            ident=int(live["id"])
            if BOUNDS[6][0]<=ident<=BOUNDS[6][1]:
                r=c.execute("SELECT * FROM lo06 WHERE id_kho=?",(ident,)).fetchone()
                if r:result.append(review_live_pair(live,dict(r)))
    new_local=[{"shard":k,"n":new_a_counts[k],"sha256":h.hexdigest()} for k,h in sorted(new_a_hashes.items())]
    new_compare=None
    if live_new_a is not None:
        remote={int(r["shard"]):r for r in live_new_a}
        if len(remote)!=len(live_new_a) or set(remote)!=set(new_a_hashes):raise ValueError("New A shard inventory mismatch")
        matched=sum(r["n"] for r in new_local if int(remote[r["shard"]]["n"])==r["n"] and remote[r["shard"]]["sha256"]==r["sha256"])
        new_compare={"archive_occurrences":sum(new_a_counts.values()),"matched_occurrences":matched,**HOLD}
    return {"version":VERSION,"counts":dict(counts),"new_a_shards":new_local,"new_a_comparison":new_compare,"lot05_providers":dict(providers),
            "shards":shards,"lot05_comparison":compare_shards(shards["lot05"],live05),
            "lot06_comparison":compare_shards(shards["lot06"],live06),
            "sample":result,"sample_states":dict(Counter(r["state"] for r in result)),**HOLD}

def integrate_intake(rows,archive_report,*,approved,gaps,now):
    """Attach archive source *leads* to the existing intake review queue.

    No raw source field, approved ledger, QA score or permission is modified.
    """
    report=audit_intake(rows,approved=approved,gaps=gaps,now=now)
    if any(archive_report.get(k) is not v for k,v in HOLD.items()):
        raise ValueError("Archive review boundary missing")
    sidecar={}
    for r in archive_report.get("sample",[]):
        ident=r["id"]
        if ident in sidecar:raise ValueError("Duplicate archive review ID")
        sidecar[ident]=r
    inputs={str(row["id"]):row for row in rows};changed=0
    for item in report["records"]:
        if item["lane"]!="NEEDS_SOURCE":continue
        lead=sidecar.get(item["id"])
        if (not lead or lead.get("state")!="ARCHIVE_LINKED_REVIEW_ONLY"
                or lead.get("input_fingerprint")!=_intake_fingerprint(inputs[item["id"]])
                or any(lead.get(k) is not v for k,v in HOLD.items())):continue
        sources=lead.get("source_leads")
        if (not isinstance(sources,list) or len(sources)!=2 or
                any(not isinstance(x,dict) or any(x.get(k) is not v for k,v in HOLD.items())
                    or x.get("state") not in {"RECORD_LOCATOR_REVIEW","COLLECTION_LOCATOR_REVIEW"} for x in sources)):
            continue
        item["lane_before_archive"]=item["lane"];item["lane"]="REVIEW_ARCHIVE_SOURCE_LEADS"
        item["archive_source_lead_count"]=2;item["archive_source_leads"]=sources
        item["archive_reference_only"]=True;changed+=1
    report["archive_reclassified"]=changed;report["lanes_after_archive"]=dict(Counter(x["lane"] for x in report["records"]))
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("archive","live05","live06","sample","output"):p.add_argument(name,type=Path)
    p.add_argument("--expected-sha256",required=True)
    p.add_argument("--approved",type=Path);p.add_argument("--selfqa",type=Path);p.add_argument("--as-of");p.add_argument("--live-new-a",type=Path)
    args=p.parse_args()
    if any((args.approved,args.selfqa,args.as_of)) and not all((args.approved,args.selfqa,args.as_of)):
        p.error("Supply all of --approved, --selfqa and --as-of")
    def read(path):
        with path.open("rb") as f: b=f.read(20_000_001)
        if len(b)>20_000_000:raise ValueError("Input too large")
        return json.loads(b)
    sample=read(args.sample)
    if not isinstance(sample,list) or len(sample)>2000:raise ValueError("Sample exceeds bound")
    with verified_package(args.archive,args.expected_sha256) as (db,meta):
        report=audit_archive(db,read(args.live05),read(args.live06),sample,read(args.live_new_a) if args.live_new_a else None)
    report["package"]=meta
    if args.approved:
        report["integrated_intake"]=integrate_intake(sample,report,approved=read(args.approved)["facts"],
            gaps=read(args.selfqa)["quality_checks"],now=datetime.fromisoformat(args.as_of.replace("Z","+00:00")))
    with args.output.open("x",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
    print("ARCHIVED_SOURCE_REVIEW",report["counts"],report["lot05_comparison"],report["lot06_comparison"],report["sample_states"])

if __name__=="__main__":
    main()
