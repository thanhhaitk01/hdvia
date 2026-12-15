"""Authority-scoped metadata review; separate from claim publication.

Only the repository's fixed publisher register and validated retained rows
participate. A domain name or caller-supplied approval is not evidence.
"""
from datetime import date
import re
from collections import Counter
from knowledge_integrity import record_bytes, content_digest, merkle_root, inclusion_proof, verify_inclusion

SOURCE="https://dsvh.gov.vn/danh-muc-di-san-van-hoa-phi-vat-the-quoc-gia-1789"
DOMAINS={"HISTORY","CULTURE","TOURISM","GUIDE","RELIGION","FESTIVAL"}
POLICY="OFFICIAL_AUTHORITY_METADATA_FAST_LANE_V1"


def _accept(row, entity_id):
    if (row.get("source_url")!=SOURCE or row.get("source_read") is not True
            or row.get("designation_type")!="national_intangible_heritage"
            or entity_id not in row.get("historical_scope_ids",[])+row.get("successor_entity_ids",[])
            or row.get("publication_authorized") is not False):
        return None
    fields=("record_id","subject","decision_number","decision_date","source_row_label","checked_on")
    if any(not isinstance(row.get(k),str) or not row[k].strip() or len(row[k])>300 for k in fields):
        return None
    if not re.fullmatch(r"[0-9]{1,6}/QĐ-BVHTTDL",row["decision_number"]):
        return None
    try:
        issued=date.fromisoformat(row["decision_date"])
        checked=date.fromisoformat(row["checked_on"])
        if not date(1990,1,1)<=issued<=checked<=date.today():
            return None
    except ValueError:
        return None
    if row.get("status") in {"REVOKED","REJECTED","EXPIRED"}:
        return None
    metadata={k:row[k] for k in fields}
    metadata["source_url"]=SOURCE
    return {"policy":POLICY,"metadata":metadata,
            "metadata_sha256":content_digest(record_bytes(metadata)),
            "status":"PRIMARY_AUTHORITY_FIELDS_ACCEPTED",
            "second_publisher_required_for_metadata":False,
            "manual_metadata_review_required":False,
            "scope":"PUBLISHER_RECORDED_DESIGNATION_ONLY",
            "requested_scope_entity_id":entity_id,
            "exact_subject_mapping_verified":False,
            "current_status_verified":False,
            "claim_verified":False,"publication_authorized":False}


def catalogue_depth_candidates(state, entity_id, topic_id):
    """Route exact publisher category fields, never infer customs or beliefs.

    The register may state a combined customs/beliefs category; that alone
    cannot establish a specific religious practice. Keep it as a lead.
    """
    from official_heritage_catalogue import SOURCE as REGISTER, _territory
    from datetime import datetime
    if (state.get("source_url")!=REGISTER or state.get("status")!="REFERENCE_REVIEW_REQUIRED"
            or state.get("publication_authorized") is not False
            or not re.fullmatch(r"[0-9a-f]{64}",str(state.get("source_sha256","")))):
        return []
    try:
        checked=datetime.fromisoformat(state["checked_at"])
        if checked.tzinfo is None or checked.date()>date.today():
            return []
    except (KeyError,ValueError,TypeError):
        return []
    wanted={"topic:18/customs":"CUSTOM","topic:20":"CUSTOM","topic:25":"CRAFT"}.get(topic_id)
    if wanted is None:
        return []
    out=[]
    for row in state.get("records",[]):
        if (not isinstance(row,dict) or row.get("source_url")!=REGISTER
                or row.get("source_read") is not True or row.get("publication_authorized") is not False
                or row.get("research_kind")!=wanted or entity_id not in row.get("successor_entity_ids",[])
                or (row.get("field_quality") or {}).get("issues")):
            continue
        try:
            issued=date.fromisoformat(row["decision_date"])
            historical,current=_territory(row["publisher_territory"],issued)
            if issued>checked.date() or historical!=row["historical_scope_ids"] or current!=row["successor_entity_ids"]:
                continue
            fields={k:row[k] for k in ("record_id","subject","decision_number","decision_date",
                   "publisher_category","publisher_territory","source_locator","source_url")}
            if not re.fullmatch(r"[0-9]{1,6}/QĐ-BVHTTDL",fields["decision_number"]):
                continue
        except (KeyError,ValueError,TypeError):
            continue
        out.append({"entity_id":entity_id,"topic_id":topic_id,"metadata":fields,
                    "metadata_sha256":content_digest(record_bytes(fields)),
                    "source_snapshot_sha256":state["source_sha256"],
                    "status":"PRIMARY_REGISTER_FIELDS_ACCEPTED_TOPIC_REVIEW_REQUIRED",
                    "category_scope":"PUBLISHER_CATEGORY_NOT_FULL_TOPIC_ANSWER",
                    "claim_verified":False,"publication_authorized":False})
    return out


