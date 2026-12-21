"""Review-only composition of immutable Preview controller and private pack admission.
Never sends a Vercel request; no credentials or deploy entry point.
"""
from pathlib import Path
import hashlib
import json
import os
import re

from basemap_private_bundle import BUNDLE_PATH
from basemap_provider import MANIFEST
from qa.private_pack_admission import append_reviewed_map, PackagingHold, require, PIN

RESERVED=(MANIFEST,BUNDLE_PATH)


def assert_no_checkout_pack(source, controller):
    tracked=set(os.fsdecode(p) for p in controller.git(source,"ls-files","-z").split(b"\0") if p)
    for relative in RESERVED:
        path=source/relative
        require(relative not in tracked and not os.path.lexists(path),
                "Private map artifacts must not be checked in or present in checkout")
        for parent in path.parents:
            if parent==source:
                break
            require(not parent.is_symlink(),"Symlinked map artifact directory")


def plan(controller, source, *, repository_stop, basemap_stop, review_root=None,
         receipt_pin=None, preview_manifest_pin=None):
    """Static plan; pins must come from independently reviewed config, never receipt itself."""
    root=Path(source).resolve()
    require(repository_stop=="1" and basemap_stop=="1","STOP must remain 1 for Preview")
    actual=controller.git(root,"rev-parse","HEAD","HEAD^{tree}").decode().splitlines()
    require(actual==[controller.SHA,controller.TREE],"Wrong candidate SHA or tree")
    assert_no_checkout_pack(root,controller)
    require(not controller.git(root,"status","--porcelain","--untracked-files=all"),"Dirty candidate checkout")
    cfg=json.loads((root/"vercel.json").read_text())
    require(cfg.get("git",{}).get("deploymentEnabled") is False and not cfg.get("crons"),
            "Git deployments and cron must stay disabled")
    files,contents=controller.source_files(root)
    require(not set(RESERVED)&{f["file"] for f in files},"Reserved paths in base upload list")
    metadata={"hdviaMapAdmission":"NONE_STOPPED"}
    if any(x is not None for x in (review_root,receipt_pin,preview_manifest_pin)):
        require(review_root is not None and isinstance(receipt_pin,str) and PIN.fullmatch(receipt_pin)
                and isinstance(preview_manifest_pin,str) and PIN.fullmatch(preview_manifest_pin),
                "Incomplete independent pack review configuration")
        stage=Path(review_root).resolve()
        receipt=stage/"review.json"
        for path in (receipt,*(stage/p for p in RESERVED)):
            require(path.resolve().is_relative_to(stage),"Staged path escaped directory")
            for part in (path,*path.parents):
                if part==stage:
                    break
                require(not part.is_symlink(),"Symlinked staged artifact")
        files,contents=append_reviewed_map(source=root,files=files,contents=contents,
            artifact_root=stage,receipt_path=receipt,expected_receipt_sha=receipt_pin,
            candidate=controller.SHA)
        mapping={f["file"]:f for f in files}
        manifest=contents[mapping[MANIFEST]["sha"]]
        bundle=contents[mapping[BUNDLE_PATH]["sha"]]
        require(hashlib.sha256(manifest).hexdigest()==preview_manifest_pin,
                "Manifest does not match independently reviewed Preview pin")
        metadata={"hdviaMapAdmission":"REVIEWED_PACK_STOPPED","hdviaMapReceiptSHA256":receipt_pin,
                  "hdviaMapManifestSHA256":preview_manifest_pin,
                  "hdviaMapBundleSHA256":hashlib.sha256(bundle).hexdigest()}
    assert_no_checkout_pack(root,controller)
    require(not controller.git(root,"status","--porcelain","--untracked-files=all"),"Checkout changed during plan")
    payload=controller.preview_payload(files)
    require(not any(k in payload for k in ("target","alias","gitSource","customEnvironmentId")),
            "Unexpected Preview deployment field")
    require(payload["meta"]["hdviaCandidateSHA"]==controller.SHA and
            payload["meta"]["hdviaCandidateTree"]==controller.TREE,"Wrong payload identity")
    payload["meta"].update(metadata)
    return payload,contents


def verify_plan_receipt(controller, deployment, deployment_id, plan_payload):
    controller.verify_deployment(deployment,deployment_id)
    expected=plan_payload["meta"]
    actual=deployment.get("meta") or {}
    require(all(actual.get(k)==v for k,v in expected.items()),"Reviewed map metadata changed")
