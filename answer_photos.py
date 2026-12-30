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
from pathlib import Path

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


def _load_catalogue():
    path = Path(__file__).resolve().parent / "data" / "answer_photo_catalogue.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or len(rows) > 5000:
            return ()
        photos = tuple(Photo(**row) for row in rows)
        for item in photos:
            if (not all(isinstance(x, str) and x.strip() for x in (
                    item.name, item.entity_id, item.caption, item.locality, item.source_url,
                    item.license, item.artist, item.asset_sha256, item.admin_code))
                    or type(item.year) is not int or not 1800 <= item.year <= 2100
                    or not re.fullmatch(r"CC0 1\.0|CC BY(?:-SA)? [234]\.0", item.license)
                    or item.name not in item.caption):
                return ()
        return photos
    except (OSError, ValueError, TypeError, RecursionError):
        return ()


CATALOGUE = _load_catalogue()

# These two landmarks do not yet have a dedicated entry in the recognizer.
# A parent is allowed solely as a qualifier in an explicit full photo request.
PARENTS = {"photo:ngo-mon-hue": "dst:hue", "photo:khue-van-cac-ha-noi": "dst:ha-noi"}


def _norm(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def _match(message):
    if not isinstance(message, str) or len(message) > 256:
        return None
    query = _norm(message).rstrip(".?!").strip()
    request = re.fullmatch(
        r"(?:(?:hãy |vui lòng )?(?:cho (?:tôi |mình |anh |em )?)?(?:xem |gửi )?)"
        r"(?:ảnh|hình ảnh|hình)(?: chụp| tư liệu| minh họa)?(?: của| về)? (.+)", query)
    intro = re.fullmatch(
        r"(?:(?:hãy |viết bài |viết một bài )?(?:giới thiệu|thuyết minh|tổng quan|kiến trúc)"
        r"(?: về| của)? )?(.+)", query)
    subject = (request or intro).group(1) if request or intro else ""
    matches = [p for p in CATALOGUE if subject in (
        _norm(p.name), _norm(p.name + " " + p.locality), _norm(p.name + ", " + p.locality))]
    if len(matches) == 1:
        return matches[0], bool(request), subject != _norm(matches[0].name)
    return None


def _available(photo):
    key = warehouse.commons_file_key(photo.source_url)
    if (not key or not warehouse.attribution_metadata_present(photo.license, photo.artist)
            or not re.fullmatch(r"[a-f0-9]{64}", photo.asset_sha256)):
        return False
    index, _ = warehouse._read_index()
    for record in index["records"]:
        if warehouse._is_blocked_record(record) and (
                warehouse.commons_file_key(record.get("source_url")) == key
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
    if photo.license == "CC0 1.0":
        license_url = "https://creativecommons.org/publicdomain/zero/1.0/"
    else:
        _, family, version = photo.license.split()
        license_url = f"https://creativecommons.org/licenses/{family.lower()}/{version}/"
    return {
        "status": "REVIEWED_PHOTO", "entity_id": photo.entity_id, "entity_name": photo.name,
        "url": "/static/answer-photos/" + photo.asset_sha256 + ".jpg",
        "asset_sha256": photo.asset_sha256, "caption": photo.caption, "year": photo.year,
        "artist": photo.artist, "source_url": photo.source_url, "license": photo.license,
        "license_url": license_url,
    }


def request_subject(message, recognize):
    """Interpret an exact photo title before generic intent words such as Gió.

    Only the complete approved title (optionally its locality) can supply a
    photo-specific subject. Never infer one from a city, topic or substring.
    Do not mutate the recognition index or turn a photo into a geographic fact.
    """
    match = _match(message)
    if not match or not match[1]:
        return None
    photo, _, qualified = match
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
            "answer": f"Ảnh tư liệu chụp năm {photo.year}. {photo.caption}",
        }
    else:
        if intent == "MEDIA" or photo.name not in (result.get("answer") or ""):
            return result, []
        if status == "UNKNOWN" and not evidence:
            # Preserve the uncertainty notice and the original text.
            display = result
        elif (status in {"PARTIAL", "VERIFIED"} and evidence
              and all(r.get("entity_id") == photo.entity_id and r.get("subject") == photo.name
                      and r.get("status") == "VERIFIED" for r in evidence)
              and any(r.get("claim_key") in {"overview", "topic:27", "ARCHITECTURE"}
                      and photo.name in (r.get("fact") or "") and r.get("source_urls")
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
    if not images and result.get("photo_reference_id"):
        # The inventory may have been withdrawn since initial resolution.
        return {"intent": "MEDIA", "data_status": "UNKNOWN", "confidence": "LOW",
                "knowledge_evidence": [], "answer": "Ảnh tư liệu chưa sẵn sàng."}, []
    return display, images
