"""Photo captions for fresh chat replies, isolated from factual verification.

The catalogue binds reviewed JPEG renditions to specific landmarks. Adding a
record requires checking the actual rendition, its subject and reuse terms.
No remote search, relevance score, or inference from a parent destination.
"""
import hashlib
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


# Commons renditions, scaled for display. Do not silently swap revisions.
CATALOGUE = (
    Photo("poi:dragon-bridge-da-nang", "Cầu Rồng", "Đà Nẵng",
          "Cầu Rồng bắc qua sông Hàn, Đà Nẵng, nhìn từ bờ sông vào ban đêm.",
          2019, "Supanut Arunoprayote", "CC BY 4.0",
          "https://commons.wikimedia.org/wiki/File:Da_Nang_Dragon_Bridge_%28II%29.jpg",
          "87763039e09c8a8d385377d23db4469b9e0fd6d87d5961578b7d842c5fc17a9b"),
    Photo("rec:6b47a29bc2d37589f2b7", "Vịnh Hạ Long", "Quảng Ninh",
          "Những đảo đá trên Vịnh Hạ Long, Quảng Ninh, nhìn từ mặt nước.",
          2022, "Shyamal", "CC BY-SA 4.0",
          "https://commons.wikimedia.org/wiki/File:Ha_Long_Bay_22.jpg",
          "b4c10d8ebb4e57829ba0bc27b63ab20fe5abe25148c84603d16f97eef8b05781"),
    Photo("photo:ngo-mon-hue", "Ngọ Môn", "Huế",
          "Ngọ Môn tại Hoàng thành Huế, nhìn từ phía ngoài qua hào nước.",
          2024, "Chainwit.", "CC BY 4.0",
          "https://commons.wikimedia.org/wiki/File:Hu%E1%BA%BF_%282024%29_-_Meridian_Gate_-_Ng%E1%BB%8D_M%C3%B4n_%28Ho%C3%A0ng_th%C3%A0nh_Hu%E1%BA%BF%29_-_img_02.jpg",
          "9e19a6acbca83466ab8a8817df3f2147a8769e985b20a790587d2d8af29fa95d"),
    Photo("photo:khue-van-cac-ha-noi", "Khuê Văn Các", "Hà Nội",
          "Khuê Văn Các, Hà Nội, với ô cửa tròn ở tầng trên.",
          2024, "Sai Gon Dep Lam", "CC BY 4.0",
          "https://commons.wikimedia.org/wiki/File:Khue_Van_Cac_2024.jpg",
          "33fe1caff63e91f4e5fefb1c0a7f4a7ba6e1bf0c0d616ea4293407361d89ee27"),
    Photo("rec:85c27f3b1ccbb144dfa6", "Chợ Bến Thành", "Thành phố Hồ Chí Minh",
          "Mặt tiền và tháp đồng hồ Chợ Bến Thành, Thành phố Hồ Chí Minh.",
          2023, "Bahnfrend", "CC BY-SA 4.0",
          "https://commons.wikimedia.org/wiki/File:Ben_Thanh_Market%2C_2023_%2801%29.jpg",
          "fbafba161f4a7ff50fe62fffbc6ed16523d2697cd7767c5703f9c3b4446244aa"),
    Photo("rec:1536615996111f2ce7c8", "Chùa Cầu", "Hội An",
          "Lối vào Chùa Cầu ở Hội An trước đây, với các mảng tường màu hồng.",
          2008, "David Bacon", "CC BY 2.0",
          "https://commons.wikimedia.org/wiki/File:Japanese_Bridge%2C_Hoi_An_%283099977702%29.jpg",
          "4a08f664710e8ed297ebb7b1f0ee81c70ede71a4076e65370a89599e666f673f"),
)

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
    _, family, version = photo.license.split()
    return {
        "status": "REVIEWED_PHOTO", "entity_id": photo.entity_id, "entity_name": photo.name,
        "url": "/static/answer-photos/" + photo.asset_sha256 + ".jpg",
        "asset_sha256": photo.asset_sha256, "caption": photo.caption, "year": photo.year,
        "artist": photo.artist, "source_url": photo.source_url, "license": photo.license,
        "license_url": f"https://creativecommons.org/licenses/{family.lower()}/{version}/",
    }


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
        if evidence or not (status == "UNKNOWN" or parent_only):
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
        return _illustrate(message, result)
    except (AttributeError, ValueError, TypeError, OSError, RecursionError):
        return result, []
