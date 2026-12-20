"""Unbounded reference inventory, separate from executable sources.
No network, page content, credentials, factual evidence or publication.
"""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

RETAINED = Path(__file__).resolve().parent / "data/staging/phase2-legacy/phase2_remaining_source_registry_v1.json"
DOMAIN_TOPICS = {
    "GEOGRAPHY": "01 02 04 05 06 07 08", "HISTORY": "09 10 11 12 13 15 16",
    "CULTURE": "17 18 19 20 21 22 23 24 25 26", "ARCHITECTURE": "16 21 27",
    "FOOD": "25 26", "FESTIVAL": "18 19 20", "TOURISM": "36 37 38 39 40",
    "SERVICE": "39", "GUIDE": "09 16 18 26 36", "WEATHER": "03",
    "SAFETY": "03", "CURRENT": "38 39", "ECONOMY": "28 29 30 35",
    "PEOPLE": "17 31", "ADMIN": "01 14", "ROUTE": "33 40",
}

def reference_locator(raw):
    """Metadata only; even a valid locator is not an access authorization."""
    if (not isinstance(raw, str) or not raw or len(raw) > 2048
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw)
            or "\\" in raw):
        return None
    try:
        p = urlsplit(raw)
        host = (p.hostname or "").lower().rstrip(".").encode("idna").decode("ascii")
        if (p.scheme not in {"https", "http"} or p.username is not None or p.password is not None
                or p.port not in ({None, 443} if p.scheme == "https" else {None, 80})
                or len(host) > 253 or "." not in host
                or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                           for x in host.split("."))
                or not re.fullmatch(r"[a-z][a-z0-9-]*", host.split(".")[-1])
                or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid", ".onion"))):
            return None
        path = p.path or "/"
        if "%" in path or len(path) > 1000 or any(x in {".", ".."} for x in path.split("/")):
            return None
        return urlunsplit((p.scheme, host, path, "", "")), host, "?" in raw or "#" in raw
    except (ValueError, UnicodeError):
        return None

@lru_cache(maxsize=1)
def _retained_rows():
    try:
        doc = json.loads(RETAINED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    if (not isinstance(doc, dict) or doc.get("publication_authorized") is not False
            or not isinstance(doc.get("sources"), list)):
        return ()
    return tuple(row for row in doc.get("sources", [])
                 if isinstance(row, dict) and row.get("publication_authorized") is False
                 and isinstance(row.get("topic_ids", []), list))

def _add(rows, url, origin, source_id):
    parsed = reference_locator(url)
    if parsed is None:
        return
    locator, host, stripped = parsed
    key = "ref:" + hashlib.sha256(locator.encode("utf-8")).hexdigest()
    row = rows.setdefault(key, {
        "reference_id": key, "host": host, "locator": locator,
        "origins": [], "registry_hints": [], "query_or_fragment_removed": False,
        "status": "REFERENCE_ONLY_REVIEW_REQUIRED",
        "access_policy": "UNREVIEWED", "reuse_policy": "UNREVIEWED",
        "cost_policy": "UNREVIEWED", "scope_policy": "UNREVIEWED",
        "read_authorized": False, "automatic_collection": False,
        "independence_verified": False, "claim_verified": False,
        "publication_authorized": False,
    })
    if origin not in row["origins"]:
        row["origins"].append(origin)
    if source_id and source_id not in row["registry_hints"]:
        row["registry_hints"].append(source_id)
    row["query_or_fragment_removed"] |= stripped

def reference_candidates(urls=(), *, domains=()):
    """No lifetime cap; callers bound work per cycle, not catalog size."""
    from source_registry import SOURCES, source_keys_for
    wanted = {str(d).upper() for d in domains}
    topics = set().union(*(DOMAIN_TOPICS.get(d, "").split() for d in wanted))
    relevant = set().union(*(source_keys_for(d) for d in wanted))
    rows = {}
    for key, source in SOURCES.items():
        if source.get("policy") not in {"DISCOVERY_ALLOWED_REVIEW_REQUIRED", "MANUAL_REVIEW_ONLY"}:
            continue
        if wanted and key not in relevant:
            continue
        for url in source.get("resource_urls") or [source.get("base_url")]:
            _add(rows, url, "REGISTERED_REFERENCE", key)
    for item in _retained_rows():
        ids = {str(t).split(":")[-1] for t in item.get("topic_ids", [])}
        if wanted and not topics.intersection(ids):
            continue
        _add(rows, item.get("url"), "RETAINED_DIRECTORY", str(item.get("id") or ""))
    from source_policy_review import reviewed_reference_rows
    for url in reviewed_reference_rows(wanted):
        _add(rows, url, "POLICY_REVIEWED_REFERENCE", "")
    for url in urls:
        _add(rows, url, "DISCOVERED_URL", "")
    return sorted(rows.values(), key=lambda r: (r["host"], r["locator"]))


def discovered_publisher_references(source_results):
    """Use already fetched structured public metadata, without extra requests.

    Do not recursively scan HTML, free text, user queries, URLs with secrets,
    or provider error bodies. Store only the publisher host pending review.
    The public adapter's response is NOT evidence of publisher authenticity.
    """
    rows = {}
    for result in (source_results or [])[:30]:
        if not isinstance(result, dict) or result.get("ok") is not True:
            continue
        source = result.get("source")
        data = result.get("data")
        urls = []
        if source == "openverse" and isinstance(data, dict):
            for item in (data.get("results") or [])[:10] if isinstance(data.get("results"), list) else []:
                if isinstance(item, dict):
                    urls.append(item.get("foreign_landing_url"))
        elif source == "openstreetmap" and isinstance(data, list):
            for item in data[:10]:
                extra = item.get("extratags") if isinstance(item, dict) else None
                if isinstance(extra, dict):
                    urls.extend(extra.get(k) for k in ("website", "contact:website"))
        elif source == "overpass_osm" and isinstance(data, dict):
            for item in (data.get("elements") or [])[:20] if isinstance(data.get("elements"), list) else []:
                tags = item.get("tags") if isinstance(item, dict) else None
                if isinstance(tags, dict) and tags.get("tourism") in {
                    "museum", "attraction", "gallery", "information", "viewpoint",
                    "hotel", "guest_house", "hostel", "artwork", "theme_park", "zoo"
                }:
                    urls.extend(tags.get(k) for k in ("website", "contact:website"))
        elif source in {"wikipedia", "wikivoyage"} and isinstance(data, dict):
            query = data.get("query")
            pages = query.get("pages") if isinstance(query, dict) else None
            if isinstance(pages, dict):
                for page in list(pages.values())[:5]:
                    links = page.get("extlinks") if isinstance(page, dict) else None
                    for link in links[:30] if isinstance(links, list) else []:
                        if isinstance(link, dict):
                            urls.append(link.get("*") or link.get("url"))
        for url in urls:
            parsed = reference_locator(url)
            if parsed:
                locator, host, _ = parsed
                scheme = urlsplit(locator).scheme
                _add(rows, scheme + "://" + host + "/", "PROVIDER_METADATA", source)
    return sorted(rows.values(), key=lambda r: r["reference_id"])
