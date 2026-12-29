"""Read-only, exhaustive batch triage for paired Self-QA observations.

Never imports proposals, promotes claims, changes score decisions, or performs
live provider calls. A source locator is a review lead, not evidence approval.
"""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from urllib.parse import urlsplit
import json

from knowledge_claims import explicit_topic_id, public_source_url
from knowledge_recognition import recognize
from qa.retrieval_diagnostics import repair_worklist, ranked_review_worklist

VERSION = "hdvia-evidence-batch-plan-1"
OPERATIONAL = {"CURRENT", "SAFETY", "ROUTE", "WEATHER", "SERVICE"}
HOLD = {"score_effect": False, "publication_authorized": False,
        "execution_authorized": False, "import_authorized": False}


def _text(v, limit=8192):
    return isinstance(v, str) and bool(v.strip()) and len(v) <= limit


def _case_index(checks):
    if not isinstance(checks, list) or not 1 <= len(checks) <= 5000:
        raise ValueError("Missing or oversized case collection")
    result = {}
    for row in checks:
        if not isinstance(row, dict) or type(row.get("ok")) is not bool:
            raise ValueError("Invalid observation")
        key = tuple(row.get(k) for k in ("entity_name", "domain", "query"))
        if not all(_text(v) for v in key) or key in result:
            raise ValueError("Ambiguous or duplicate case identity")
        result[key] = row
    return result


def _stage(row):
    audit = row.get("independent_audit")
    retrieval = audit.get("retrieval") if isinstance(audit, dict) else None
    return retrieval.get("stage") if isinstance(retrieval, dict) else None


def _lane(row):
    if row["ok"]:
        return "OBSERVED_PASS"
    stage = _stage(row)
    domain = row["domain"]
    if domain == "MEDIA" or stage == "MEDIA":
        return "MEDIA_RECEIPT_REQUIRED"
    if domain in OPERATIONAL or stage == "OPERATIONAL":
        return "LIVE_RECEIPT_REQUIRED"
    if stage == "NO_CANDIDATE":
        return "SOURCE_SCOPE_REQUIRED"
    if stage == "CANDIDATE_NOT_SHOWN":
        return "RETRIEVAL_SCOPE_REVIEW"
    if stage == "SOURCE_REVIEW":
        return "SOURCE_QUALITY_REVIEW"
    if stage in {"MISSING_CONTEXT", "DETAIL_GAP", "ANSWER_REVIEW", "TRACE_FOUND"}:
        return "ANSWER_CONTRACT_REVIEW"
    return "UNCLASSIFIED_HOLD"


def _scope(row):
    return row.get("entity_id"), row.get("topic_id")