def review_task(task):
    """Re-read fixed retained source data, never trust a caller's evidence list."""
    entity_id=task.get("entity_id")
    domain=str(task.get("domain") or "").upper()
    report={"policy":POLICY,"accepted_metadata_count":0,"held_metadata_count":0,
            "receipts":[],"external_calls":0,"claim_verified":False,
            "publication_authorized":False,
            "remaining_checks":["EXACT_CLAIM_SCOPE","CURRENT_VALIDITY_WHEN_REQUIRED",
                                "CONFLICTS_AND_WITHDRAWALS","REUSE_AND_PUBLICATION_POLICY"]}
    # Exact manually reviewed craft metadata remains usable when the live
    # registry connector is held. No fresh request or permission is inferred.
    from reviewed_official_register_metadata import retained_metadata, retained_candidate_metadata
    try:
        retained=retained_metadata(task)
        candidates=retained_candidate_metadata(task)
    except (OSError,ValueError,KeyError,TypeError):
        retained=[]
        candidates=[]
    report["retained_scoped_metadata_count"]=len(retained)
    report["retained_scoped_metadata"]=retained
    report["retained_candidate_metadata_count"]=len(candidates)
    report["retained_candidate_metadata"]=candidates
    # Exact craft tasks have the same evidence lane whether their public
    # intent is ECONOMY or CULTURE. General economy remains unchanged.
    lookup_domain="CULTURE" if domain=="ECONOMY" and task.get("topic_id")=="topic:25" else domain
    if not isinstance(entity_id,str) or lookup_domain not in DOMAINS:
        return report
    from national_heritage_designations import reference_leads
    try:
        rows=reference_leads(entity_id,lookup_domain)
    except (OSError,ValueError,KeyError,TypeError):
        return {**report,"status":"HOLD_SOURCE_SNAPSHOT_INVALID"}
    accepted=[r for row in rows if (r:=_accept(row,entity_id)) is not None]
    # Conflicting records sharing a publisher row locator must not be
    # automatically selected. The fixed inventory disambiguates known labels.
    labels=Counter(r["metadata"]["source_row_label"] for r in accepted)
    accepted=[r for r in accepted if labels[r["metadata"]["source_row_label"]]==1]
    # Bind the bounded handoff, including its exact requested geography.
    # A local Merkle root detects changes against the same snapshot; it is
    # not an independently signed source or proof of factual correctness.
    handoff=accepted[:12]
    root=merkle_root(handoff)
    for i,receipt in enumerate(handoff):
        proof=inclusion_proof(handoff,i)
        if not verify_inclusion(receipt,index=i,count=len(handoff),proof=proof,trusted_root=root):
            raise ValueError("Authority handoff integrity mismatch")
    from official_heritage_catalogue import load as load_catalogue
    try:
        state=load_catalogue()
        topic=task.get("topic_id")
        depth=catalogue_depth_candidates(state,entity_id,topic)
    except (OSError,ValueError,KeyError,TypeError):
        depth=[]
    return {**report,"accepted_metadata_count":len(accepted),
            "depth_candidate_count":len(depth),"depth_candidates":depth[:12],
            "integrity":{"merkle_root":root,"record_count":len(handoff),
                         "scope":"BOUNDED_AUTHORITY_METADATA_HANDOFF",
                         "root_authentication":"LOCAL_SELF_CHECK_ONLY",
                         "publication_authorized":False},
            "held_metadata_count":len(rows)-len(accepted),
            "receipts":handoff,"receipt_limit":12,
            "status":"SCOPED_METADATA_REVIEW_COMPLETE" if accepted else "NO_ELIGIBLE_OFFICIAL_METADATA"}
