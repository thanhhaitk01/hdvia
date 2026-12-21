"""Inspect the existing controller upload list and prove a staged map cannot be silently admitted."""
from pathlib import Path
from tempfile import TemporaryDirectory
from importlib.util import spec_from_file_location,module_from_spec
import hashlib,json,sqlite3,subprocess,sys
from qa.private_pack_admission import append_reviewed_map,PackagingHold,REFERENCE_SOURCE_SHA
from qa.basemap_fixture import review_document,write_manifest
from basemap_private_bundle import BUNDLE_PATH,FORMAT
from basemap_provider import MANIFEST,REVIEW_FIELDS,MANIFEST_BYTES

source=Path.cwd().resolve()
spec=spec_from_file_location("reviewed_controller",Path(sys.argv[1]).resolve())
controller=module_from_spec(spec);spec.loader.exec_module(controller)
candidate=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
controller.SHA=candidate   # dry-run identity generation ONLY; never call admit/main/vercel_api
files,contents=controller.source_files(source)
assert {x["file"] for x in files} >= {"app.py","basemap_private_bundle.py","basemap_provider.py","release_identity.py"}
assert not {BUNDLE_PATH,MANIFEST} & {x["file"] for x in files}
assert len([x for x in files if x["file"]==controller.IDENTITY_FILE])==1
size=sum(x["size"] for x in files)
cases=[]
def ok(s):cases.append(s);print("PASS",s,flush=True)
ok("actual tracked source list and one identity artifact")

with TemporaryDirectory(prefix="ignore-qa-") as t:
    root=Path(t)
    subprocess.run(["git","init","-q",str(root)],check=True)
    (root/".vercelignore").write_bytes((source/".vercelignore").read_bytes())
    for name in (BUNDLE_PATH,"data/maps/releases/other.sqlite","private.sqlite","sample.db"):
        f=root/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b"x")
    result=subprocess.check_output(["git","-C",str(root),"ls-files","--others","--ignored","--exclude-from=.vercelignore","-z"]).decode().split("\0")
    assert BUNDLE_PATH not in result and all(x in result for x in ("data/maps/releases/other.sqlite","private.sqlite","sample.db"))
ok("exact private map path allowlisted, all other fixture databases excluded")

with TemporaryDirectory(prefix="package-admission-qa-") as t:
    root=Path(t);pack=root/BUNDLE_PATH;pack.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(pack) as db:
        db.executescript("CREATE TABLE metadata(format TEXT);CREATE TABLE blobs(id INTEGER PRIMARY KEY,encoding TEXT,raw_size INTEGER,raw_sha TEXT,payload BLOB);CREATE TABLE resources(path TEXT PRIMARY KEY,content_type TEXT,blob_id INTEGER);")
        db.execute("INSERT INTO metadata VALUES (?)",(FORMAT,))
        blob=b"synthetic test only"
        bid=db.execute("INSERT INTO blobs(encoding,raw_size,raw_sha,payload) VALUES ('identity',?,?,?)",(len(blob),hashlib.sha256(blob).hexdigest(),blob)).lastrowid
        db.execute("INSERT INTO resources VALUES ('/basemap/tiles/fixture/0/0/0.pbf','application/vnd.mapbox-vector-tile',?)",(bid,))
    pack_sha=hashlib.sha256(pack.read_bytes()).hexdigest()
    doc=review_document();doc.update(delivery="private_bundle",private_bundle_sha256=pack_sha)
    _,manifest_sha=write_manifest(root,doc)
    receipt={"status":"APPROVED_PRIVATE_MAP_PREVIEW","candidate":candidate,"source_sha256":"f"*64,
             "manifest_sha256":manifest_sha,"bundle_sha256":pack_sha,
             "reviews":{k:{"status":"PASS","reviewer":"SYNTHETIC QA ONLY","evidence":"disposable fixture"} for k in REVIEW_FIELDS}}
    rpath=root/"review.json"
    def run(r,pin=None,input_files=files):
        data=json.dumps(r).encode();rpath.write_bytes(data)
        return append_reviewed_map(source=source,files=input_files,contents=contents,artifact_root=root,receipt_path=rpath,
                                   expected_receipt_sha=pin or hashlib.sha256(data).hexdigest(),candidate=candidate)
    def deny(name,r,**kwargs):
        try:run(r,**kwargs)
        except PackagingHold:ok(name)
        else:raise AssertionError(name)
    deny("reference status refused",receipt|{"status":"REFERENCE_ONLY"})
    for pin in sorted(REFERENCE_SOURCE_SHA):deny("known unapproved source hash refused",receipt|{"source_sha256":pin})
    deny("missing review refused",receipt|{"reviews":{}})
    deny("mismatched candidate refused",receipt|{"candidate":"0"*40})
    deny("receipt pin mismatch refused",receipt,pin="0"*64)
    deny("bundle digest mismatch refused",receipt|{"bundle_sha256":"0"*64})
    deny("existing path collision refused",receipt,input_files=files+[{"file":BUNDLE_PATH,"size":1,"sha":"0"*40}])
    out,raw=run(receipt)
    assert len(out)==len(files)+2 and set(x["file"] for x in out[-2:])=={BUNDLE_PATH,MANIFEST}
    assert all(hashlib.sha1(raw[x["sha"]]).hexdigest()==x["sha"] for x in out[-2:])
    assert not subprocess.check_output(["git","status","--porcelain"])
    ok("only synthetic fixture pair appended, exact SHA1 upload hashes, clean source")
    with pack.open("ab") as f:f.write(b"tamper")
    deny("tampered pack refused",receipt)
report={"status":"DRY_RUN_ONLY_NOT_DEPLOYED","candidate":candidate,"checks":cases,"selected_file_count":len(files),"selected_source_bytes":size,
        "selected_source_unique_upload_bytes":sum(len(x) for x in contents.values()),
        "reference_pack_size_used_for_estimate_only":43413504,"manifest_max_bytes":MANIFEST_BYTES,
        "limitations":["Receipt validation is not approval; actual reviewed controller and external approval required",
                       "Reference package blocked; successful append uses disposable synthetic fixture only",
                       "No Vercel network call, no actual build or upload"]}
Path(sys.argv[2]).write_text(json.dumps(report,indent=2))
print("PACKAGING_SOURCE_AUDIT",json.dumps(report))
