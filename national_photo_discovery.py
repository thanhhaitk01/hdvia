"""Rotating Vietnamese landmark searches. Metadata and review only.

No free-text input, remote image fetch, keys, paid services, or grant path.
The existing candidate-only worker owns execution and the encrypted handoff.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from answer_photos import CATALOGUE, OTHER_VIEWS, source_key
from image_entity_resolution import VerifiedImageResolver, _compatible_subject, _external_photo, normalize
from knowledge_recognition import build_index, PROVINCES_CURRENT
import media_warehouse as warehouse
from provider_budget import provider_budget, remaining
from public_apis import PublicProvider, openverse_image_search, production_provider_hold
from research_task_admission import research_stopped, local_execution_guard
from source_intake_contract import route_candidates
from source_registry import get_source
from universal_connector_manager import UniversalConnectorManager


SOURCES = {"openverse": "https://api.openverse.org/v1/images/",
           "wikimedia_commons": "https://commons.wikimedia.org/w/api.php"}
NOTICE = "HDVIA sử dụng Openverse. Openverse không chứng nhận hoặc bảo trợ HDVIA."
# Explicit search aliases only. Neither a translation nor a title proves identity.
SEARCH_NAMES = {
    ("48", "Cầu Rồng"): "Dragon Bridge",
    ("48", "Chùa Cầu"): "Japanese Covered Bridge",
    ("48", "Phố cổ Hội An"): "Hoi An Ancient Town",
    ("48", "Ngũ Hành Sơn"): "Marble Mountains",
    ("48", "Cầu Vàng"): "Golden Bridge",
    ("48", "Bán đảo Sơn Trà"): "Son Tra Peninsula",
    ("79", "Chợ Bến Thành"): "Ben Thanh Market",
    ("22", "Vịnh Hạ Long"): "Ha Long Bay",
    ("04", "Thác Bản Giốc"): "Ban Gioc Waterfall",
    ("19", "Hồ Ba Bể"): "Ba Be Lake",
    ("44", "Động Phong Nha"): "Phong Nha Cave",
    ("46", "Ngọ Môn"): "Meridian Gate",
    ("68", "Ga Đà Lạt"): "Dalat Railway Station",
    ("56", "Tháp Bà Ponagar"): "Po Nagar Cham Towers",
    ("92", "Chợ nổi Cái Răng"): "Cai Rang Floating Market",
}
PROVINCES = {r["code"]: re.sub(r"^(?:Tỉnh|Thành phố) ", "", r["name"]) for r in PROVINCES_CURRENT}
REJECT = re.compile(r"\b(?:ai generated|generative ai|midjourney|rendering|drawing|illustration|map|"
                    r"logo|avatar|poster|screenshot|mo hinh|tranh ve|ban do|3d render|replica)\b")


def inventory():
    """Never guess a parent for an ambiguous name or a provisional commune."""
    rows, by_code = {}, defaultdict(list)
    for matches in build_index()[0][False].values():
        for key, record in matches.items():
            code, name = record.get("admin_code"), record.get("name")
            if (not record.get("is_geographic") or code not in PROVINCES
                    or record.get("recognition_status") not in ("NAME_REFERENCE", "CATALOG")
                    or record.get("entity_type") in ("PROVINCE", "COMMUNE")
                    or not isinstance(name, str) or not normalize(name)):
                continue
            rows[key] = (name, code, record.get("parent_destination") or PROVINCES[code])
    for p in CATALOGUE:
        if p.admin_code in PROVINCES:
            if p.entity_id in rows and rows[p.entity_id][:2] != (p.name, p.admin_code):
                raise ValueError("Photo and recognition identities disagree")
            rows[p.entity_id] = (p.name, p.admin_code, p.locality)
    multiplicity = Counter(normalize(name) for name, _, _ in rows.values())
    media = defaultdict(list)
    for p in CATALOGUE + OTHER_VIEWS:
        media[p.entity_id].append(p)
    for key, (name, code, locality) in rows.items():
        if multiplicity[normalize(name)] != 1:
            continue
        views = media.get(key, [])
        families = {urlsplit(p.source_url).hostname for p in views}
        reason = "MISSING" if not views else "ONE_SOURCE" if len(families) == 1 else "REFRESH"
        year = max((p.year for p in views if p.date_type == "captured"), default=0)
        by_code[code].append({"entity_id": key, "name": name, "admin_code": code, "locality": locality,
                              "priority": reason, "latest_capture_year": year or None})
    def priority(row):
        return (("MISSING", "ONE_SOURCE", "REFRESH").index(row["priority"]),
                row["latest_capture_year"] or 0, row["entity_id"])
    for group in by_code.values():
        group.sort(key=priority)
    # Interleave provinces so a long destination list cannot starve a small one.
    return [by_code[c][i] for i in range(max(map(len, by_code.values()), default=0))
            for c in sorted(by_code) if i < len(by_code[c])]


def _queries(target, cycle):
    name, code = target["name"], target["admin_code"]
    local = target["locality"]
    words = name if normalize(local) in normalize(name) else name + " " + local
    alias = SEARCH_NAMES.get((code, name))
    search = alias or normalize(name)
    region = normalize(local)
    if region not in search.lower():
        search += " " + region
    return (words + " Vietnam", search + " Vietnam")[cycle % 2]


def plan(day=None):
    rows = inventory()
    n = len(rows)
    if not n:
        return []
    slot = ((day or datetime.now(timezone.utc).date()) - date(2026, 1, 1)).days
    # Absolute UTC slots work on ephemeral runners. One independent search,
    # four Commons lookups including the same subject as a cross-check.
    schedule = [("openverse", slot), ("wikimedia_commons", slot)]
    for i in range(3):
        pos = slot * 3 + i + 1
        if pos % n == slot % n:
            pos += 3
        schedule.append(("wikimedia_commons", pos))
    result, seen = [], set()
    for provider, position in schedule:
        cycle, index = divmod(position, n)
        if (provider, index) in seen:
            continue
        seen.add((provider, index))
        target = rows[index]
        q = _queries(target, cycle + (provider == "openverse"))
        if len(q) > 160:
            continue
        result.append({**target, "provider": provider, "query": q, "publication_authorized": False})
    return result


def _date_hint(value):
    # No inference from provider publication, upload or index timestamps.
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ]\d\d:\d\d:\d\dZ?)?", value):
        return None
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        return None
    return d.isoformat() if date(1839, 1, 1) <= d <= date.today() else None


def _parse(provider, row):
    if provider == "openverse":
        item = _external_photo(row)
        if not item or not row.get("license_version"):
            return None
        origin = item["_origin"]["source"]
        data = row
        key = "openverse:" + row["id"]
        taken = None
    elif provider == "wikimedia_commons":
        item = VerifiedImageResolver._imageinfo(row)
        if not item or not warehouse.attribution_metadata_present(item.get("license"), item.get("artist")):
            return None
        data = row["imageinfo"][0]
        key = warehouse.commons_file_key(item["source_url"])
        if (not key or urlsplit(item["url"]).hostname != "upload.wikimedia.org"
                or data.get("mime") not in ("image/jpeg", "image/webp", "image/png")):
            return None
        origin = "wikimedia"
        taken = _date_hint(((data.get("extmetadata") or {}).get("DateTimeOriginal") or {}).get("value"))
    else:
        return None
    w, h = data.get("width"), data.get("height")
    if (not all(type(v) is int and 500 <= v <= 50000 for v in (w, h)) or max(w, h) < 960
            or not warehouse._media_https_url(item.get("url")) or not warehouse._media_https_url(item.get("source_url"))
            or not item.get("artist") or len(item["artist"]) > 250 or len(item["title"]) > 350
            or item["artist"].strip().casefold() in {"unknown", "n/a", "không rõ", "chưa xác minh"}):
        return None
    # Persist a small provenance pointer, never the asset or signed URLs.
    landing = urlsplit(item["source_url"])
    if landing.query or landing.fragment or len(item["source_url"]) > 1200:
        return None
    return item, key, origin, w, h, taken


def _phrase(text, part):
    return bool(part) and " " + part + " " in " " + text + " "


def _lead(target, row, held):
    parsed = _parse(target["provider"], row)
    if not parsed:
        return None
    item, key, origin, width, height, taken = parsed
    if (key in held or item["source_url"] in held or item["url"] in held
            or (source_key(item["source_url"], block=True) or "") in held):
        return None
    name, code = target["name"], target["admin_code"]
    title = normalize(item["title"])
    alias = SEARCH_NAMES.get((code, name))
    if (not _compatible_subject(name, item) or REJECT.search(title)
            or not any(_phrase(title, normalize(n)) for n in (name, alias) if n)):
        return None
    # A title about an entire destination is a lead only. Keep the locality
    # separate from the name, so a repeated city name cannot prove itself.
    context = normalize(str(item.get("description", ""))[:1200] + " " + item["title"])
    where = {normalize(s) for s in (target["locality"], PROVINCES[code])} - {normalize(name)}
    if not any(_phrase(context, s) for s in where):
        if where or not (_phrase(context, "vietnam") or _phrase(context, "viet nam")):
            return None
    if any(_phrase(title, normalize(province)) for c, province in PROVINCES.items()
           if c != code and normalize(province) not in normalize(name)):
        return None
    return {"entity_id": target["entity_id"], "admin_code": code, "subject": name,
            "reference_id": key, "origin": origin, "source_url": item["source_url"],
            "artist": item["artist"], "license_hint": item["license"], "width": width, "height": height,
            "capture_hint": taken, "state": "REVIEW_REQUIRED", "publication_authorized": False,
            "identity_verified": False, "rights_verified": False, "pixels_checked": False}


def shortlist(target, data, held=()):
    """Diversity before a second view from the same source. No verification by score."""
    if not isinstance(data, dict) or data.get("error"):
        return []
    if target["provider"] == "openverse":
        rows = data.get("results")
    else:
        query = data.get("query")
        pages = query.get("pages") if isinstance(query, dict) else None
        rows = list(pages.values()) if isinstance(pages, dict) else []
    if not isinstance(rows, list):
        return []
    leads = []
    for row in rows[:5]:
        try:
            candidate = _lead(target, row, held)
            if candidate:
                leads.append(candidate)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError, UnicodeError):
            continue
    leads.sort(key=lambda r: (r["capture_hint"] or "", min(r["width"], r["height"]), r["width"] * r["height"]),
               reverse=True)
    selected, ids, urls, hosts, repeats = [], set(), set(), set(), []
    for lead in leads:
        host = urlsplit(lead["source_url"]).hostname
        if lead["reference_id"] in ids or lead["source_url"] in urls:
            continue
        ids.add(lead["reference_id"])
        urls.add(lead["source_url"])
        (repeats if host in hosts else selected).append(lead)
        hosts.add(host)
    return (selected + repeats)[:3]


def _allowed():
    return (os.getenv("HDVIA_AUTOMATION_STOP") == "0" and not research_stopped()
            and os.getenv("HDVIA_LEARNING_CANDIDATE_ONLY") == "1"
            and os.getenv("HDVIA_LEARNING_MODE") in {"manual", "scheduled"}
            and os.getenv("VERCEL_ENV") != "production")


def _search(target):
    """One request at most. Use fixed open media endpoints and the current source policy."""
    source = target["provider"]
    task = {"domain": "MEDIA", "review_lane": True, "review_source_allowlist": [source]}
    eligible, _ = route_candidates(task, can_collect=UniversalConnectorManager.CONNECTED.__contains__)
    policy = get_source(source)
    if (not _allowed() or source not in eligible or production_provider_hold(source)
            or policy.get("base_url") != SOURCES[source] or policy.get("policy") != "ALLOWED_AUTO"
            or policy.get("requires_key") or policy.get("credential_env")):
        return {"ok": False, "disabled": True}
    if source == "openverse":
        return openverse_image_search(target["query"], limit=5, independent_reference_only=True)
    if source != "wikimedia_commons" or os.getenv("HDVIA_LIVE_WIKIDATA", "1") not in ("1", "true", "on"):
        return {"ok": False, "disabled": True}
    return PublicProvider(source, "https://commons.wikimedia.org", "Wikimedia Commons").get(
        "/w/api.php", {"action": "query", "format": "json", "generator": "search",
                      "gsrsearch": target["query"] + " filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 5,
                      "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime"},
        timeout=6, max_attempts=1, follow_redirects=False)


def _snapshot():
    index, _ = warehouse._read_index()
    known = {source_key(p.source_url, block=True) for p in CATALOGUE + OTHER_VIEWS}
    for row in index["records"]:
        for k in ("source_url", "url", "image_url"):
            url = row.get(k)
            if isinstance(url, str):
                known.update([url, source_key(url, block=True)])
    return known


def _collect(targets, known):
    stopped, rows = set(), []
    for target in targets[:5]:
        if not _allowed():
            return None
        provider = target["provider"]
        if provider in stopped or (remaining() is not None and remaining() < .1):
            continue
        entry = {**target, "status": "UNAVAILABLE", "leads": []}
        rows.append(entry)
        try:
            reply = _search(target)
            if (reply.get("disabled") or reply.get("status_code") in {401, 402, 403, 429, 503}
                    or reply.get("provider_error_code") in {"maxlag", "ratelimited", "readonly"}
                    or reply.get("failure_class") == "RATE_LIMIT_COOLDOWN"):
                stopped.add(provider)
                entry["status"] = "HOLD_PROVIDER"
                continue
            data = reply.get("data")
            if (reply.get("ok") is not True or reply.get("status_code") != 200 or reply.get("error")
                    or reply.get("provider") != provider or not isinstance(data, dict) or data.get("error")):
                continue
            if provider == "openverse":
                if not isinstance(data.get("results"), list):
                    continue
            elif not isinstance(data.get("query", {}).get("pages"), dict) and "batchcomplete" not in data:
                continue
            leads = shortlist(target, data, known)
            entry.update(status="REVIEW_REQUIRED" if leads else "NO_ELIGIBLE_LEAD", leads=leads)
            for lead in leads:
                known.update([lead["reference_id"], lead["source_url"]])
        except (OSError, ValueError, AttributeError, TypeError, KeyError, TimeoutError):
            continue
    return rows


def discover(root):
    """Candidate handoff only. Never run on a chat request or touch the public index."""
    from continuous_learning_worker import save
    state = {"state": "HOLD_AUTOMATION", "publication_authorized": False, "asset_downloads": 0,
             "notice": NOTICE, "review_required": True}
    if not _allowed():
        return state
    with local_execution_guard(root, "media:national-photo-discovery") as acquired:
        if not acquired or not _allowed():
            return {**state, "state": "HOLD_BUSY_OR_STOP"}
        day = datetime.now(timezone.utc).date()
        path = Path(root) / "data/acquisition" / ("photo_review_" + day.isoformat() + ".json")
        if path.exists() or path.is_symlink():
            return {**state, "state": "HOLD_ALREADY_ATTEMPTED"}
        try:
            known, targets = _snapshot(), plan(day)
        except (OSError, ValueError, TypeError, RuntimeError):
            return {**state, "state": "HOLD_INVENTORY"}
        if not _allowed() or not targets:
            return state
        # Keep an interrupted day on hold. Never replay uncertain provider usage.
        save(path, {**state, "state": "IN_PROGRESS", "day": day.isoformat()})
        with provider_budget(24):
            rows = _collect(targets, known)
        if rows is None or not _allowed():
            return state
        count = sum(len(r["leads"]) for r in rows)
        good = sum(r["status"] in {"REVIEW_REQUIRED", "NO_ELIGIBLE_LEAD"} for r in rows)
        summary = {**state, "day": day.isoformat(), "searches_planned": len(targets),
                   "results_read": good, "leads_for_review": count,
                   "state": ("METADATA_REVIEW" if good == len(targets) else
                             "PARTIAL_SEARCH" if good else "HOLD_NO_SEARCH_RESULTS")}
        save(path, {**summary, "searches": rows})
        return summary


def review_file(entity_id, path):
    """Local operator tool. Neither the network worker nor the chat can supply paths."""
    from qa.photo_geometry_review import compare_photo_geometry, MAX_INPUT
    target = Path(path)
    if target.is_symlink() or not target.is_file() or target.stat().st_size > MAX_INPUT:
        raise ValueError("Expected a bounded local JPEG")
    references = [p for p in CATALOGUE + OTHER_VIEWS if p.entity_id == entity_id]
    if not references:
        raise ValueError("No reviewed reference for this subject")
    with target.open("rb") as stream:
        raw = stream.read(MAX_INPUT + 1)
    return [{"reference": p.asset_sha256, **compare_photo_geometry(p, raw)} for p in references]
