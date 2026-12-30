"""Photo captions for fresh chat replies, isolated from factual verification.

The catalogue binds reviewed JPEG renditions to specific landmarks. Adding a
record requires checking the actual rendition, its subject and reuse terms.
No remote search, relevance score, or inference from a parent destination.
"""
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

import media_warehouse as warehouse

PHOTO_DIR = Path(__file__).resolve().parent / "static" / "answer-photos"
MAX_BYTES = 512 * 1024


@dataclass(frozen=True)
class Photo:
    entity_id: str
    name: str
    locality: str
    caption: str
    year: int
    artist: str
    license: str
    source_url: str
    asset_sha256: str
    admin_code: str
    context_id: str = ""
    context_name: str = ""
    memorial_topic: str = ""
    date_type: str = "captured"
    taken_on: str = ""
    published_on: str = ""


# These licences apply only to reviewed local renditions. They do not
# authorize arbitrary search results or modify the warehouse's CC policy.
TERMS = {"Pexels License": "https://www.pexels.com/license/",
         "Unsplash License": "https://unsplash.com/license"}


def source_key(url, *, block=False):
    """Use the original photo ID across translated slugs and tracking links."""
    if not isinstance(url, str) or not url or len(url) > 1800 or any(c.isspace() for c in url):
        return None
    try:
        u = urlsplit(url)
        # Accept the default port only in a withdrawal record. Display links
        # must still match the canonical URL on the reviewed source page.
        if (u.scheme != "https" or u.username is not None or u.password is not None
                or (u.port is not None and not (block and u.port == 443))):
            return None
        if not block and (u.query or u.fragment or u.netloc != u.hostname):
            return None
        if u.hostname == "commons.wikimedia.org":
            return warehouse.commons_file_key(url)
        path = unquote(u.path, errors="strict") if block else u.path
        if block:
            path = re.sub(r"^/[a-z]{2}(?:-[a-z]{2})?/", "/", path, flags=re.I)
        if u.hostname == "www.pexels.com" or (block and u.hostname == "pexels.com"):
            m = re.fullmatch(r"/photo/(?:[a-z0-9-]+-)?([1-9][0-9]{2,15})/?", path)
            if block and not m:
                m = re.fullmatch(r"/[^/]+/(?:[^/]+-)?([1-9][0-9]{2,15})/?", path)
            return "pexels:" + m[1] if m else None
        if u.hostname == "unsplash.com" or (block and u.hostname == "www.unsplash.com"):
            m = re.fullmatch(r"/photos/(?:[a-z0-9-]+-)?([a-zA-Z0-9_-]{11})/?", path)
            if block and not m:
                m = re.fullmatch(r"/[^/]+/(?:[^/]+-)?([a-zA-Z0-9_-]{11})/?", path)
            return "unsplash:" + m[1] if m else None
    except (ValueError, UnicodeError):
        pass
    return None


def _approved_credit(photo):
    key = source_key(photo.source_url)
    if (not key or not isinstance(photo.artist, str) or not photo.artist.strip()
            or photo.artist.strip().casefold() in {"unknown", "n/a", "review_required", "không rõ", "chưa xác minh"}
            or type(photo.year) is not int or not 1800 <= photo.year <= date.today().year):
        return False
    if key.startswith("commons-file:"):
        return (photo.date_type == "captured" and not photo.taken_on and not photo.published_on
                and re.fullmatch(r"CC0 1\.0|CC BY(?:-SA)? [234]\.0", photo.license) is not None
                and warehouse.attribution_metadata_present(photo.license, photo.artist))
    if (photo.license not in TERMS or not key.startswith(photo.license.split()[0].lower() + ":")
            or not isinstance(photo.published_on, str) or not isinstance(photo.taken_on, str)):
        return False
    try:
        published = date.fromisoformat(photo.published_on)
        taken = date.fromisoformat(photo.taken_on) if photo.taken_on else None
        return (published.isoformat() == photo.published_on and published <= date.today()
                and (not taken or (taken <= published and taken.isoformat() == photo.taken_on))
                and photo.date_type == ("captured" if taken else "published")
                and photo.year == (taken or published).year)
    except ValueError:
        return False


def _when(photo):
    if photo.date_type == "published":
        return f"đăng năm {photo.year}, chưa xác nhận năm chụp"
    return f"chụp năm {photo.year}"


