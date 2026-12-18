"""Independent, bounded GeoNames Vietnam export reference lane.

The country export is distinct from the username-limited GeoNames web API.
Exact-name matches only generate review pointers. Do not retain coordinates,
administrative hierarchy, population, arbitrary descriptions, or sensitive
feature classes. Never alter canonical entities, borders, or user answers.
"""
import hashlib
import io
import json
import os
import re
import subprocess
import unicodedata
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from selfqa_research_queue import require, json_bytes

URL="https://download.geonames.org/export/dump/VN.zip"
TERMS="https://www.geonames.org/export/"
SCHEMA="https://download.geonames.org/export/dump/readme.txt"
LICENSE="CC BY 4.0"
MAX_ZIP=5_000_000
MAX_TEXT=40_000_000
MAX_LINES=250_000
MAX_MATCHES=5
# Civilian populated-place and historical administrative name leads only.
CODES={"P":{"PPL","PPLA","PPLA2","PPLA3","PPLA4","PPLA5","PPLC","PPLX","PPLH"},
       "A":{"ADM1","ADM2","ADM3","ADM4","ADM5","ADM1H","ADM2H","ADM3H","ADM4H","ADM5H"}}

def norm(value):
    return " ".join(unicodedata.normalize("NFC",value).casefold().split())

def subjects():
    from province_data import PROVINCES_CURRENT
    from destination_catalog import DESTINATIONS
    out=[]
    for province in PROVINCES_CURRENT:
        name=province["name"]
        short=re.sub(r"^(Tỉnh|Thành phố)\s+","",name,flags=re.I)
        out.append({"scope_id":"adm:"+str(province["code"]),"name":name,
                    "names":sorted({name,short}),"scope_kind":"ADMIN_REFERENCE_ONLY"})
    require(len(out)==34 and len({r["scope_id"] for r in out})==34,"Invalid province inventory")
    for place in DESTINATIONS:
        if isinstance(place.get("slug"),str) and isinstance(place.get("name"),str):
            out.append({"scope_id":"dst:"+place["slug"],"name":place["name"],
                        "names":[place["name"]],"scope_kind":"DESTINATION_REFERENCE_ONLY"})
    require(len(out)<=250 and len({r["scope_id"] for r in out})==len(out),"Invalid destination inventory")
    return out

