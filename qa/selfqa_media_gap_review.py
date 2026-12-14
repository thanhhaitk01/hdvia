"""Read-only media gap review. Metadata is not pixel proof or freshness."""
import json
import os
from collections import Counter
from pathlib import Path
from selfqa_research_queue import digest, json_bytes, require
from selfqa_feedback_loop import offline

def media_cases(handoff, report_raw, target):
    """Join the sealed report to the handoff using the existing case ID contract."""
    require(digest(report_raw)==handoff["report_sha256"],"Self-QA report digest mismatch")
    report=json.loads(report_raw)
    require(report["target_sha"]==target==handoff["target_sha"]==handoff["checkout_sha"],"Report target mismatch")
    require(report["questions_evaluated"]==handoff["evaluated"]==300 and
            report["passed"]==handoff["passed"] and
            len(report["failures"])==report["failed"]==handoff["failed"],"Report inventory mismatch")
    source={}
    for r in report["failures"]:
        if r["evidence_layer"]!="MEDIA_REVIEW":
            continue
        subject,domain,question=r["entity_name"],r["expected_domain"],r["query"]
        case_id=digest(json.dumps([subject,domain,question],ensure_ascii=False).encode())
        require(case_id not in source and r["ok"] is False and 0<len(question)<=1500,"Invalid or duplicate media case")
        source[case_id]=r
    cases=[r for r in handoff["cases"] if r["lane"]=="HOLD_IMAGE_IDENTITY_VERIFICATION"]
    require(len(cases)==len(source)==handoff["lanes"].get("HOLD_IMAGE_IDENTITY_VERIFICATION",0)
            and len({c["case_id"] for c in cases})==len(cases),"Media inventory mismatch")
    joined=[]
    for c in cases:
        r=source.get(c["case_id"])
        require(r is not None and c["subject"]==r["entity_name"] and
                c["domain"]==r["expected_domain"] and c["layer"]==r["evidence_layer"] and
                c["failures"]==r["failures"],"Media case/report mismatch")
        joined.append({**c,"question":r["query"]})
    return joined

