"""Evidence freshness and temporal guardrails for HDVIA 1.30.1."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo
from typing import Any, Dict, Iterable, List

def normalize_evidence(items: Iterable[Dict[str, Any]] | None) -> List[Dict[str, Any]]:
    out=[]
    for x in items or []:
        if not isinstance(x, dict): continue
        out.append({"source": x.get("source") or x.get("url") or "UNKNOWN", "published_at": x.get("published_at"),
                    "updated_at": x.get("updated_at"), "valid_from": x.get("valid_from"), "valid_to": x.get("valid_to"),
                    "confidence": x.get("confidence", "UNKNOWN"), "fact": x.get("fact") or x.get("text") or ""})
    return out

def _bound(raw, *, end=False):
    """Date-only bounds use Vietnam local time and include the end day."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        raise ValueError("Invalid validity bound")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        bound = datetime.fromisoformat(raw).replace(tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
        return bound + timedelta(days=1) if end else bound
    bound = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if bound.tzinfo is None or bound.utcoffset() is None:
        raise ValueError("Validity timestamp must carry timezone")
    return bound


def temporal_status(evidence: Dict[str, Any], now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Evaluation instant must carry timezone")
    try:
        vf = _bound(evidence.get("valid_from"))
        vt = _bound(evidence.get("valid_to"), end=True)
        if vf is not None and vt is not None and vf >= vt:
            return "INVALID_VALIDITY"
        if vf is not None and vf > now:
            return "PLANNED"
        if vt is not None and vt <= now:
            return "EXPIRED_OR_HISTORICAL"
    except (ValueError, TypeError, OverflowError):
        return "INVALID_VALIDITY"
    return "CURRENT_OR_UNDATED"


def assess_freshness(evidence: Iterable[Dict[str, Any]] | None, *, now: datetime | None = None) -> Dict[str, Any]:
    # Use the same instant for every row in an answer.
    instant = now or datetime.now(timezone.utc)
    rows = [{**r, "temporal_status": temporal_status(r, instant)} for r in normalize_evidence(evidence)]
    return {"count": len(rows), "items": rows,
            "conflict_policy": "Không tự động chọn nguồn khi có mâu thuẫn; hiển thị chênh lệch và yêu cầu kiểm chứng.",
            "has_expired_or_historical": any(r["temporal_status"] == "EXPIRED_OR_HISTORICAL" for r in rows),
            "has_invalid_validity": any(r["temporal_status"] == "INVALID_VALIDITY" for r in rows),
            "conflicts": []}