def _load_catalogue(filename):
    path = Path(__file__).resolve().parent / "data" / filename
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or len(rows) > 5000:
            return ()
        # Keep all title bindings, even a held one, so a release restriction
        # cannot resolve a collision in favour of another landmark. Rights,
        # timestamps and bytes are verified for each image before delivery.
        photos = tuple(Photo(**row) for row in rows)
        for item in photos:
            if (not all(isinstance(x, str) and x.strip() for x in (
                    item.name, item.entity_id, item.caption, item.locality, item.source_url,
                    item.license, item.artist, item.asset_sha256, item.admin_code))
                    or item.name not in item.caption):
                return ()
        return photos
    except (OSError, ValueError, TypeError, RecursionError):
        return ()


CATALOGUE = _load_catalogue("answer_photo_catalogue.json")
OTHER_VIEWS = _load_catalogue("answer_photo_views.json")


def other_views(photo):
    # The editorial order is explicit. Never use publication time as EXIF.
    return tuple(v for v in OTHER_VIEWS
                 if (v.entity_id, v.name, v.locality, v.admin_code) ==
                    (photo.entity_id, photo.name, photo.locality, photo.admin_code)
                 and v.asset_sha256 != photo.asset_sha256 and source_key(v.source_url) != source_key(photo.source_url))


# These two landmarks do not yet have a dedicated entry in the recognizer.
# A parent is allowed solely as a qualifier in an explicit full photo request.
PARENTS = {"photo:ngo-mon-hue": "dst:hue", "photo:khue-van-cac-ha-noi": "dst:ha-noi"}