def _packet_review(packet, approved, as_of):
    if not isinstance(packet, dict) or packet.get("review_only") is not True or any(
        packet.get(k) is not False for k in ("publication_authorized", "execution_authorized", "import_authorized")
    ):
        raise ValueError("Expected a non-executable review packet")
    rows = packet.get("candidates")
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ValueError("Invalid candidate collection")
    if not isinstance(approved, list) or len(approved) > 5000:
        raise ValueError("Invalid approved inventory")
    occupied = {_scope(row) for row in approved if isinstance(row, dict)
                and _text(row.get("entity_id"), 256) and explicit_topic_id(row.get("topic_id"))}
    counts = Counter(_scope(r) for r in rows if isinstance(r, dict)
                     and _text(r.get("entity_id"), 256) and explicit_topic_id(r.get("topic_id")))
    ids = Counter(r.get("candidate_id") for r in rows
                  if isinstance(r, dict) and _text(r.get("candidate_id"), 256))
    result = []
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError("Invalid candidate row")
        cid = row.get("candidate_id")
        if not _text(cid, 256) or ids[cid] != 1:
            raise ValueError("Ambiguous candidate identity")
        issues = []
        if (row.get("status") != "CANDIDATE" or row.get("review_only") is not True
                or any(row.get(k) is not False for k in ("publication_authorized", "execution_authorized", "import_authorized"))
                or row.get("rights_status") != "PENDING_REVIEW"):
            issues.append("NOT_REVIEW_ONLY")
        name, eid = row.get("entity"), row.get("entity_id")
        topic = row.get("topic_id")
        valid_scope = _text(eid, 256) and explicit_topic_id(topic)
        if not (_text(name, 256) and valid_scope and _text(row.get("question")) and _text(row.get("value"))):
            issues.append("MISSING_SCOPE_OR_CLAIM")
        else:
            identity = recognize(name)
            matches = identity.get("entities", [])
            if (len(matches) != 1 or identity.get("ambiguities") or identity.get("unresolved_specific")
                    or matches[0].get("entity_id") != eid or matches[0].get("name") != name
                    or matches[0].get("recognition_status") not in {"CATALOG", "ADMIN_REFERENCE"}):
                issues.append("IDENTITY_RECONCILIATION_REQUIRED")
            if (eid, topic) in occupied or counts[eid, topic] > 1:
                issues.append("OCCUPIED_OR_DUPLICATE_SCOPE")
        url, publisher = row.get("source_url"), row.get("publisher")
        if (not isinstance(url, str) or not public_source_url(url)
                or urlsplit(url).path.rstrip("/").endswith("/collection.json")
                or not _text(publisher, 256) or not _text(row.get("locator"), 1024)):
            issues.append("SOURCE_PACKET_INCOMPLETE")
        try:
            day = date.fromisoformat(row.get("accessed_on"))
            if day.isoformat() != row["accessed_on"] or day > as_of:
                raise ValueError
        except (ValueError, TypeError):
            issues.append("SOURCE_DATE_INVALID")
        result.append({"row": number, "candidate_id": cid,
                       "state": "SCOPE_REVIEW_HOLD" if issues else "CURATOR_AND_RIGHTS_REVIEW_REQUIRED",
                       "issues": issues, **HOLD})
    return {"total": len(result), "counts": dict(Counter(r["state"] for r in result)),
            "records": result, **HOLD}


def plan_batch(before, after, packet, approved, *, as_of, after_hypothetical=True):
    """Report every case exactly once, compare only identical case sets.

    Scores are quoted observations, not new decisions. Counterfactual input
    remains explicitly marked and cannot be treated as release evidence.
    """
    if type(as_of) is not date or type(after_hypothetical) is not bool:
        raise ValueError("Explicit date and evaluation mode required")
    b, a = _case_index(before), _case_index(after)
    if b.keys() != a.keys():
        raise ValueError("Unpaired evaluated cases")
    lanes, transitions, stages = Counter(), Counter(), Counter()
    cases = []
    for key, previous in b.items():
        current = a[key]
        lane = _lane(current)
        transition = ("PASS" if previous["ok"] else "FAIL") + "_TO_" + ("PASS" if current["ok"] else "FAIL")
        lanes[lane] += 1
        transitions[transition] += 1
        if not current["ok"]:
            stages[str(_stage(current))] += 1
        cases.append({"case_key": sha256(json.dumps(key, ensure_ascii=False,
                      separators=(",", ":")).encode()).hexdigest(),
                      "entity": key[0], "domain": key[1], "query": key[2],
                      "lane": lane, "transition": transition, "stage": _stage(current)})
    return {"version": VERSION, "review_only": True, "after_hypothetical": after_hypothetical,
            "release_evidence": False, "total_cases": len(cases),
            "observed_before_pass": sum(row["ok"] for row in b.values()),
            "observed_after_pass": sum(row["ok"] for row in a.values()),
            "lanes": dict(lanes), "failure_stages": dict(stages), "transitions": dict(transitions),
            "cases": cases, "scope_worklist": repair_worklist(after),
            "ranked_review_worklist": ranked_review_worklist(after),
            "candidate_review": _packet_review(packet, approved, as_of), **HOLD}


def main():
    """Explicit offline invocation; never reads a database or provider."""
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("before", "after", "packet", "approved"):
        parser.add_argument("--" + flag, required=True, type=Path)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    def read(path):
        if path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("Input too large")
        return json.loads(path.read_text(encoding="utf-8"))
    before, after = read(args.before), read(args.after)
    inventory = read(args.approved)
    result = plan_batch(before["quality_checks"], after["quality_checks"], read(args.packet),
                        inventory["facts"], as_of=args.as_of)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
