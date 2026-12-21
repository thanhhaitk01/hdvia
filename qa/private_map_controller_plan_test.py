"""Run only with the known immutable controller in a secret-free QA job."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from unittest.mock import patch

from qa.basemap_fixture import review_document, write_manifest
from qa.private_pack_admission import PackagingHold, REFERENCE_SOURCE_SHA
from qa.private_map_controller_plan import plan, verify_plan_receipt
from basemap_private_bundle import BUNDLE_PATH, FORMAT
from basemap_provider import MANIFEST, REVIEW_FIELDS


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()


def pin(raw):
    return hashlib.sha256(raw).hexdigest()


def record(label):
    cases.append(label)
    print("PASS",label,flush=True)


def deny(label,call):
    try:
        call()
    except (PackagingHold,controller.Hold):
        record(label)
    else:
        raise AssertionError(label)


cases=[]
root=Path.cwd().resolve()
spec=importlib.util.spec_from_file_location("pinned_controller",Path(sys.argv[1]).resolve())
controller=importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)
controller.SHA,controller.TREE=git(root,"rev-parse","HEAD","HEAD^{tree}").splitlines()
guard={"repository_stop":"1","basemap_stop":"1"}

with patch.object(controller,"vercel_api",side_effect=AssertionError("NO network or deployment")), tempfile.TemporaryDirectory() as t:
    stage=Path(t)
    base,contents=plan(controller,root,**guard)
    assert base["meta"]["hdviaMapAdmission"]=="NONE_STOPPED"
    assert not {BUNDLE_PATH,MANIFEST}&{f["file"] for f in base["files"]}
    record("actual candidate tree without map, STOP stays 1")
    deny("automation STOP 0 denied",lambda:plan(controller,root,**(guard|{"repository_stop":"0"})))
    deny("map STOP 0 denied",lambda:plan(controller,root,**(guard|{"basemap_stop":"0"})))
    deny("partial receipt config denied",lambda:plan(controller,root,**guard,review_root=stage))
    with patch.object(controller,"TREE","0"*40):
        deny("wrong candidate tree denied",lambda:plan(controller,root,**guard))
    pack=stage/BUNDLE_PATH;pack.parent.mkdir(parents=True)
    with sqlite3.connect(pack) as db:
        db.executescript("CREATE TABLE metadata(format TEXT);CREATE TABLE blobs(id INTEGER PRIMARY KEY,encoding TEXT,raw_size INTEGER,raw_sha TEXT,payload BLOB);CREATE TABLE resources(path TEXT PRIMARY KEY,content_type TEXT,blob_id INTEGER);")
        db.execute("INSERT INTO metadata VALUES (?)",(FORMAT,))
        blob=b"synthetic QA only"
        bid=db.execute("INSERT INTO blobs(encoding,raw_size,raw_sha,payload) VALUES ('identity',?,?,?)",(len(blob),pin(blob),blob)).lastrowid
        db.execute("INSERT INTO resources VALUES ('/basemap/tiles/fixture/0/0/0.pbf','application/vnd.mapbox-vector-tile',?)",(bid,))
    pack_sha=pin(pack.read_bytes())
    doc=review_document();doc.update(delivery="private_bundle",private_bundle_sha256=pack_sha)
    _,manifest_pin=write_manifest(stage,doc)
    review={"status":"APPROVED_PRIVATE_MAP_PREVIEW","candidate":controller.SHA,"source_sha256":"f"*64,
            "bundle_sha256":pack_sha,"manifest_sha256":manifest_pin,
            "reviews":{k:{"status":"PASS","reviewer":"SYNTHETIC QA ONLY","evidence":"disposable test fixture"} for k in REVIEW_FIELDS}}
    receipt=stage/"review.json"
    def prepare(r=review,*,mp=manifest_pin,rp=None):
        raw=json.dumps(r,sort_keys=True).encode();receipt.write_bytes(raw)
        return plan(controller,root,**guard,review_root=stage,receipt_pin=rp or pin(raw),preview_manifest_pin=mp)
    deny("mismatched independent Preview manifest pin",lambda:prepare(mp="0"*64))
    deny("mismatched independent receipt pin",lambda:prepare(rp="0"*64))
    deny("reference source denied",lambda:prepare(review|{"source_sha256":sorted(REFERENCE_SOURCE_SHA)[0]}))
    payload,blobs=prepare()
    assert payload["meta"]["hdviaMapAdmission"]=="REVIEWED_PACK_STOPPED"
    assert payload["meta"]["hdviaMapManifestSHA256"]==manifest_pin and payload["meta"]["hdviaMapBundleSHA256"]==pack_sha
    assert len(payload["files"])==len(base["files"])+2
    assert set(f["file"] for f in payload["files"][-2:])=={MANIFEST,BUNDLE_PATH}
    assert all(hashlib.sha1(blobs[f["sha"]]).hexdigest()==f["sha"] for f in payload["files"][-2:])
    assert "target" not in payload and "alias" not in payload
    record("only two synthetic private files; metadata and hashes bound, no deploy")
    deployment={"id":"dpl_fixture","projectId":controller.PROJECT,"target":"preview","meta":payload["meta"]}
    verify_plan_receipt(controller,deployment,"dpl_fixture",payload)
    record("exact metadata verified")
    deny("wrong bundle metadata denied",lambda:verify_plan_receipt(controller,deployment|{"meta":payload["meta"]|{"hdviaMapBundleSHA256":"0"*64}},"dpl_fixture",payload))
    deny("production receipt denied",lambda:verify_plan_receipt(controller,deployment|{"target":"production"},"dpl_fixture",payload))
    # A real artifact cannot bypass admission via a tracked, ignored, or symlinked path.
    with tempfile.TemporaryDirectory() as d:
        mini=Path(d)
        git(mini,"init","-q");git(mini,"config","user.email","qa@example.invalid");git(mini,"config","user.name","HDVIA QA")
        for f in ("app.py","requirements.txt","release_identity.py"):
            (mini/f).write_text("fixture")
        (mini/"vercel.json").write_text(json.dumps({"git":{"deploymentEnabled":False}}))
        (mini/".vercelignore").write_text("*.sqlite\n")
        git(mini,"add",".");git(mini,"commit","-qm","base")
        def mini_plan():
            sha,tree=git(mini,"rev-parse","HEAD","HEAD^{tree}").splitlines()
            with patch.multiple(controller,SHA=sha,TREE=tree):
                return plan(controller,mini,**guard)
        bad=mini/BUNDLE_PATH;bad.parent.mkdir(parents=True)
        bad.write_bytes(b"wrong")
        deny("ignored untracked package denied",mini_plan)
        git(mini,"add","-f",BUNDLE_PATH);git(mini,"commit","-qm","tracked package")
        deny("tracked package denied even if excluded",mini_plan)
        bad.unlink();git(mini,"add","-u");git(mini,"commit","-qm","remove fixture")
        bad.symlink_to("missing")
        deny("dangling symlink package denied",mini_plan)
    saved=pack.read_bytes()
    pack.unlink()
    target=stage/"symlink-target.sqlite";target.write_bytes(saved)
    pack.symlink_to(target)
    deny("symlinked staged pack denied",prepare)
    pack.unlink();pack.write_bytes(saved+b"tamper")
    deny("tampered pack denied",prepare)

result={"status":"DRY_RUN_ONLY_NOT_DEPLOYED","checks":cases,"sha":controller.SHA,
        "tree":controller.TREE,"real_pack_admitted":False}
print("CONTROLLER_PLAN",json.dumps(result,sort_keys=True))
Path(sys.argv[2]).write_text(json.dumps(result,indent=2))
