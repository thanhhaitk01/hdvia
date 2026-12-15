"""Bounded manual provenance recheck receipts, separate from answer delivery.

The packet records an actual human/assistant comparison with a public register.
Matching a retained receipt is not a new source fetch, legal approval,
independent second publisher, or verification of current locality boundaries.
"""
import json
from pathlib import Path
from knowledge_integrity import record_bytes,content_digest

PACKET=Path(__file__).resolve().parent.parent/"data/warehouse/manual_publisher_recheck_20261215.json"
SOURCE="https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789"

def audit(rows,packet=None):
    if packet is None:
        packet=json.loads(PACKET.read_text(encoding="utf8"))
    if (packet.get("schema")!="manual-publisher-recheck-v1"
            or packet.get("source_url")!=SOURCE
            or packet.get("checked_on")!="2026-12-15"
            or packet.get("method")!="MANUAL_PUBLIC_REGISTER_FIELD_COMPARISON"
            or packet.get("publication_authorized") is not False):
        raise ValueError("Invalid manual publisher recheck packet")
    checks=packet["records"]
    ids=[r["knowledge_id"] for r in checks]
    if len(ids)!=11 or len(set(ids))!=11 or len({n for r in checks for n in r["source_rows"]})!=13:
        raise ValueError("Invalid manual recheck scope")
    inventory={r["knowledge_id"]:r for r in rows}
    if len(inventory)!=len(rows):
        raise ValueError("Duplicate claim")
    details=[]
    for receipt in checks:
        current=inventory.get(receipt["knowledge_id"])
        matches=bool(current and current.get("revision")==receipt["revision"]
                     and current.get("value")==receipt["checked_claim_value"]
                     and current.get("sources")==[SOURCE]
                     and len(current.get("provenance") or [])==1
                     and current["provenance"][0].get("url")==SOURCE
                     and current["provenance"][0].get("locator")==receipt["checked_locator"])
        details.append({"knowledge_id":receipt["knowledge_id"],"revision":receipt["revision"],
                        "source_rows":receipt["source_rows"],
                        "state":"RETAINED_MANUAL_RECHECK_MATCH" if matches else "HOLD_CHANGED_OR_MISSING_REVISION"})
    return {"policy":"MANUAL_SOURCE_RECHECK_RECEIPT_AUDIT_ONLY",
            "packet_sha256":content_digest(record_bytes(packet)),
            "matched_claims":sum(r["state"]=="RETAINED_MANUAL_RECHECK_MATCH" for r in details),
            "reviewed_source_rows":13,"details":details,"independent_live_fetch":False,
            "current_geography_independently_verified":False,
            "other_claims_not_covered":len(set(inventory)-set(ids)),
            "publication_authorized":False,"production_writes":0,"new_verified_claims":0}
