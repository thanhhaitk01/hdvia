"""Read-only exact revision reconciliation for a reviewed release inventory.

Never merge an old file seed into the authoritative live ledger, revive a
withdrawal, overwrite a newer claim or equate matching data with acceptance.
This helper works on supplied records; it performs no DB or network calls.
"""
from collections import Counter
from knowledge_claims import validate_ledger_record,has_public_evidence,claim_revision
from knowledge_integrity import content_digest,record_bytes

def compare_inventory(expected,current, *, revocation_scope=None):
    def indexed(rows):
        result={}
        for row in rows:
            key=validate_ledger_record(row)
            if key in result:
                raise ValueError("Duplicate current inventory identity")
            result[key]=row
        return result
    wanted=indexed(expected)
    actual=indexed(current)
    details=[]
    for kid,row in sorted(wanted.items()):
        observed=actual.get(kid)
        if observed is None:
            state="MISSING_REVIEWED_REVISION"
        elif observed==row:
            state="EXACT"
        elif observed.get("status")=="REVOKED":
            state="REVOKED_PRESERVE"
        elif claim_revision(observed)>claim_revision(row):
            state="NEWER_REVISION_REVIEW"
        elif claim_revision(observed)<claim_revision(row):
            state="OLDER_REVISION_REVIEW"
        else:
            state="SAME_REVISION_CONFLICT_HOLD"
        details.append({"knowledge_id":kid,"expected_revision":claim_revision(row),
            "current_revision":claim_revision(observed) if observed else None,
            "state":state,"expected_sha256":content_digest(record_bytes(row)),
            "current_sha256":content_digest(record_bytes(observed)) if observed else None})
    counts=dict(Counter(r["state"] for r in details))
    report = {"expected_records":len(wanted),"current_records":len(actual),
            "expected_public_records":sum(has_public_evidence(r) for r in wanted.values()),
            "current_public_records":sum(has_public_evidence(r) for r in actual.values()),
            "extra_current_records_preserved":len(set(actual)-set(wanted)),
            "states":counts,"exact_expected":counts.get("EXACT",0),
            "all_expected_exact":bool(wanted) and counts.get("EXACT",0)==len(wanted),
            "details":details,"publication_authorized":False,
            "production_writes":0,"external_calls":0}
    if revocation_scope is not None:
        candidate_sha, (epoch, generation) = revocation_scope
        records = [
            {"knowledge_id": kid, "revision": claim_revision(row), "status": row["status"],
             "content_sha256": content_digest(record_bytes(row))}
            for kid, row in sorted(actual.items())
            if kid not in wanted and row["status"] == "REVOKED"
        ]
        report["outside_baseline_revoked_sha256"] = content_digest(record_bytes({
            "schema": "hdvia-qa-revoked-inventory-v1",
            "candidate_sha": candidate_sha,
            "epoch": str(epoch),
            "generation": generation,
            "records": records,
        }))
    return report
