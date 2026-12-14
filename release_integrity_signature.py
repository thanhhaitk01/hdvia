"""Detached Ed25519 proof for an exact QA artifact manifest.

Caller supplies a trusted public key. Never trust a key carried by a receipt.
The signed manifest attests bytes and checkout only, not truth or release.
Private keys are never persisted here. This is not a credential issuer.
"""
import re
from knowledge_integrity import record_bytes,content_digest

POLICY="HDVIA_QA_MANIFEST_ED25519_V1"

def manifest(checkout,artifacts):
    if not isinstance(checkout,str) or not re.fullmatch(r"[0-9a-f]{40}",checkout):
        raise ValueError("Invalid checkout")
    if not isinstance(artifacts,dict) or not 1<=len(artifacts)<=16:
        raise ValueError("Invalid artifact set")
    result={}
    for name,raw in artifacts.items():
        if (not isinstance(name,str) or not re.fullmatch(r"[a-z0-9_-]{1,80}\.json",name)
                or not isinstance(raw,bytes) or len(raw)>2_000_000):
            raise ValueError("Invalid artifact")
        result[name]={"sha256":content_digest(raw),"bytes":len(raw)}
    return {"policy":POLICY,"checkout":checkout,"artifacts":result,"release_authorized":False}

def sign_manifest(value,private_key):
    return private_key.sign(record_bytes(value)).hex()

def verify_manifest(value,signature,public_key,*,checkout,artifacts):
    from cryptography.exceptions import InvalidSignature
    try:
        if (value!=manifest(checkout,artifacts) or not isinstance(signature,str)
                or not re.fullmatch(r"[0-9a-f]{128}",signature)):
            return False
        public_key.verify(bytes.fromhex(signature),record_bytes(value))
        return True
    except (InvalidSignature,ValueError,TypeError,AttributeError):
        return False
