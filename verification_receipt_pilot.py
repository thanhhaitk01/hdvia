"""Internal synthetic verification receipt: VC-inspired expiry and revocation.
Not W3C VC serialization, external identity proof, or a permission-grant API.
An independent trusted key and live approved registry are required for use.
"""
from knowledge_integrity import record_bytes
from cryptography.exceptions import InvalidSignature
import re

POLICY="HDVIA_INTERNAL_VERIFICATION_RECEIPT_QA_V1"

def candidate(subject,issuer,serial,issued,expires):
    for value in (subject,issuer,serial):
        if not isinstance(value,str) or not re.fullmatch(r"qa:[a-z0-9_-]{1,60}",value):
            raise ValueError("Synthetic identifiers only")
    if type(issued) is not int or type(expires) is not int or not 0<expires-issued<=86400:
        raise ValueError("Invalid validity window")
    return {"policy":POLICY,"subject":subject,"issuer":issuer,"serial":serial,
            "issued":issued,"expires":expires,"scope":"SYNTHETIC_REVIEW_ONLY",
            "role_grant":False,"identity_verified":False}

def inspect(receipt,signature,*,trusted_key,expected_subject,expected_issuer,now,revoked):
    try:
        rebuilt=candidate(receipt["subject"],receipt["issuer"],receipt["serial"],receipt["issued"],receipt["expires"])
        if (receipt!=rebuilt or receipt["subject"]!=expected_subject or receipt["issuer"]!=expected_issuer
                or type(now) is not int or not receipt["issued"]<=now<receipt["expires"]
                or not isinstance(revoked,frozenset) or receipt["serial"] in revoked
                or not isinstance(signature,bytes) or len(signature)!=64):
            return "HOLD"
        trusted_key.verify(signature,record_bytes(receipt))
        return "VALID_SYNTHETIC_RECEIPT_ONLY"
    except (KeyError,ValueError,TypeError,AttributeError,InvalidSignature):
        return "HOLD"
