"""Continuous Tourism Intelligence primitives.

Keeps discovery, change detection and route evolution independent from
provider-specific acquisition code. No external data is trusted here.
""" 
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional


VERSION = "2.5.0.0"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_id(*parts: Any) -> str:
    seed = "|".join(str(p or "").strip().lower() for p in parts)
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class KnowledgeObservation:
    entity_id: str
    entity_name: str
    domain: str
    claim_type: str
    value: Any
    source: str
    observed_at: str
    confidence: float = 0.0
    status: str = "UNVERIFIED"

    @property
    def observation_id(self) -> str:
        return stable_id(
            self.entity_id, self.domain, self.claim_type,
            json.dumps(self.value, ensure_ascii=False, sort_keys=True),
            self.source,
        )


@dataclass(frozen=True)
class KnowledgeChange:
    entity_id: str
    claim_type: str
    change_type: str
    previous_value: Any
    current_value: Any
    detected_at: str
    source: str
    confidence: float


@dataclass(frozen=True)
class RouteCandidate:
    route_id: str
    origin: str
    destination: str
    stops: tuple
    duration_days: Optional[int]
    transport: str
    route_type: str
    status: str = "DISCOVERED"
    evidence_count: int = 0


class TourismKnowledgeTimeMachine:
    """Version-aware memory for tourism observations."""

    def __init__(self) -> None:
        self._latest: Dict[tuple, KnowledgeObservation] = {}
        self._history: List[KnowledgeObservation] = []

    def ingest(self, observations: Iterable[KnowledgeObservation]) -> List[KnowledgeChange]:
        changes: List[KnowledgeChange] = []
        for obs in observations:
            key = (obs.entity_id, obs.claim_type)
            previous = self._latest.get(key)
            if previous is not None and self._equivalent(previous.value, obs.value):
                self._latest[key] = obs
                self._history.append(obs)
                continue

            change_type = "NEW" if previous is None else "UPDATED"
            changes.append(KnowledgeChange(
                entity_id=obs.entity_id,
                claim_type=obs.claim_type,
                change_type=change_type,
                previous_value=None if previous is None else previous.value,
                current_value=obs.value,
                detected_at=obs.observed_at,
                source=obs.source,
                confidence=obs.confidence,
            ))
            self._latest[key] = obs
            self._history.append(obs)
        return changes

    def current(self, entity_id: str, claim_type: str) -> Optional[KnowledgeObservation]:
        return self._latest.get((entity_id, claim_type))

    def history(self, entity_id: str, claim_type: Optional[str] = None) -> List[KnowledgeObservation]:
        return [
            x for x in self._history
            if x.entity_id == entity_id and (claim_type is None or x.claim_type == claim_type)
        ]

    @staticmethod
    def _equivalent(left: Any, right: Any) -> bool:
        return json.dumps(left, ensure_ascii=False, sort_keys=True) == json.dumps(
            right, ensure_ascii=False, sort_keys=True
        )


class TourismRouteDiscoveryBrain:
    """Discovers route candidates from verified/strong observations.

    It does not invent routes from arbitrary text. Inputs must carry evidence
    status and source metadata so discovery remains auditable.
    """

    def discover(self, observations: Iterable[KnowledgeObservation]) -> List[RouteCandidate]:
        rows = [
            x for x in observations
            if x.status in {"VERIFIED", "STRONG_CANDIDATE", "CANDIDATE"}
            and x.claim_type in {"route", "itinerary", "route_sequence"}
        ]
        candidates: Dict[str, RouteCandidate] = {}
        for row in rows:
            value = row.value if isinstance(row.value, dict) else {}
            origin = str(value.get("origin") or "").strip()
            destination = str(value.get("destination") or "").strip()
            stops = tuple(str(x).strip() for x in (value.get("stops") or []) if str(x).strip())
            if not origin or not destination:
                continue
            route_type = self._route_type(value, origin, destination)
            duration = value.get("duration_days")
            try:
                duration = int(duration) if duration is not None else None
            except (TypeError, ValueError):
                duration = None
            transport = str(value.get("transport") or "unknown").strip().lower()
            route_id = stable_id(
                origin, destination, "|".join(stops), duration or "", transport, route_type
            )
            existing = candidates.get(route_id)
            count = 1 if existing is None else existing.evidence_count + 1
            candidates[route_id] = RouteCandidate(
                route_id=route_id,
                origin=origin,
                destination=destination,
                stops=stops,
                duration_days=duration,
                transport=transport,
                route_type=route_type,
                evidence_count=count,
            )
        return list(candidates.values())

    @staticmethod
    def _route_type(value: Dict[str, Any], origin: str, destination: str) -> str:
        explicit = str(value.get("route_type") or "").strip().lower()
        if explicit:
            return explicit
        text = f"{origin} {destination} {' '.join(map(str, value.get('stops') or []))}".lower()
        if any(k in text for k in ("xuyên việt", "bắc nam", "hà nội", "cà mau")):
            return "xuyen_viet"
        if any(k in text for k in ("biên giới", "cửa khẩu")):
            return "bien_gioi"
        if any(k in text for k in ("đảo", "hải đảo", "cù lao", "côn đảo", "phú quốc")):
            return "hai_dao"
        if any(k in text for k in ("di sản", "heritage")):
            return "di_san"
        return "lien_vung"

    def classify_route_change(self, old: RouteCandidate, new: RouteCandidate) -> str:
        if old.route_id == new.route_id:
            return "NO_CHANGE"
        if old.origin == new.origin and old.destination == new.destination:
            return "ROUTE_VARIANT"
        return "NEW_ROUTE"


def observation_from_dict(data: Dict[str, Any]) -> KnowledgeObservation:
    return KnowledgeObservation(
        entity_id=str(data.get("entity_id") or stable_id(data.get("entity_name"))),
        entity_name=str(data.get("entity_name") or "").strip(),
        domain=str(data.get("domain") or "GENERAL").strip().upper(),
        claim_type=str(data.get("claim_type") or "general").strip().lower(),
        value=data.get("value"),
        source=str(data.get("source") or "").strip().lower(),
        observed_at=str(data.get("observed_at") or utc_now()),
        confidence=float(data.get("confidence") or 0.0),
        status=str(data.get("status") or "UNVERIFIED").upper(),
    )


__all__ = [
    "VERSION", "KnowledgeObservation", "KnowledgeChange",
    "RouteCandidate", "TourismKnowledgeTimeMachine",
    "TourismRouteDiscoveryBrain", "observation_from_dict",
]
