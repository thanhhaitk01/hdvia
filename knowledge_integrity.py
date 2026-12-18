"""Read-only integrity primitives for existing HDVIA knowledge snapshots.

SHA-256 domain separation and tree shape follow RFC 9162 section 2.1.
Record serialization is HDVIA-specific, not an RFC 8785 implementation.
A root is useful only against an independently retained trusted reference.
No consensus, network, signature, identity, factual or publication approval.
"""
import hashlib
import json
import re

POLICY = "HDVIA_KNOWLEDGE_MERKLE_V1"


def record_bytes(row):
    if not isinstance(row, dict):
        raise ValueError("Expected a knowledge record")
    return json.dumps(row, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def content_digest(raw):
    if not isinstance(raw, bytes):
        raise ValueError("Expected exact content bytes")
    return hashlib.sha256(raw).hexdigest()


def _leaf(row):
    return hashlib.sha256(b"\x00" + record_bytes(row)).digest()


def _node(left, right):
    return hashlib.sha256(b"\x01" + left + right).digest()


def _split(n):
    return 1 << ((n - 1).bit_length() - 1)


def _root(leaves):
    if not leaves:
        return hashlib.sha256(b"").digest()
    if len(leaves) == 1:
        return leaves[0]
    k = _split(len(leaves))
    return _node(_root(leaves[:k]), _root(leaves[k:]))


def merkle_root(rows):
    """Commit to the exact order and multiplicity of records."""
    return _root([_leaf(row) for row in rows]).hex()


def inclusion_proof(rows, index):
    leaves = [_leaf(row) for row in rows]
    if type(index) is not int or not 0 <= index < len(leaves):
        raise ValueError("Invalid leaf index")
    def walk(items, i):
        if len(items) == 1:
            return []
        k = _split(len(items))
        if i < k:
            return walk(items[:k], i) + [_root(items[k:]).hex()]
        return walk(items[k:], i-k) + [_root(items[:k]).hex()]
    return walk(leaves, index)


def verify_inclusion(row, *, index, count, proof, trusted_root):
    """Verify a leaf using an externally supplied trusted root and tree size."""
    if (type(index) is not int or type(count) is not int or not 0 <= index < count
            or count > 2**63-1 or not isinstance(proof, list) or len(proof) > 63
            or not isinstance(trusted_root, str) or not re.fullmatch(r"[0-9a-f]{64}", trusted_root)
            or any(not isinstance(h,str) or not re.fullmatch(r"[0-9a-f]{64}",h) for h in proof)):
        return False
    try:
        leaf = _leaf(row)
        siblings = iter(bytes.fromhex(h) for h in proof)
        # Use recursive evaluation before consuming the sibling on either side.
        def calculate(i,n):
            if n == 1:
                return leaf
            k = _split(n)
            if i < k:
                child = calculate(i,k)
                return _node(child,next(siblings))
            child = calculate(i-k,n-k)
            return _node(next(siblings),child)
        result = calculate(index,count)
        return next(siblings,None) is None and result.hex() == trusted_root
    except (ValueError, TypeError, StopIteration, RecursionError):
        return False


def integrity_summary(rows):
    rows = tuple(rows)
    return {"policy":POLICY,"record_count":len(rows),
            "merkle_root":merkle_root(rows),
            "root_authentication":"NOT_SIGNED_REQUIRES_TRUSTED_REFERENCE",
            "factual_verified":False,"publication_authorized":False,
            "external_calls":0}
