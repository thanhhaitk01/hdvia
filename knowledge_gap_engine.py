"""HDVIA Knowledge Gap Engine.

Detects unanswered, low-confidence, stale, or uncovered knowledge areas and
turns them into bounded research tasks. It does not publish facts.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
import hashlib


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


@dataclass
class KnowledgeGap:
    id: str
    question: str
    place: str = ""
    domain: str = "GENERAL"
    reason: str = ""
    severity: float = 0.5
    required_freshness_hours: float = 168.0
    detected_at: str = ""


class KnowledgeGapEngine:
    VERSION = "1.0"

    def detect(self, question: str, *, answer: str = "", confidence: float | None = None,
               place: str = "", domain: str = "GENERAL", sources: Iterable[str] = (),
               stale: bool = False, coverage: float | None = None) -> Dict[str, Any]:
        reasons: List[str] = []
        q = str(question or "").strip()
        a = str(answer or "").strip()
        if not q:
            return {"ok": False, "gaps": []}
        if not a or len(a) < 12:
            reasons.append("UNANSWERED_OR_THIN")
        if confidence is not None and float(confidence) < 0.65:
            reasons.append("LOW_CONFIDENCE")
        if stale:
            reasons.append("STALE")
        if coverage is not None and float(coverage) < 0.70:
            reasons.append("LOW_COVERAGE")
        if not list(sources):
            reasons.append("NO_SOURCE")
        # Time-sensitive travel signals deserve a tighter refresh window.
        temporal = any(k in q.lower() for k in ("hôm nay", "mai", "ngày mai", "tuần này", "hiện tại", "bây giờ", "mưa", "bão", "gió", "nhiệt"))
        if temporal and not reasons:
            reasons.append("TIME_SENSITIVE_RESEARCH")
        if not reasons:
            return {"ok": True, "gaps": []}
        severity = min(1.0, 0.35 + 0.12 * len(reasons) + (0.15 if temporal else 0.0))
        gap = KnowledgeGap(
            id=_id("|".join([q, place, domain])), question=q, place=place, domain=domain,
            reason=";".join(reasons), severity=round(severity, 3),
            required_freshness_hours=24.0 if temporal else 168.0, detected_at=now())
        return {"ok": True, "gaps": [asdict(gap)], "count": 1}

    def from_record(self, record: Dict[str, Any]) -> List[Dict[str, Any]]:
        return self.detect(
            str(record.get("question") or record.get("query") or ""),
            answer=str(record.get("answer") or ""),
            confidence=record.get("confidence"), place=str(record.get("place") or ""),
            domain=str(record.get("domain") or "GENERAL"), sources=record.get("sources") or (),
            stale=bool(record.get("stale")), coverage=record.get("coverage"),
        ).get("gaps", [])
