"""Content identity for compact research candidates, not full documents.

The digest deliberately excludes source and entity metadata. Equal content
does not mean equal claims, independent sources, or authorization to retain
a full document. Existing evidence IDs and source bindings remain unchanged.
"""
from knowledge_integrity import record_bytes, content_digest

POLICY="HDVIA_COMPACT_EVIDENCE_CONTENT_V1"

def excerpt_bytes(value):
    return record_bytes({"policy":POLICY,"value":value})

def excerpt_digest(value):
    return content_digest(excerpt_bytes(value))

def valid_content_binding(row):
    # Historical records may lack a content binding; do not rewrite them.
    if "content_sha256" not in row:
        return True
    try:
        return ("value_excerpt" in row and
                row["content_sha256"]==excerpt_digest(row["value_excerpt"]))
    except (ValueError,TypeError,RecursionError):
        return False