def parse(raw, wanted, *, today):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_ZIP,"Archive size")
    names=defaultdict(set)
    for row in wanted:
        for name in row["names"]:
            require(isinstance(name,str) and 0<len(name)<=200,"Invalid public subject")
            names[norm(name)].add(row["scope_id"])
    require(len(wanted)<=250 and len({r["scope_id"] for r in wanted})==len(wanted),"Invalid scope")
    match=defaultdict(dict)
    counts=Counter()
    seen=set()
    line_count=0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members=[m for m in archive.infolist() if m.filename=="VN.txt"]
        require(len(members)==1 and len(archive.infolist())<=4,"Unexpected archive members")
        member=members[0]
        require(0<member.file_size<=MAX_TEXT and not member.flag_bits&1,"Invalid text member")
        # Read in memory with a hard cap; no archive extraction to disk.
        with archive.open(member) as stream:
            data=stream.read(MAX_TEXT+1)
        require(len(data)<=MAX_TEXT and len(data)==member.file_size,"Decompressed size")
    for line in io.BytesIO(data):
        line_count+=1
        require(line_count<=MAX_LINES and len(line)<=32768,"Row limit")
        cols=line.decode("utf-8").rstrip("\r\n").split("\t")
        require(len(cols)==19,"Invalid gazetteer columns")
        gid,name,kind,code,country=cols[0],cols[1],cols[6],cols[7],cols[8]
        require(re.fullmatch(r"[1-9][0-9]{0,15}",gid) is not None and gid not in seen,"Invalid or duplicate ID")
        seen.add(gid)
        if country!="VN" or code not in CODES.get(kind,set()):
            continue
        if not 0<len(name)<=200 or any(ord(ch)<32 for ch in name):
            continue
        scopes=names.get(norm(name),set())
        if not scopes:
            continue
        stamp=date.fromisoformat(cols[18])
        require(stamp<=today,"Future modification date")
        # No name-to-entity equivalence, geospatial/boundary assertion or
        # acceptance from a provider's country/administrative tags.
        for scope in scopes:
            counts[scope]+=1
            if len(match[scope])<MAX_MATCHES:
                match[scope][gid]={"provider_id":gid,"name":name,
                    "feature_class":kind,"feature_code":code,"modified_on":stamp.isoformat(),
                    "source_url":"https://www.geonames.org/"+gid+"/",
                    "identity_verified":False,"publication_authorized":False}
    require(line_count>0,"Empty dataset")
    rows=[]
    for row in wanted:
        sid=row["scope_id"]
        n=counts[sid]
        rows.append({"scope_id":sid,"subject":row["name"],"scope_kind":row["scope_kind"],
                     "match_count":n,"candidates":list(match[sid].values()),
                     "state":"HOLD_MULTIPLE_NAME_MATCHES" if n>1 else
                        "HOLD_EXACT_NAME_SCOPE_REVIEW" if n==1 else "HOLD_SOURCE_DISCOVERY",
                     "identity_verified":False,"publication_authorized":False})
    return {"source_id":"geonames_country_export_vn","source_family":"GEONAMES",
            "download_url":URL,"schema_url":SCHEMA,"terms_url":TERMS,
            "license":LICENSE,"attribution":"GeoNames (geonames.org)",
            "archive_sha256":hashlib.sha256(raw).hexdigest(),"archive_bytes":len(raw),
            "rows_scanned":line_count,"subjects":len(rows),
            "province_subjects":sum(r["scope_kind"]=="ADMIN_REFERENCE_ONLY" for r in rows),
            "states":dict(Counter(r["state"] for r in rows)),
            "matched_subjects":sum(r["match_count"]>0 for r in rows),
            "candidate_associations":sum(len(r["candidates"]) for r in rows),
            "rows":rows,"publication_authorized":False,"verified":0,"published":0,
            "score_delta":0}

def fetch():
    from public_apis import NoRedirectPublicAPI
    request=urllib.request.Request(URL,headers={"User-Agent":"HDVIA-QA/1.0 (+https://hdvia.vn; bounded country export review)",
                                                  "Accept":"application/zip"})
    with urllib.request.build_opener(NoRedirectPublicAPI()).open(request,timeout=12) as response:
        require(response.status==200 and response.geturl()==URL,"Unexpected export response")
        raw=response.read(MAX_ZIP+1)
    require(len(raw)<=MAX_ZIP,"Export size limit")
    return raw

def main():
    target=os.environ["SELFQA_TARGET_SHA"]
    require(target==subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
            and os.getenv("GITHUB_ACTIONS")=="true"
            and os.getenv("GITHUB_REPOSITORY")=="thanhhaitk01/hdvia"
            and os.getenv("GITHUB_EVENT_NAME")=="pull_request"
            and os.getenv("GITHUB_RUN_ATTEMPT")=="1"
            and os.getenv("HDVIA_AUTOMATION_STOP","0")=="0","Export lane not authorized")
    from provider_budget import provider_budget
    from selfqa_feedback_loop import offline
    with offline():
        wanted=subjects()
    result={"source_id":"geonames_country_export_vn","subjects":len(wanted),
            "state":"EXPORT_UNAVAILABLE_OR_INVALID","verified":0,"published":0,
            "score_delta":0,"publication_authorized":False}
    # Only one fixed-source request; failures are observable, never retried.
    try:
        with provider_budget(15):
            raw=fetch()
        with offline():
            result={**parse(raw,wanted,today=date.today()),"state":"REFERENCE_REVIEW_REQUIRED"}
    except (OSError,ValueError,TypeError,zipfile.BadZipFile,RuntimeError) as exc:
        result["failure_type"]=type(exc).__name__
    result.update(target_sha=target,checked_at=datetime.now(timezone.utc).isoformat(),
                  external_calls=1,paid_ai_calls=0,production_writes=0)
    Path("qa-results/geonames-export-review.json").write_bytes(json_bytes(result))
    print("GEONAMES_EXPORT_REVIEW "+json.dumps({k:v for k,v in result.items() if k!="rows"},ensure_ascii=False))

if __name__=="__main__":
    main()
