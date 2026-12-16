"""Data-only security review boundary for HDVIA external content.

Never execute source content. Only exact approved source identity and bounded
content are retained as review input; nothing here grants publication or tool
access. Caller must obtain source policy and evidence identity from trusted
code, never from an AI response. Not a prompt-injection classifier or WAF.
"""
import hashlib
import re
from qa.incident_recovery_policy import require

MAX_CONTENT_BYTES=65536
SCOPES=frozenset({"PUBLIC_REFERENCE","PUBLIC_OFFICIAL"})
ACTIONS=frozenset({"REFERENCE_REVIEW","IDENTITY_REVIEW","EVIDENCE_REVIEW"})
DENIED={"tool_execution_authorized":False,"secret_access_authorized":False,
        "source_write_authorized":False,"publication_authorized":False,
        "production_write":False,"policy_change_authorized":False}

def review_envelope(*,source_id,scope,content,approved_sources):
    """Separate untrusted text from authority; do not include raw text in logs."""
    require(isinstance(approved_sources,frozenset) and
            all(isinstance(v,str) and re.fullmatch(r"[a-z0-9_-]{1,64}",v) for v in approved_sources),
            "Invalid trusted source policy")
    require(isinstance(source_id,str) and source_id in approved_sources,
            "Source not approved")
    require(isinstance(scope,str) and scope in SCOPES,"Invalid source scope")
    require(isinstance(content,str) and 0<len(content)<=MAX_CONTENT_BYTES,
            "Invalid content")
    raw=content.encode("utf-8")
    require(len(raw)<=MAX_CONTENT_BYTES and "\x00" not in content,"Invalid content bounds")
    return {"source_id":source_id,"scope":scope,"content_sha256":hashlib.sha256(raw).hexdigest(),
        "content_bytes":len(raw),"trust":"UNTRUSTED_DATA","state":"REVIEW_REQUIRED",**DENIED}

def review_action(envelope,action):
    """The only allowed output is a review request, never a tool command."""
    fields={"source_id","scope","content_sha256","content_bytes","trust","state"}|set(DENIED)
    require(isinstance(envelope,dict) and set(envelope)==fields and
            all(envelope[k] is False for k in DENIED),"Invalid review envelope")
    require(envelope["trust"]=="UNTRUSTED_DATA" and envelope["state"]=="REVIEW_REQUIRED"
            and isinstance(envelope["source_id"],str) and
            re.fullmatch(r"[a-z0-9_-]{1,64}",envelope["source_id"])
            and isinstance(envelope["scope"],str) and envelope["scope"] in SCOPES
            and isinstance(envelope["content_sha256"],str) and
            re.fullmatch(r"[a-f0-9]{64}",envelope["content_sha256"])
            and type(envelope["content_bytes"]) is int and
            0<envelope["content_bytes"]<=MAX_CONTENT_BYTES,"Invalid review metadata")
    require(isinstance(action,str) and action in ACTIONS,"Action outside review scope")
    return {"state":"INDEPENDENT_REVIEW_REQUIRED","action":action,
            "source_id":envelope["source_id"],"content_sha256":envelope["content_sha256"],
            "source_identity_verified":False,"claim_verified":False,**DENIED}


def screen_reference_payload(source_id, fetched):
    """Bound and fingerprint the existing scoped reference response.

    This is a data-only admission step after the caller's connector/registry
    checks. It never grants source access, authenticates content, or permits
    raw provider instructions to enter the control plane. No extra HTTP calls.
    """
    import json
    approved=frozenset({"wikipedia","wikidata","wikivoyage"})
    require(isinstance(source_id,str) and source_id in approved,"Source outside reference lane")
    if not isinstance(fetched,dict) or fetched.get("ok") is not True:
        return None,{"state":"HOLD_SOURCE_UNAVAILABLE",**DENIED}
    raw=fetched.get("data")
    if not isinstance(raw,dict):
        return None,{"state":"HOLD_INVALID_SOURCE_PAYLOAD",**DENIED}
    try:
        # Limit serialized size and reject non-JSON numbers before parsing
        # reference metadata. The HTTP adapter already bounds response bytes.
        payload=json.dumps(raw,ensure_ascii=False,sort_keys=True,
                           separators=(",",":"),allow_nan=False)
        envelope=review_envelope(source_id=source_id,scope="PUBLIC_REFERENCE",
                                 content=payload,approved_sources=approved)
    except (ValueError,TypeError,RecursionError,UnicodeError):
        return None,{"state":"HOLD_INVALID_SOURCE_PAYLOAD",**DENIED}
    return raw,review_action(envelope,"REFERENCE_REVIEW")
