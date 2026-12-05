"""Strict name-only observations from public tour reference pages.

Page text, HTML, metadata, prices, images and itinerary descriptions must be
processed only in an upstream transient step and must never be passed here.
This module accepts place-name strings only. It persists those names with
HDVIA-generated provenance metadata; it does not fetch or parse web pages.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit


VERSION = "1.1.0"
MAX_NAMES_PER_PAGE = 200
MAX_NAME_CHARS = 160


def _clean_name(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()[:MAX_NAME_CHARS]


def _normalized_name(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold().strip())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("đ", "d")
    return " ".join("".join(ch if ch.isalnum() else " " for ch in text).split())


def _source_reference(value: str) -> tuple[str, str]:
    parsed = urlsplit(str(value or "").strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Chỉ chấp nhận URL nguồn HTTP/HTTPS công khai")
    if parsed.username or parsed.password:
        raise ValueError("URL có thông tin đăng nhập không được chấp nhận")
    host = parsed.hostname.lower()
    if parsed.port:
        host = f"{host}:{parsed.port}"
    # Retain the page locator for audit, but never its title, text, query payload,
    # fragment, HTML, or any extracted page metadata.
    source_url = urlunsplit((parsed.scheme.lower(), host, parsed.path or "/", "", ""))
    return source_url, parsed.hostname.lower()


def build_name_only_observations(
    *,
    source_company_id: str,
    source_url: str,
    place_names: list[str],
    observed_at: str | None = None,
) -> list[dict[str, str]]:
    """Accept only strings that are already identified as place names.

    No dictionaries, snippets, titles, page text, prices, images or other page
    fields are accepted. Unknown page content must be discarded upstream.
    """
    company_id = str(source_company_id or "").strip()[:120]
    if not company_id:
        raise ValueError("Thiếu source_company_id")
    if not isinstance(place_names, list):
        raise ValueError("place_names phải là danh sách tên địa điểm")
    if len(place_names) > MAX_NAMES_PER_PAGE:
        raise ValueError(f"Vượt giới hạn {MAX_NAMES_PER_PAGE} tên trên một trang")
    if any(not isinstance(name, str) for name in place_names):
        raise ValueError("Chỉ chấp nhận chuỗi tên địa điểm; không nhận metadata/ngữ cảnh")

    canonical_url, domain = _source_reference(source_url)
    timestamp = observed_at or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw_name in place_names:
        name = _clean_name(raw_name)
        normalized = _normalized_name(name)
        if not name or not normalized or normalized in seen:
            continue
        seen.add(normalized)
        identity = "\n".join((domain, canonical_url, normalized))
        observation_id = "tro:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        rows.append({
            "observation_id": observation_id,
            "observed_place_name": name,
            "normalized_name": normalized,
            "source_company_id": company_id,
            "source_domain": domain,
            "source_url": canonical_url,
            "observed_at": str(timestamp),
            "extraction_version": VERSION,
            "status": "CANDIDATE_OBSERVATION",
            "verification_status": "UNVERIFIED",
        })
    return rows
