"""Bounded observation records for public tour-itinerary place discovery.

This module deliberately does not fetch pages, parse/copy itinerary prose, or
write to the knowledge warehouse. An upstream, policy-compliant extractor
supplies place-name mentions; this boundary retains only minimal provenance
and short context so HDVIA can research each candidate independently.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from typing import Any


VERSION = "1.0.0"
MAX_MENTIONS = 200
MAX_CONTEXT_CHARS = 180
MAX_TITLE_CHARS = 240


def _clean(value: Any, limit: int) -> str:
    return re.sub(r"\\s+", " ", str(value or "")).strip()[:limit]


def _normalized_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold().strip())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("đ", "d")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def _canonical_public_url(value: str) -> tuple[str, str]:
    parsed = urlsplit(str(value or "").strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Chỉ chấp nhận URL lịch trình HTTP/HTTPS công khai")
    if parsed.username or parsed.password:
        raise ValueError("URL có thông tin đăng nhập không được chấp nhận")
    host = parsed.hostname.lower()
    if parsed.port:
        host = f"{host}:{parsed.port}"
    canonical = urlunsplit((parsed.scheme.lower(), host, parsed.path or "/", parsed.query, ""))
    return canonical, parsed.hostname.lower()


def build_tour_reference_observations(
    *,
    source_company_id: str,
    itinerary_url: str,
    itinerary_title: str,
    page_fingerprint: str,
    mentions: list[dict[str, Any]],
    retrieved_at: str | None = None,
    extraction_method: str = "upstream_place_ner",
) -> list[dict[str, Any]]:
    """Build minimal observation rows; no full page or itinerary text is accepted.

    Each mention must contain only name and optional short context.
    Unknown keys are ignored. Duplicate normalized names on the same itinerary
    collapse to one observation, while the same name on another URL is retained.
    """
    company_id = _clean(source_company_id, 120)
    title = _clean(itinerary_title, MAX_TITLE_CHARS)
    fingerprint = _clean(page_fingerprint, 128)
    if not company_id:
        raise ValueError("Thiếu source_company_id")
    if not title:
        raise ValueError("Thiếu itinerary_title")
    if not fingerprint:
        raise ValueError("Thiếu page_fingerprint")
    if not isinstance(mentions, list):
        raise ValueError("mentions phải là danh sách")
    if len(mentions) > MAX_MENTIONS:
        raise ValueError(f"Vượt giới hạn {MAX_MENTIONS} lượt nhắc trên một trang")

    canonical_url, domain = _canonical_public_url(itinerary_url)
    timestamp = _clean(
        retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        40,
    )
    method = _clean(extraction_method, 80) or "upstream_place_ner"

    observations: list[dict[str, Any]] = []
    seen: set[str] = set()
    for mention in mentions:
        if not isinstance(mention, dict):
            continue
        name = _clean(mention.get("name"), 160)
        normalized = _normalized_name(name)
        if not name or not normalized or normalized in seen:
            continue
        context = _clean(mention.get("context"), MAX_CONTEXT_CHARS + 1)
        if len(context) > MAX_CONTEXT_CHARS:
            raise ValueError("Ngữ cảnh vượt giới hạn; chỉ truyền đoạn tối thiểu quanh tên địa điểm")
        seen.add(normalized)
        material = "\\n".join((domain, canonical_url, normalized))
        observation_id = "tro:" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
        observations.append({
            "observation_id": observation_id,
            "source_company_id": company_id,
            "source_domain": domain,
            "itinerary_url": canonical_url,
            "itinerary_title": title,
            "observed_place_name": name,
            "normalized_name": normalized,
            "itinerary_context": context,
            "observed_at": timestamp,
            "retrieved_at": timestamp,
            "source_page_fingerprint": fingerprint,
            "extraction_version": VERSION,
            "extraction_method": method,
            "status": "CANDIDATE_OBSERVATION",
            "verification_status": "UNVERIFIED",
        })
    return observations
