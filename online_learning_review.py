"""Bounded live-engine review using the current approved production ledger.

Only fixed public questions. No user conversations, source acquisition,
publication, model training, deployment, or answer/source payload export.
"""
import re

CASES = (
    ("hue-inscription", "whc:unesco-678:inscription",
     "Năm nào UNESCO ghi danh Quần thể di tích Cố đô Huế vào danh sách Di sản thế giới?"),
    ("thanh-toan-architecture", "hue:thanh-toan:architecture",
     "Cầu ngói Thanh Toàn có nét gì nổi bật?"),
    ("man-thai-community", "danang:man-thai:fish-sauce",
     "Có thể tìm hiểu cộng đồng dân cư ven biển nào ở Đà Nẵng?"),
    ("son-la-museum", "vn:culture:candidate:13",
     "Giới thiệu về Bảo tàng Sơn La ở Sơn La?"),
)
ACTIONS = {
    "PASS_VERIFIED": "MONITOR",
    "RETRIEVAL_GAP": "REVIEW_EXISTING_RETRIEVAL",
    "EVIDENCE_GAP": "REVIEW_EXISTING_EVIDENCE",
    "MISSING_REVIEWED_CLAIM": "RESEARCH_REVIEW_REQUIRED",
    "ENGINE_ERROR": "REVIEW_RUNTIME_ERROR",
}
MAX_CASES = len(CASES)


def hold(reason):
    return {"ok": False, "status": reason, "evaluated": 0,
            "release_authorized": False, "publication_authorized": False}


def review(*, sha, expected_sha, approved_rows, answer, enabled, limit=MAX_CASES):
    """Call the same running answer engine; return classifications, not answers."""
    from knowledge_claims import has_public_evidence
    from learning_recheck import traceable

    if (not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha)
            or expected_sha != sha):
        return hold("HOLD_VERSION_MISMATCH")
    if type(limit) is not int or not 1 <= limit <= MAX_CASES:
        return hold("HOLD_INVALID_LIMIT")
    if not enabled():
        return hold("HOLD_DISABLED")
    results = []
    for case_id, claim_id, question in CASES[:limit]:
        if not enabled():
            return hold("HOLD_DISABLED")
        matches = [row for row in approved_rows if isinstance(row, dict)
                   and row.get("knowledge_id") == claim_id
                   and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                   and row.get("publication_authorized") is True
                   and type(row.get("revision")) is int and row["revision"] >= 1
                   and has_public_evidence(row)]
        row = matches[0] if len(matches) == 1 else None
        try:
            result = answer(question)
            if not isinstance(result, dict) or result.get("ok") is not True:
                state = "ENGINE_ERROR"
            elif not row:
                state = "MISSING_REVIEWED_CLAIM"
            elif traceable(result, row):
                state = "PASS_VERIFIED"
            elif row.get("value") and row["value"] in str(result.get("answer") or ""):
                state = "EVIDENCE_GAP"
            else:
                state = "RETRIEVAL_GAP"
        except Exception:
            state = "ENGINE_ERROR"
        if not enabled():
            return hold("HOLD_DISABLED")
        results.append({"case_id": case_id, "claim_id": claim_id,
                        "revision": row["revision"] if row else None,
                        "state": state, "next_action": ACTIONS[state]})
    if not enabled():
        return hold("HOLD_DISABLED")
    return {"ok": True, "status": "LIVE_ENGINE_REVIEW_COMPLETE", "sha": sha,
            "evidence_mode": "PRODUCTION_LEDGER_LIVE_ENGINE",
            "evaluated": len(results), "cases": results,
            "release_authorized": False, "publication_authorized": False}


def valid_receipt(payload, sha, limit):
    """Client validates exact inventory and allowed states; never prints payloads."""
    if (not isinstance(payload, dict) or payload.get("ok") is not True
            or payload.get("status") != "LIVE_ENGINE_REVIEW_COMPLETE"
            or payload.get("evidence_mode") != "PRODUCTION_LEDGER_LIVE_ENGINE"
            or payload.get("sha") != sha or type(limit) is not int
            or not 1 <= limit <= MAX_CASES or type(payload.get("evaluated")) is not int
            or payload["evaluated"] != limit
            or payload.get("release_authorized") is not False
            or payload.get("publication_authorized") is not False):
        return False
    rows = payload.get("cases")
    if not isinstance(rows, list) or len(rows) != limit:
        return False
    for expected, row in zip(CASES[:limit], rows):
        if (not isinstance(row, dict) or set(row) != {"case_id","claim_id","revision","state","next_action"}
                or (row.get("case_id"), row.get("claim_id")) != expected[:2]
                or not isinstance(row.get("state"), str) or row["state"] not in ACTIONS
                or row.get("next_action") != ACTIONS[row["state"]]):
            return False
        revision = row.get("revision")
        if revision is not None and (type(revision) is not int or revision < 1):
            return False
        if row["state"] in {"PASS_VERIFIED","RETRIEVAL_GAP","EVIDENCE_GAP"} and revision is None:
            return False
        if row["state"] == "MISSING_REVIEWED_CLAIM" and revision is not None:
            return False
    return True