def run():
    root = Path("qa-results")
    raw = (root/"selfqa-handoff.json").read_bytes()
    handoff = json.loads(raw)
    target = os.environ["SELFQA_TARGET_SHA"]
    require(digest(raw)==os.environ["HANDOFF_SHA"],"Handoff mismatch")
    require(target==handoff["target_sha"]==handoff["checkout_sha"],"Target mismatch")
    report_raw=Path("data/self_qa/latest_report.json").read_bytes()
    cases=media_cases(handoff, report_raw, target)
    index_raw=Path("data/warehouse/media_index.json").read_bytes()
    with offline():
        from knowledge_recognition import recognize, normalize
        from media_warehouse import load_index, media_is_publishable, pixel_verification_passes, review_reasons, commons_file_key, retained_original_integrity, media_duplicate_review
        from media_defaults import media_for_slug
        records=load_index()["records"]
        require(records==json.loads(index_raw)["records"],"Media index mismatch")
        require(len({r["media_id"] for r in records})==len(records),"Duplicate media ID")
        duplicate_review=media_duplicate_review(records)
        audit=[]
        for r in records:
            issues=review_reasons(r)
            if not r.get("artist") and "ATTRIBUTION_REVIEW_REQUIRED" not in issues:
                issues.append("ATTRIBUTION_REVIEW_REQUIRED")
            audit.append({"media_id":r["media_id"],"entity_id":r.get("entity_id"),
                          "entity_name":r.get("entity_name"),"status":r.get("status"),
                          "license":r.get("license"),"source_url":r.get("source_url"),
                          "pixel_gate":pixel_verification_passes(r),
                          "warehouse_gate":media_is_publishable(r),"issues":issues,
                          "retained_original_integrity":retained_original_integrity(r)})
        # Distinguish source-preview reviews from original-file verification.
        # Deduplicate source-file leads; dates are evidence metadata, not freshness.
        reference_reviews=[r for r in records if isinstance(r.get("manual_source_review"),dict)
                           and r["manual_source_review"].get("status")=="REVIEWED_REFERENCE_ONLY"]
        unique_reference_files={commons_file_key(r.get("source_url")) or r.get("source_url")
                                for r in reference_reviews}
        subject_review={}
        for subject in sorted({c["subject"] for c in cases}):
            rec=recognize(subject)
            entities=rec["entities"]
            unique=len(entities)==1 and rec["status"]=="RECOGNIZED" and not rec["ambiguities"] and not rec["unresolved_specific"]
            entity=entities[0] if unique else {}
            eid=entity.get("entity_id")
            slug=(entity.get("catalog") or {}).get("slug") or (eid[4:] if isinstance(eid,str) and eid.startswith("dst:") else None)
            curated=media_for_slug(slug) if slug else {}
            # Exact identity, not similar name or a nearby attraction, is
            # required for an eligible lead. Name matches remain review leads.
            exact=[r for r in audit if eid and r["entity_id"]==eid]
            names=[r for r in audit if normalize(r["entity_name"])==normalize(subject) and r not in exact]
            subject_review[subject]={"recognized_id":eid,"recognition_status":rec["status"],
                "exact_id_records":exact,"name_only_or_external_id_leads":names,
                "curated_metadata_lead":curated or None,
                "decision":"HOLD_PIXEL_IDENTITY_RIGHTS_AND_FRESHNESS_REVIEW",
                "publication_approved":False}
        output=[]
        for c in cases:
            query=normalize(c["question"],fold=True)
            kind=("AUDIT_WRONG_OR_UNSOURCED" if "gan sai" in query or "loai bo" in query else
                  "LATEST_MEDIA" if "cap nhat nhat" in query else "REPRESENTATIVE_MEDIA")
            output.append({"case_id":c["case_id"],"subject":c["subject"],"question":c["question"],
                           "kind":kind,"decision":subject_review[c["subject"]]["decision"],
                           "publication_approved":False,"verified":False})
    report={"policy":"SELFQA_MEDIA_READ_ONLY_DIAGNOSTIC","target_sha":target,
            "handoff_sha256":digest(raw),"report_sha256":digest(report_raw),"media_index_sha256":digest(index_raw),
            "warehouse_total":len(audit),"warehouse_gate_pass":sum(r["warehouse_gate"] for r in audit),
            "duplicate_review":duplicate_review,
            "manual_reference_review_records":len(reference_reviews),
            "manual_reference_review_unique_files":len(unique_reference_files),
            "manual_reference_reviews_are_pixel_approval":False,
            "retained_original_integrity_records":sum(r["retained_original_integrity"] for r in audit),
            "retained_integrity_is_publication_approval":False,
            "issue_counts":dict(Counter(x for r in audit for x in r["issues"])),
            "case_counts":dict(Counter(r["kind"] for r in output)),
            "cases_total":len(output),"subjects_total":len(subject_review),
            "curated_lead_subjects":sum(bool(r["curated_metadata_lead"]) for r in subject_review.values()),
            "exact_id_lead_subjects":sum(bool(r["exact_id_records"]) for r in subject_review.values()),
            "subjects":subject_review,"warehouse_audit":audit,"cases":output,
            "external_calls":0,"pixel_checks_performed":0,"verified":0,"published":0,"retested":0,
            "formal_acceptance":"LOCKED"}
    (root/"selfqa-media-gap-review.json").write_bytes(json_bytes(report))
    print("SELFQA_MEDIA_DUPLICATE_REVIEW " + json.dumps({**{k:v for k,v in duplicate_review.items() if k not in ("source_file_groups","byte_hash_groups")},"source_file_group_count":len(duplicate_review["source_file_groups"]),"byte_hash_group_count":len(duplicate_review["byte_hash_groups"])}))
    print("SELFQA_MEDIA_GAP_REVIEW "+json.dumps({k:v for k,v in report.items() if k not in ("subjects","warehouse_audit","cases","duplicate_review")}))
if __name__=="__main__":
    run()
