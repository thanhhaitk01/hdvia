"""Current Self-QA reference rubric and explicit read-only V1 comparisons."""
from datetime import datetime, timezone
import re
import unicodedata

from knowledge_claims import public_source_url, requires_curator_review
from province_data import BY_PROVINCE_ALIAS
from qa.release_reference_cases import ARCHIPELAGO_SOURCE, CASES, TOUR_CASES, _evaluate_contract
from qa.score_policy import RUBRIC_VERSION as VERSION
from selfqa_catalog import reference_catalog
from source_freshness import temporal_status

_LOCATION = "cat-ba-location"
_FESTIVAL = "hue-festival-culture"
_ARCHIPELAGO = CASES[_LOCATION].names[0]
_OTHER_LOCALITY = re.compile(
    r"\b(?:ở|tại|thuộc) (?:tỉnh |thành phố )?(?:"
    + "|".join(re.escape(name) for name, region in BY_PROVINCE_ALIAS.items()
               if region["code"] != "46") + r")\b"
)

# Deliberately narrow. A bare place name, negation, question or additional
# conflicting clause must not be classified as an affirmative relation.
_AFFIRMATIVE = re.compile(
    r"quần đảo cát bà (?:là (?:một )?(?:quần đảo|cụm đảo) )?"
    r"(?:thuộc|ở|tại|nằm ở|nằm tại|nằm trong|trực thuộc|nằm trên) "
    r"(?:(?:địa phận|địa bàn|vùng biển) (?:của )?)?"
    r"(?:thành phố |tp\.? ?)?hải phòng(?:, việt nam)?[.!]?"
)
_DISPUTED = re.compile(r"[?？]|\b(?:không(?! gian\b)|chưa|chẳng|chả|phủ nhận|có lẽ|sai|nhầm|đâu có)\b")


def _text(value):
    if not isinstance(value, str):
        return ""
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _eligible(row, subject, now):
    urls = row.get("source_urls")
    return (row.get("status") == "VERIFIED" and row.get("subject") == subject
            and row.get("publication_status") in (None, "APPROVED_FOR_PUBLICATION")
            and ("revision" not in row or (type(row["revision"]) is int and row["revision"] >= 1))
            and not requires_curator_review(row)
            and row.get("valid_to") in (None, "")
            and temporal_status(row, now) == "CURRENT_OR_UNDATED"
            and isinstance(urls, list) and bool(urls) and all(map(public_source_url, urls)))


def _festivals(answer, rows, case, now):
    if _DISPUTED.search(answer) or _OTHER_LOCALITY.search(answer):
        return "FACT_MISMATCH"
    terms = {term: re.compile(r"\b" + re.escape(term) + r"\b") for term in case.terms}
    if not all(pattern.search(answer) for pattern in terms.values()):
        return "INSUFFICIENT_DATA"

    # A later withdrawal can omit the text but still invalidate the same ID.
    revoked = {cid for row in rows if row.get("status") == "REVOKED"
               for cid in (row.get("claim_ids") or []) if isinstance(cid, str)}
    covered = set()
    for row in rows:
        fact = _text(row.get("fact"))
        mentions = {term for term, pattern in terms.items() if pattern.search(fact)}
        if not mentions:
            continue
        if _DISPUTED.search(fact) or _OTHER_LOCALITY.search(fact):
            return "FACT_MISMATCH"
        # Keep the pin and subject on each contributing row. Never use one
        # claim's URL to substantiate an unrelated claim in the same answer.
        if (not _eligible(row, case.names[0], now) or case.source not in row["source_urls"]
                or row.get("entity_id") not in (None, "dst:hue")
                or revoked.intersection(row.get("claim_ids", []))):
            return "EVIDENCE_GAP"
        covered.update(mentions)
    return "PASS" if covered == set(terms) else "EVIDENCE_GAP"


def _diagnostic(case_id, observed, now):
    if not isinstance(observed, dict) or observed.get("ok", True) is not True:
        return "INSUFFICIENT_DATA"
    case = CASES[case_id]
    subject = _ARCHIPELAGO if case_id == _LOCATION else case.names[0]
    if observed.get("intent") != case.intent or observed.get("names") != [subject]:
        return "FACT_MISMATCH"
    answer = _text(observed.get("answer"))
    state = observed.get("data_status")
    if (not answer or state not in ("REFERENCE", "VERIFIED")
            or len(observed["answer"]) >= 1200):  # V1 may have truncated a contradictory suffix.
        return "INSUFFICIENT_DATA"
    rows = observed.get("evidence")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return "EVIDENCE_GAP"
    if any("claim_ids" in row and (not isinstance(row["claim_ids"], list)
            or any(not isinstance(cid, str) or not cid.strip() for cid in row["claim_ids"]))
            for row in rows):
        return "EVIDENCE_GAP"
    if case_id == _FESTIVAL:
        return _festivals(answer, rows, case, now)
    if not _AFFIRMATIVE.fullmatch(answer):
        return "FACT_MISMATCH"
    if not rows:
        return "EVIDENCE_GAP"
    if any(not _eligible(row, subject, now)
           or ARCHIPELAGO_SOURCE not in row["source_urls"]
           or not _AFFIRMATIVE.fullmatch(_text(row.get("fact"))) for row in rows):
        return "EVIDENCE_GAP"
    return "PASS"


