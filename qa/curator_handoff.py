"""Offline preflight for independently curated stable questions.

Usage: python -m qa.curator_handoff < private_batch.json
Input is a list (up to 32) of {candidate, claim, cross_checks,
equivalent_questions, reviewed_fields, review_decision}. No network, SQL,
source approval or state transitions. Output metadata only. An existing
authorized curator must independently reopen and attest each source, then
lock and recheck the original candidate before using append_revision.
"""
import json
import sys
from urllib.parse import urlsplit

from curated_question_scope import RIGHTS, VERSION, binding, valid_contract
from knowledge_claims import requires_curator_review, public_source_url
from reviewed_question_recovery import reviewed_question_key

CHECKS = frozenset(("identity", "rights", "direct_publisher", "independent_check",
                    "no_conflict", "no_duplicate", "complete_answer", "wording"))


def prepare(item):
    candidate, row = item["candidate"], item["claim"]
    source = candidate["payload_json"]
    cid = int(candidate["id"])
    if (item.get("review_decision") != "APPROVE" or cid <= 0 or candidate.get("job_id") is not None
            or candidate.get("status") != "CANDIDATE" or source.get("status") != "CANDIDATE"
            or source.get("origin") not in ("national_practice", "van_manual_review")
            or not all(item["reviewed_fields"].get(k) is True for k in CHECKS)
            or source.get("rights_status") != RIGHTS or requires_curator_review(source)
            or any(source.get(k) for k in ("manual_hold","manual_review_required","reference_only",
                                            "review_required","synthetic","fixture_only","valid_to"))
            or source.get("import_authorized") is False
            or source.get("origin") == "van_manual_review" and source.get("publication_authorized") is not True):
        raise ValueError("HOLD_REVIEW")
    if (row["origin_candidate_ids"] != [cid] or row["revision"] != 1
            or row["entity_id"] != source["entity_id"] or row["topic_id"] != source["topic_id"]
            or row["entity"] != candidate["place"] or row["question"] != candidate["question"]
            or row["domain"] != candidate["domain"] or row["domain"] != source["domain"]
            or row["value"] != source["content"] or source["source_url"] not in row["sources"]):
        raise ValueError("HOLD_SCOPE")
    primary = {urlsplit(u).hostname for u in row["sources"]}
    if not any(public_source_url(c.get("url")) and urlsplit(c["url"]).hostname not in primary
               and c.get("independent") is True and str(c.get("scope") or "").strip()
               for c in item["cross_checks"]):
        raise ValueError("HOLD_CORROBORATION")
    forms = item["equivalent_questions"]
    review = dict(version=VERSION, complete=True, independently_checked=True,
                  equivalent_questions=forms, binding=binding(row, forms))
    if not valid_contract({**row, "answer_review": review}):
        raise ValueError("HOLD_EVIDENCE")
    return {"id": cid, "binding": review["binding"], "version": VERSION,
            "state": "READY_FOR_TRANSACTION_RECHECK", "publication_authorized": False}


def batch(items):
    if not isinstance(items, list) or not 1 <= len(items) <= 32:
        raise ValueError("HOLD_BATCH")
    seen, result = set(), []
    for i, item in enumerate(items):
        try:
            receipt = prepare(item)
            row = item["claim"]
            fields = {("id", receipt["id"]), ("claim", row["knowledge_id"]),
                      ("scope", row["entity_id"], row["topic_id"])}
            fields.update(("query", reviewed_question_key(q))
                          for q in [row["question"], *item["equivalent_questions"]])
            if seen & fields:
                raise ValueError("HOLD_DUPLICATE")
            seen.update(fields)
            result.append(receipt)
        except (TypeError, AttributeError, ValueError, KeyError, OverflowError) as exc:
            code = str(exc)
            allowed = {"HOLD_EVIDENCE","HOLD_CORROBORATION","HOLD_DUPLICATE","HOLD_SCOPE","HOLD_REVIEW"}
            result.append({"index":i, "state":code if code in allowed else "HOLD_FORMAT",
                           "publication_authorized":False})
    return result


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(2_000_001)
    if len(raw) > 2_000_000:
        raise SystemExit("HOLD_BATCH")
    print(json.dumps(batch(json.loads(raw))))