def _norm(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


@lru_cache(maxsize=2)
def _title_index(catalogue):
    # Index each exact spelling once. A title shared by multiple distinct
    # records must never be resolved by catalogue order.
    index = {}
    for photo in catalogue:
        titles = {_norm(photo.name), _norm(photo.name + " " + photo.locality),
                  _norm(photo.name + ", " + photo.locality)}
        for title in titles:
            index[title] = None if title in index else photo
    return index


def _match(message):
    if not isinstance(message, str) or len(message) > 256:
        return None
    query = _norm(message).rstrip(".?!").strip()
    request = re.fullmatch(
        r"(?:(?:hãy |vui lòng )?(?:cho (?:tôi |mình |anh |em )?)?(?:xem |gửi )?)"
        r"(?:ảnh|hình ảnh|hình)(?: chụp| tư liệu| minh họa|(?P<other> khác)| từ (?P<provider>pexels|unsplash|wikimedia commons))?"
        r"(?: của| về)? (?P<title>.+)", query)
    intro = re.fullmatch(
        r"(?:(?:hãy |viết bài |viết một bài )?(?:giới thiệu|thuyết minh|tổng quan|kiến trúc)"
        r"(?: về| của)? )?(.+)", query)
    subject = request["title"] if request else (intro[1] if intro else "")
    photo = _title_index(CATALOGUE).get(subject)
    if photo is not None:
        if request and request["other"]:
            views = other_views(photo)
            if not views:
                return None
            photo = views[0]
        elif request and request["provider"]:
            family = {"pexels": "pexels:", "unsplash": "unsplash:",
                      "wikimedia commons": "commons-file:"}[request["provider"]]
            found = [v for v in (photo, *other_views(photo)) if (source_key(v.source_url) or "").startswith(family)]
            if len(found) != 1:
                return None
            photo = found[0]
        return photo, bool(request), subject != _norm(photo.name)
    return None


def _available(photo):
    key = source_key(photo.source_url)
    if (not key or not _approved_credit(photo)
            or not re.fullmatch(r"[a-f0-9]{64}", photo.asset_sha256)):
        return False
    index, _ = warehouse._read_index()
    for record in index["records"]:
        if warehouse._is_blocked_record(record) and (
                source_key(record.get("source_url"), block=True) == key
                or record.get("asset_sha256") == photo.asset_sha256
                or warehouse.retained_media_sha256(record) == photo.asset_sha256):
            return False
    path = PHOTO_DIR / (photo.asset_sha256 + ".jpg")
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    return (len(data) <= MAX_BYTES and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
            and hashlib.sha256(data).hexdigest() == photo.asset_sha256)


def credit(photo):
    if photo.license in TERMS:
        license_url = TERMS[photo.license]
    elif photo.license == "CC0 1.0":
        license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    else:
        _, family, version = photo.license.split()
        license_url = f"https://creativecommons.org/licenses/{family.lower()}/{version}/"
    return {
        "status": "REVIEWED_PHOTO", "entity_id": photo.entity_id, "entity_name": photo.name,
        "url": "/static/answer-photos/" + photo.asset_sha256 + ".jpg",
        "asset_sha256": photo.asset_sha256, "caption": photo.caption, "year": photo.year,
        "artist": photo.artist, "source_url": photo.source_url, "license": photo.license,
        "license_url": license_url, "date_type": photo.date_type,
        "taken_on": photo.taken_on, "published_on": photo.published_on,
    }


def request_subject(message, recognize, *, site_intro=False):
    """Interpret an exact photo title before generic intent words such as Gió.

    Only the complete approved title (optionally its locality) can supply a
    photo-specific subject. Never infer one from a city, topic or substring.
    Do not mutate the recognition index or turn a photo into a geographic fact.
    """
    match = _match(message)
    if not match or (not site_intro and not match[1]):
        return None
    photo, explicit, qualified = match
    if site_intro and (explicit or not photo.entity_id.startswith("photo:")
                       or not _norm(message).startswith(("giới thiệu ", "thuyết minh ", "tổng quan "))):
        return None
    resolved = recognize(message)
    entities = resolved.get("entities", [])
    if resolved.get("ambiguities") or not isinstance(entities, list) or len(entities) > 1:
        return None
    if entities:
        row = entities[0]
        if not isinstance(row, dict) or row.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
            return None
        key = (row.get("entity_id"), row.get("name"))
        if key != (photo.entity_id, photo.name):
            expected_context = (photo.context_id and key == (photo.context_id, photo.context_name)
                                and photo.context_name in photo.name and row.get("admin_code") == photo.admin_code)
            known_parent = (qualified and photo.entity_id in PARENTS
                            and key == (PARENTS[photo.entity_id], photo.locality))
            if not (expected_context or known_parent):
                return None
    elif not photo.entity_id.startswith("photo:"):
        return None
    return {"entity_id": photo.entity_id, "name": photo.name, "entity_type": "LANDMARK",
            "recognition_status": "PHOTO_REFERENCE_ONLY"}


def reference_answer(message, subject):
    """Bind a caption to the request. Check the asset again at display time."""
    result = {"ok": True, "query": message, "intent": "MEDIA", "intents": ["MEDIA"],
              "places": [], "subjects": [subject], "data_status": "UNKNOWN",
              "answer": "Chưa có ảnh phù hợp đã được đối chiếu cho yêu cầu này.",
              "confidence": "LOW", "knowledge_evidence": [], "predicted_questions": []}
    display, images = illustrate(message, result)
    if images:
        return {**display, "intents": ["MEDIA"], "photo_reference_id": subject["entity_id"]}
    return result


def _site_uncertainty(message, subject):
    """Build the introduction response independently of any photo or caption."""
    guide = _norm(message).startswith("thuyết minh ")
    target = "bài thuyết minh" if guide else "bài giới thiệu"
    intent = "GUIDE_SCRIPT" if guide else "DESTINATION"
    return {"ok": True, "query": message, "intent": intent, "intents": [intent],
            "places": [], "subjects": [subject], "data_status": "UNKNOWN",
            "confidence": "LOW", "knowledge_evidence": [], "predicted_questions": [],
            "answer": f"Chưa đủ dữ kiện đã xác minh để viết {target} về {subject['name']}."}


def site_observation(message, recognize):
    """A bounded visual description, never a guide script about the parent city.

    Only used for a complete title that has an editorial identity but no
    dedicated record in the main recognizer. A later exact knowledge identity
    or a collision automatically retires this fallback.
    """
    subject = request_subject(message, recognize, site_intro=True)
    if not subject:
        return None
    result = _site_uncertainty(message, subject)
    _, images = illustrate(message, result)
    if not images:
        return result
    photo = _match(message)[0]
    return {**result, "photo_reference_id": photo.entity_id, "media_freshness_verified": False,
            "answer": f"Quan sát ảnh tư liệu {_when(photo)}. {photo.caption}\n" + result["answer"]}


def _identity(result, photo, explicit, qualified):
    matched = False
    for field in ("subjects", "places"):
        rows = result.get(field)
        if rows is None or rows == []:
            continue
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            return False
        row = rows[0]
        if row.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
            return False
        key = (row.get("entity_id"), row.get("name"))
        if key == (photo.entity_id, photo.name):
            matched = True
        elif not (explicit and qualified and field == "places" and photo.entity_id in PARENTS
                  and key == (PARENTS[photo.entity_id], photo.locality)):
            return False
    return matched or (explicit and photo.entity_id in PARENTS)


def _illustrate(message, result):
    match = _match(message)
    if not match or result.get("ok") is False or any(result.get(k) for k in (
            "error", "media_evidence", "media_inventory_audit", "pending_clarification",
            "ambiguities", "unresolved_specific", "field_task", "guide_choices", "operations",
            "weather_impact", "mutation", "itinerary")):
        return result, []
    if (result.get("scope_resolution") or {}).get("state") == "UNRESOLVED_IDENTITY":
        return result, []
    photo, explicit, qualified = match
    if not _identity(result, photo, explicit, qualified):
        return result, []
    evidence = result.get("knowledge_evidence") or []
    status = result.get("data_status")
    intent = result.get("intent")
    if intent not in {"MEDIA", "DESTINATION", "GENERAL_QA", "ARCHITECTURE", "RELIGION", "SHOPPING",
                      "GUIDE_NARRATION", "GUIDE_SCRIPT", "NATURE"}:
        return result, []
    if explicit:
        # Only fill the empty photo response. Never revise a factual answer or
        # promote photo metadata into knowledge, history or a signed context.
        parent_only = (qualified and photo.entity_id in PARENTS and status == "REFERENCE"
                       and intent == "GENERAL_QA" and not result.get("subjects")
                       and (result.get("places") or [{}])[0].get("entity_id") == PARENTS[photo.entity_id])
        local_reference = (status == "REFERENCE" and intent == "MEDIA"
                           and result.get("photo_reference_id") == photo.entity_id)
        if evidence or not (status == "UNKNOWN" or parent_only or local_reference):
            return result, []
        display = {
            "ok": True, "intent": "MEDIA", "query": message, "confidence": "MEDIUM",
            "subjects": [{"entity_id": photo.entity_id, "name": photo.name}],
            "places": [], "knowledge_evidence": [], "data_status": "REFERENCE",
            "predicted_questions": [], "media_freshness_verified": False,
            "answer": f"Ảnh tư liệu {_when(photo)}. {photo.caption}",
        }
    else:
        if intent == "MEDIA" or _norm(photo.name) not in _norm(result.get("answer") or ""):
            return result, []
        if status == "UNKNOWN" and not evidence:
            # Preserve the uncertainty notice and the original text.
            display = result
        elif (status == "REFERENCE" and intent == "DESTINATION" and len(evidence) == 1
              and evidence[0].get("source") == "HDVIA Destination Catalog"
              and evidence[0].get("claim_key") == "DESTINATION"
              and evidence[0].get("status") == "REFERENCE"
              and evidence[0].get("subject") == photo.name
              and evidence[0].get("entity_id") in (None, photo.entity_id)
              and _norm(photo.name) in _norm(evidence[0].get("fact") or "")):
            display = result
        elif (status in {"PARTIAL", "VERIFIED"} and evidence
              and all(r.get("entity_id") == photo.entity_id and r.get("subject") == photo.name
                      and r.get("status") == "VERIFIED" for r in evidence)
              and any((r.get("claim_key") in {"overview", "topic:27", "topic:16", "ARCHITECTURE"}
                       or (r.get("claim_key") == "topic:12" and photo.memorial_topic == "topic:12"))
                      and _norm(photo.name) in _norm(r.get("fact") or "") and r.get("source_urls")
                      for r in evidence)):
            display = result
        else:
            return result, []
    return (display, [credit(photo)]) if _available(photo) else (result, [])


def illustrate(message, result):
    """Return an independent display result and zero or one current photo."""
    try:
        display, images = _illustrate(message, result)
    except (AttributeError, ValueError, TypeError, OSError, RecursionError):
        display, images = result, []
    if not images and isinstance(result, dict) and result.get("photo_reference_id"):
        # Rebuild an introduction from the exact subject only. Never reuse
        # withdrawn observations, credits or nested metadata from the answer.
        if (result.get("intent") in ("DESTINATION", "GUIDE_SCRIPT")
                and result.get("data_status") == "UNKNOWN" and result.get("query") == message
                and result.get("subjects") and not result.get("ambiguities")):
            subject = request_subject(message, lambda _: {"entities": result["subjects"]}, site_intro=True)
            if subject and subject["entity_id"] == result["photo_reference_id"]:
                return _site_uncertainty(message, subject), []
        return {"intent": "MEDIA", "data_status": "UNKNOWN", "confidence": "LOW",
                "knowledge_evidence": [], "answer": "Ảnh tư liệu chưa sẵn sàng."}, []
    return display, images
