"""QA-only admission model for a future protected Preview controller.

No deploy/API calls. A receipt must first be pinned by a separately reviewed
controller and protected environment; shape/hash validation is not approval.
"""
from copy import deepcopy
import hashlib
from pathlib import Path
import re
import subprocess

from basemap_private_bundle import BUNDLE_PATH, MAX_PACK, verified_bundle
from basemap_provider import MANIFEST, MANIFEST_BYTES, REVIEW_FIELDS, read_manifest
from map_release import read_release_json

PIN=re.compile(r"[a-f0-9]{64}")
SHA=re.compile(r"[a-f0-9]{40}")
# Known raw snapshots fail geography review. Do not silently promote them.
REFERENCE_SOURCE_SHA={
 "2096f47ec3abe1d17e749e9fbc53b4462e740f85de0bc97b5a9f6fd45ae59635",
 "584162cf61013d1121cf6566177d1d39c5a4e363bff07ecfecc7ff3a08294f5e",
}


class PackagingHold(ValueError):
    pass


def require(ok,message):
    if not ok:
        raise PackagingHold(message)


def read_bound(path,maximum):
    require(path.is_file() and not path.is_symlink(),"Artifact must be a regular file")
    with path.open("rb") as f:
        raw=f.read(maximum+1)
    require(0<len(raw)<=maximum,"Artifact outside size limit")
    return raw


def append_reviewed_map(*,source,files,contents,artifact_root,receipt_path,expected_receipt_sha,candidate):
    """Produce a new upload manifest in memory; never write to source checkout."""
    source=Path(source).resolve()
    root=Path(artifact_root).resolve()
    require(not root.is_relative_to(source),"Artifacts must be staged outside the checkout")
    require(isinstance(candidate,str) and SHA.fullmatch(candidate),"Invalid candidate")
    actual=subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip()
    require(actual==candidate,"Wrong candidate checkout")
    require(not subprocess.check_output(["git","-C",str(source),"status","--porcelain"]),"Dirty candidate checkout")
    require(isinstance(expected_receipt_sha,str) and PIN.fullmatch(expected_receipt_sha),"Missing independent receipt pin")
    receipt=Path(receipt_path)
    require(receipt.resolve().is_relative_to(root),"Review receipt outside staged directory")
    raw_receipt=read_bound(receipt,64*1024)
    require(hashlib.sha256(raw_receipt).hexdigest()==expected_receipt_sha,"Receipt digest mismatch")
    try:
        r=read_release_json(raw_receipt)
        require(r["status"]=="APPROVED_PRIVATE_MAP_PREVIEW" and r["candidate"]==candidate,"No exact Preview review")
        source_sha=r["source_sha256"]
        require(isinstance(source_sha,str) and PIN.fullmatch(source_sha) and source_sha not in REFERENCE_SOURCE_SHA,
                "Reference source is not eligible for publishing")
        require(all(PIN.fullmatch(r[k]) for k in ("bundle_sha256","manifest_sha256")),"Missing artifact digests")
        require(set(r["reviews"])==REVIEW_FIELDS,"Incomplete review fields")
        for review in r["reviews"].values():
            require(review["status"]=="PASS" and isinstance(review["reviewer"],str) and review["reviewer"].strip()
                    and isinstance(review["evidence"],str) and review["evidence"].strip(),"Missing review evidence")
    except (KeyError,TypeError,AttributeError,ValueError) as exc:
        if isinstance(exc,PackagingHold):raise
        raise PackagingHold("Invalid review receipt") from None

    result=deepcopy(files); output=dict(contents)
    selected={x["file"] for x in result}
    tracked=set(subprocess.check_output(["git","-C",str(source),"ls-files","-z"]).decode().split("\0"))
    for path in (MANIFEST,BUNDLE_PATH):
        require(path not in selected and path not in tracked and not (source/path).exists(),
                "Collision with checked-in map artifact")
        staged=root/path
        require(staged.resolve().is_relative_to(root),"Staged artifact escaped its directory")
    mraw=read_bound(root/MANIFEST,MANIFEST_BYTES)
    braw=read_bound(root/BUNDLE_PATH,MAX_PACK)
    require(hashlib.sha256(mraw).hexdigest()==r["manifest_sha256"] and
            hashlib.sha256(braw).hexdigest()==r["bundle_sha256"],"Map artifact digest mismatch")
    parsed=read_manifest(str(root),r["manifest_sha256"])
    require(parsed is not None and parsed.private_bundle_sha256==r["bundle_sha256"],"Manifest/bundle contract rejected")
    require(verified_bundle(str(root),r["bundle_sha256"]),"Invalid private package")
    for path,body in ((MANIFEST,mraw),(BUNDLE_PATH,braw)):
        digest=hashlib.sha1(body).hexdigest()
        result.append({"file":path,"size":len(body),"sha":digest})
        output[digest]=body
    return result,output
