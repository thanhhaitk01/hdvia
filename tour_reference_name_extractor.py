"""Transient HTML matching that emits only known canonical place names.

Raw page markup/text is held only in memory for matching. No page title,
snippet, body, itinerary, price, image, or metadata is returned or persisted.
"""
from __future__ import annotations

import html
import re
import unicodedata
from typing import Any, Callable, Iterable

from data_acquisition import fetch_url
from tour_reference_store import persist_name_observations


MAX_PAGE_CHARS = 1_000_000
MAX_KNOWN_NAMES = 20_000
MAX_MATCHES = 200


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or "").casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("đ", "d")
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _visible_text(markup: str) -> str:
    """Remove non-visible blocks and tags; return transient matching text only."""
    markup = re.sub(r"(?is)<!--.*?-->", " ", markup)
    for tag in ("script", "style", "noscript", "template", "svg"):
        markup = re.sub(rf"(?is)<{tag}\b[^>]*>.*?</{tag}\s*>", " ", markup)
    markup = re.sub(r"(?is)<[^>]+>", " ", markup)
    return re.sub(r"\s+", " ", html.unescape(markup)).strip()


def extract_known_place_names(markup: str, known_place_names: Iterable[str]) -> list[str]:
    """Return only canonical names found in visible page text, never source text."""
    if not isinstance(markup, str):
        raise ValueError("Nội dung trang phải là chuỗi HTML tạm thời")
    if len(markup) > MAX_PAGE_CHARS:
        raise ValueError("Trang vượt giới hạn xử lý tạm thời")
    if isinstance(known_place_names, (str, bytes)):
        raise ValueError("Danh mục địa điểm phải là danh sách tên chuẩn")
    names = []
    seen = set()
    for raw in known_place_names:
        if not isinstance(raw, str):
            continue
        canonical = re.sub(r"\s+", " ", raw).strip()
        key = _normalize(canonical)
        if canonical and key and key not in seen:
            seen.add(key)
            names.append((canonical, key))
        if len(names) >= MAX_KNOWN_NAMES:
            break
    visible = _normalize(_visible_text(markup))
    # Longest-first prevents a shorter alias from taking precedence.
    found = []
    for canonical, key in sorted(names, key=lambda item: len(item[1]), reverse=True):
        if re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", visible):
            found.append(canonical)
            if len(found) >= MAX_MATCHES:
                break
    return found


def collect_names_from_reference_page(
    *,
    source_company_id: str,
    source_url: str,
    known_place_names: Iterable[str],
    connection: Any,
    fetcher: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, int]:
    """Fetch one public page transiently and persist only matched place names."""
    fetch = fetcher or fetch_url
    page = fetch(source_url, max_bytes=MAX_PAGE_CHARS)
    content_type = str(page.get("content_type") or "").lower()
    if "html" not in content_type:
        raise ValueError("Nguồn tham chiếu phải là trang HTML")
    raw_markup = page.get("text")
    names = extract_known_place_names(raw_markup, known_place_names)
    # Deliberately discard the fetched payload before persistence. Only names
    # and the sanitized source locator enter the durable observation store.
    del raw_markup
    del page
    return persist_name_observations(
        connection,
        source_company_id=source_company_id,
        source_url=source_url,
        place_names=names,
    )