def _instant(now):
    if now is None:
        return datetime.now(timezone.utc)
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("An explicit review time must be timezone-aware")
    return now.astimezone(timezone.utc)


def score_reference(case_id, observation, *, now=None):
    """Grade an independent observation at its recorded instant."""
    instant = _instant(now)
    if case_id in (_LOCATION, _FESTIVAL):
        return _diagnostic(case_id, observation, instant)
    if case_id not in CASES and case_id not in TOUR_CASES:
        raise ValueError("Unknown independent reference")
    return _evaluate_contract(case_id, observation, instant=instant)


def evaluate_shadow(case_id, observation, *, now=None):
    """Compare with the original evaluator without modifying its input or result."""
    if case_id not in (_LOCATION, _FESTIVAL):
        raise ValueError("Only the two reviewed diagnostics are supported")
    instant = _instant(now)
    return {"case_id": case_id, "version": VERSION, "v1": _evaluate_contract(case_id, observation, instant=None),
            "diagnostic": score_reference(case_id, observation, now=instant),
            "formal_acceptance": "LOCKED", "release_authorized": False,
            "deployment_authorized": False, "publication_authorized": False}


def evaluation_identity():
    from qa.selfqa_quality_gate import evaluation_identity as identity
    return identity()


def receipt_instant(refs):
    """Verify the rubric, and replay exactly the UTC instant the runner recorded."""
    if (not isinstance(refs, dict) or refs.get("review_version") != VERSION
            or refs.get("evaluation") != evaluation_identity()
            or not isinstance(refs.get("evaluated_at"), str)):
        raise ValueError("Missing or incompatible scoring identity")
    instant = _instant(datetime.fromisoformat(refs["evaluated_at"]))
    if instant > datetime.now(timezone.utc):
        raise ValueError("Future scoring time")
    return instant


def score_row(row, *, now=None, historical=False):
    """Recompute from the observation, never from the claimed outcome."""
    from self_qa_loop import UNESCO_INSCRIPTION_CASES, evaluate_inscription
    case_id = row["case_id"]
    if case_id in UNESCO_INSCRIPTION_CASES:
        subject, year, url, _ = UNESCO_INSCRIPTION_CASES[case_id]
        return evaluate_inscription(
            {"answer": row.get("observed_answer"), "data_status": row.get("observed_data_status"),
             "knowledge_evidence": row.get("observed_evidence")},
            subject, year, url, now=now, historical=historical)
    if historical:
        return _evaluate_contract(case_id, row["observed"], instant=None)
    return score_reference(case_id, row["observed"], now=now)


def compare_reference_checks(reference_checks, *, now=None, replay=None):
    """Regrade the same observations, with no engine calls, source reads, or writes."""
    from qa.selfqa_technical import _reference_integrity_failures

    instant = _instant(now)
    if not isinstance(reference_checks, dict) or _reference_integrity_failures(reference_checks, historical=True):
        raise ValueError("Invalid V1 reference inventory, context, or score")
    rows = reference_checks["cases"] + reference_checks["independent"]["cases"]
    by_id = {row["case_id"]: row for row in rows}
    if replay is not None:
        if _reference_integrity_failures(replay) or receipt_instant(replay) != instant:
            raise ValueError("Invalid replay or review time")
        rerun = {row["case_id"]: row for row in replay["cases"] + replay["independent"]["cases"]}
    comparison = []
    for case_id, _, _ in reference_catalog():
        row = by_id[case_id]
        if replay is not None:
            current = rerun[case_id]
            if row["status"] != score_row(current, historical=True):
                raise ValueError("Baseline reference drift")
            score = current["status"]
        else:
            score = score_row(row, now=instant)
        comparison.append({"case_id": case_id, "v1": row["status"], "v2": score})
    return {
        "review_version": VERSION, "evaluation": evaluation_identity(),
        "evaluated_at": instant.isoformat(), "reference_count": len(comparison),
        "v1_passed": sum(r["v1"] == "PASS" for r in comparison),
        "v2_passed": sum(r["v2"] == "PASS" for r in comparison),
        "comparison": comparison, "formal_acceptance": "LOCKED", "web_acceptance": "PENDING",
        "release_authorized": False, "deployment_authorized": False,
        "publication_authorized": False, "execution_authorized": False, "production_write": False,
    }


def compare_web_receipt(raw, manifest, signature, *, trusted_key, web_sha, now=None):
    """Use the same signed-web checks when replaying an explicit historical instant."""
    from qa.selfqa_web_receipts import _summarize_at

    instant = _instant(now)
    original = _summarize_at(raw, manifest, signature, trusted_key=trusted_key, web_sha=web_sha,
                             instant=instant)
    return dict(original=original, review_version=VERSION, evaluation=evaluation_identity(),
                evaluated_at=instant.isoformat(), additional_issues=[],
                formal_acceptance="LOCKED", web_acceptance="PENDING", release_authorized=False,
                publication_authorized=False, deployment_authorized=False)
