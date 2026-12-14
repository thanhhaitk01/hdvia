"""CI-only Ed25519 manifest proof with a disposable key."""
import json
import os
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from release_integrity_signature import manifest,sign_manifest,verify_manifest

def main():
    root=Path("performance-evidence")
    names=("knowledge-integrity.json","evidence-content-replay.json")
    artifacts={name:(root/name).read_bytes() for name in names}
    checkout=os.environ["GITHUB_SHA"]
    key=Ed25519PrivateKey.generate()
    value=manifest(checkout,artifacts)
    signature=sign_manifest(value,key)
    public=key.public_key()
    if not verify_manifest(value,signature,public,checkout=checkout,artifacts=artifacts):
        raise RuntimeError("Signature self-test failed")
    altered={**artifacts,names[0]:artifacts[names[0]]+b" "}
    if verify_manifest(value,signature,public,checkout=checkout,artifacts=altered):
        raise RuntimeError("Modified artifact accepted")
    result={"manifest":value,"signature":signature,"public_key_hex":public.public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex(),
            "key_trust":"DISPOSABLE_CI_SELF_TEST_NOT_TRUST_ANCHOR",
            "signature_verified_in_process":True,"modified_artifact_rejected":True,
            "release_authorized":False,"publication_authorized":False}
    (root/"signature-pilot.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("QA_SIGNATURE_PILOT "+json.dumps({k:v for k,v in result.items() if k not in {"signature","public_key_hex"}},sort_keys=True))

if __name__=="__main__":
    main()
