"""HDVIA media warehouse primitives: provenance, rights, quality and verification.

The warehouse stores metadata/manifests rather than copying third-party media by
itself. Binary media should only be persisted when the source/license permits it.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import re
import os
import unicodedata
from tempfile import NamedTemporaryFile
from html.parser import HTMLParser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

ROOT = Path(__file__).resolve().parent
MEDIA_INDEX = ROOT / "data" / "warehouse" / "media_index.json"
BLOCKED_MEDIA_STATES = ("REJECTED", "REVOKED", "QUARANTINED")
MAX_INDEX_BYTES = 16_000_000
EXACT_IMAGE_SUBJECT_BINDING = "EXACT_LOCAL_PROVIDER_AND_OBSERVED_IMAGE_SUBJECT"
_LEGACY_SCENE_DETAILS = (
    (" và ", re.compile(
        r"(?:hàng cột (?:gỗ|đá)|(?:cột|lan can) (?:gỗ|đá)|bậc đá|mái ngói|hàng rào|lối đi)"
        r"(?: (?:bên|cạnh) (?:lối đi|hàng rào|bờ cỏ|bậc đá))?"
    )),
    (" and ", re.compile(
        r"(?:wooden columns|stone columns|wooden railings|stone steps|a tiled roof|a fence|a walkway)"
        r"(?: (?:beside|along) (?:a walkway|the walkway|a fence|the fence))?"
    )),
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def stable_media_id(entity_id: str, url: str) -> str:
    raw = f"{entity_id}\n{url}".encode("utf-8")
    return "media-" + hashlib.sha256(raw).hexdigest()[:20]


def clean_license(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:180]


def license_reuse_allowed(value: Any) -> bool:
    """Allow explicit public-domain or Creative Commons BY/BY-SA licenses only."""
    text = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    if not text:
        return False
    compact = re.sub(r"[^a-z0-9]+", "", text)
    if any(term in compact for term in ("noncommercial", "bync", "bynd", "noderivatives", "reviewrequired", "unknown")):
        return False
    if compact in {"publicdomain", "cc0", "cc01", "cc010", "pdm", "publicdomainmark", "publicdomainmark10"}:
        return True
    return bool(re.fullmatch(r"(?:cc)?by(?:sa)?(?:10|20|25|30|40)?", compact))


class _CreatorTextParser(HTMLParser):
    """Extract visible creator attribution from source-supplied HTML."""
    _hidden = frozenset({"script", "style", "template", "noscript"})
    _separators = frozenset({"br", "p", "div", "li", "tr"})
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._hidden:
            self.hidden_depth += 1
        elif not self.hidden_depth and tag in self._separators:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self._hidden and self.hidden_depth:
            self.hidden_depth -= 1
        elif not self.hidden_depth and tag in self._separators:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden_depth:
            self.parts.append(data)


def clean_artist(value: Any) -> str | None:
    """Plain visible credit, never executable markup or an invented creator.

    Commons provides Artist as HTML; do not count tags/attributes as a name.
    Keep the source URL separately so the original credit can be consulted.
    Reject excessively long or unparsable metadata rather than truncate a name.
    """
    if not isinstance(value, str) or len(value) > 4096:
        return None
    parser = _CreatorTextParser()
    try:
        parser.feed(value)
        parser.close()
    except (ValueError, AssertionError):
        return None
    text = re.sub(r"\s+", " ", "".join(parser.parts)).strip()
    return text or None


def attribution_metadata_present(license_value: Any, artist: Any) -> bool:
    """Attribution-required licences need a nonempty creator reference.
    Metadata presence is not independent confirmation of authorship.
    """
    compact = re.sub(r"[^a-z0-9]+", "", str(license_value or "").lower())
    if not license_reuse_allowed(license_value):
        return False
    if not re.fullmatch(r"(?:cc)?by(?:sa)?(?:10|20|25|30|40)?", compact):
        return True  # CC0 and public domain do not require attribution.
    artist = clean_artist(artist)
    return bool(artist) and artist.casefold() not in {
        "unknown", "n/a", "review_required", "không rõ", "chưa xác minh",
    }


def entity_id_present(value: Any) -> bool:
    """Presence gate only; external IDs still require identity reconciliation."""
    return isinstance(value, str) and bool(value.strip()) and value.strip().casefold() not in {
        "unknown", "none", "null", "n/a", "unresolved", "review_required",
    }


def _visual_evidence(record):
    """Read both supported layouts without allowing one proof to mask another."""
    for container in (record, record.get("evidence")):
        if isinstance(container, dict):
            for key in ("visual_verification", "pixel_verification"):
                if container.get(key) is not None:
                    yield container[key]


def _subject_key(subject):
    from knowledge_recognition import normalize
    return normalize(subject) if isinstance(subject, str) else ""


def observed_image_subject_matches(assessment, expected_names):
    """Match an exact named subject from structured pixel observations."""
    if not isinstance(assessment, dict):
        return False
    observations = assessment.get("observed_subjects")
    if (not isinstance(observations, list) or not observations
            or any(not isinstance(item, str) or not item.strip() for item in observations)):
        return False
    expected = {_subject_key(name) for name in expected_names} - {""}
    if "primary_subject" in assessment:
        primary = _subject_key(assessment["primary_subject"])
        if primary not in expected:
            return False
        # A separate primary label needs corroboration. Secondary names and
        # scene text cannot override it.
        expected = {primary}
    if expected & {_subject_key(item) for item in observations}:
        return True
    if len(observations) != 1 or len(observations[0]) > 240:
        return False
    # Some legacy adapters return one named observation joined to a short,
    # generic scene feature. Compare the entire label and the entire feature
    # separately. Arbitrary descriptions and additional named sites stay held.
    observation = " ".join(unicodedata.normalize("NFC", observations[0]).split()).removesuffix(".")
    for conjunction, scene in _LEGACY_SCENE_DETAILS:
        subject, separator, detail = observation.rpartition(conjunction)
        if separator and _subject_key(subject) in expected and scene.fullmatch(detail):
            return True
    return False


def _pixel_proof_passes(visual, record):
    if not isinstance(visual, dict) or visual.get("status") != "VERIFIED":
        return False
    try:
        score = float(visual.get("score", 0))
    except (TypeError, ValueError, OverflowError):
        return False
    if "checked_image" in visual:
        scope = visual["checked_image"]
        subject = _subject_key(record.get("entity_name") or record.get("name"))
        if (not isinstance(scope, dict) or not subject
                or scope.get("subject") != subject
                or not _media_https_url(scope.get("url"))
                or scope["url"] != (record.get("url") or record.get("image_url"))
                or scope.get("provider_entity_id") != (record.get("provider_entity_id") or record.get("entity_id"))):
            return False
        if "source_url" in scope and (not _media_https_url(scope["source_url"])
                                      or scope["source_url"] != record.get("source_url")):
            return False
        # The live resolver handles its own aliases. A retained scoped proof
        # must still corroborate its canonical subject when read back.
        if "entity_name" in record and not observed_image_subject_matches(visual, [record["entity_name"]]):
            return False
    observed = visual.get("observed_subjects")
    return (85 <= score <= 100 and str(visual.get("verdict") or "").upper() == "MATCH"
            and isinstance(observed, list)
            and bool(observed) and all(isinstance(item, str) and item.strip() for item in observed)
            and visual.get("contradictions", []) == [])


def pixel_verification_passes(value: Any) -> bool:
    """Require high-confidence pixel evidence and enforce scope on new receipts."""
    if not isinstance(value, dict):
        return False
    proofs = list(_visual_evidence(value))
    return bool(proofs) and all(_pixel_proof_passes(proof, value) for proof in proofs)


def _media_https_url(value: Any) -> bool:
    """A scheme prefix alone does not establish a usable public source."""
    from urllib.parse import urlsplit
    from knowledge_claims import public_source_url
    if not public_source_url(value) or "\\" in value:
        return False
    try:
        parsed = urlsplit(value)
        return parsed.password is None and parsed.port in (None,443)
    except ValueError:
        return False


def _publication_held(record):
    binding = record.get("identity_binding")
    if isinstance(binding, dict) and binding.get("state") == "HOLD_CANONICAL_IMAGE_SUBJECT_REVIEW":
        return True
    reviews = (record, record.get("provenance"), record.get("manual_source_review"), record.get("identity_binding"),
               record.get("qa_visual_review"), *_visual_evidence(record))
    return any(isinstance(review, dict) and review.get("publication_authorized") is False
               for review in reviews)


def _consistent_license(record):
    """Inventory and publication must agree when the two rights fields conflict."""
    provenance = record.get("provenance")
    provenance = provenance if isinstance(provenance, dict) else {}
    license_value = record.get("license") or provenance.get("license")
    if record.get("license") and provenance.get("license"):
        variants = {re.sub(r"[^a-z0-9]+", "", str(value).casefold())
                    for value in (record["license"], provenance["license"])}
        if len(variants) != 1:
            return None
    return license_value


def media_is_publishable(record: Any) -> bool:
    """A media record is publishable only with pixel proof, HTTPS provenance and reusable rights."""
    if (not isinstance(record, dict) or record.get("verified") is not True
            or record.get("status") not in (None, "VERIFIED") or _publication_held(record)):
        return False
    binding = record.get("identity_binding")
    has_binding = isinstance(binding, dict) and binding.get("binding_method") == EXACT_IMAGE_SUBJECT_BINDING
    needs_binding = (record.get("provider_entity_id")
                     and record["provider_entity_id"] != record.get("entity_id")
                     and any(isinstance(proof, dict) and "checked_image" in proof
                             for proof in _visual_evidence(record)))
    if (needs_binding or has_binding) and (not has_binding or any(
        binding.get(key) != record.get(key) for key in ("entity_id", "entity_name", "provider_entity_id")
    )):
        return False

    image_url = record.get("url") or record.get("image_url")
    source_url = record.get("source_url")
    license_value = _consistent_license(record)
    return (entity_id_present(record.get("entity_id"))
            and pixel_verification_passes(record) and _media_https_url(image_url)
            and _media_https_url(source_url) and license_reuse_allowed(license_value)
            and attribution_metadata_present(license_value, record.get("artist")))


def review_reasons(record: Any) -> List[str]:
    """Return specific evidence defects, not a visual verdict inferred from metadata."""
    if not isinstance(record, dict):
        return ["INVALID_RECORD"]
    reasons = []
    if not entity_id_present(record.get("entity_id")):
        reasons.append("ENTITY_ID_MISSING")
    if not pixel_verification_passes(record):
        reasons.append("PIXEL_PROOF_MISSING_OR_FAILED")
    if not _media_https_url(record.get("url") or record.get("image_url")):
        reasons.append("IMAGE_URL_MISSING")
    if not _media_https_url(record.get("source_url")):
        reasons.append("PROVENANCE_URL_MISSING")
    license_value = _consistent_license(record)
    if not license_reuse_allowed(license_value):
        reasons.append("REUSE_RIGHTS_NOT_APPROVED")
    elif not attribution_metadata_present(license_value, record.get("artist")):
        reasons.append("ATTRIBUTION_REVIEW_REQUIRED")
    return reasons


def build_media_record(*, entity_id: str, entity_name: str, candidate: Dict[str, Any],
                       score: float, confidence: str, evidence: Dict[str, Any],
                       provider_entity_id: str | None = None,
                       identity_binding: Dict[str, Any] | None = None) -> Dict[str, Any]:
    url = str(candidate.get("url") or "").strip()
    source_url = str(candidate.get("source_url") or "").strip()
    record = {
        "media_id": stable_media_id(entity_id or entity_name, url),
        "entity_id": entity_id,
        "entity_name": entity_name,
        "media_type": "image",
        "url": url,
        "source": candidate.get("_source") or candidate.get("source") or "unknown",
        "source_url": source_url,
        "title": candidate.get("title") or "",
        "description": candidate.get("description") or "",
        "license": clean_license(candidate.get("license")),
        "artist": clean_artist(candidate.get("artist")) or "",
        "score": round(float(score), 1),
        "confidence": confidence,
        "evidence": evidence,
        "verified": True,
        "retrieved_at": now(),
        "status": "VERIFIED",
    }
    if provider_entity_id is not None:
        record["provider_entity_id"] = provider_entity_id
    if identity_binding is not None:
        record["identity_binding"] = identity_binding
    # Keep explicit restrictions across normalization. Never promote a
    # source's positive flag into an independent publication decision.
    if _is_blocked_record(candidate):
        record["publication_authorized"] = False
    provenance = candidate.get("provenance")
    if record["license"] and isinstance(provenance, dict) and provenance.get("license"):
        record["provenance"] = {"license": clean_license(provenance["license"])}
    if not media_is_publishable(record):
        record.update(verified=False, status="CANDIDATE")
    return record


def retained_original_integrity(record):
    """Validate the binding of a retained integrity receipt to its source.

    This checks consistency of stored evidence, not the original bytes again,
    the trustworthiness of an arbitrary writer, or publication eligibility.
    """
    if not isinstance(record,dict):
        return False
    ref=record.get("original_file_reference")
    receipt=record.get("original_integrity_receipt")
    if not isinstance(ref,dict) or not isinstance(receipt,dict):
        return False
    if (receipt.get("media_id")!=record.get("media_id")
            or receipt.get("state")!="ORIGINAL_BYTES_MATCH_SOURCE"
            or receipt.get("source_sha1_matches") is not True
            or ref.get("publication_authorized") is not False
            or any(receipt.get(k) is not False for k in ("identity_verified","freshness_verified","publication_authorized"))
            or not _media_https_url(ref.get("original_url"))
            or not _media_https_url(ref.get("source_revision_url"))
            or any(receipt.get(k)!=ref.get(k) for k in ("original_url","source_revision_url","bytes"))
            or receipt.get("source_sha1")!=ref.get("sha1")
            or type(ref.get("bytes")) is not int or ref["bytes"]<=0):
        return False
    for value,n in ((ref.get("sha1"),40),(receipt.get("sha256"),64),(receipt.get("target_sha"),40)):
        if not isinstance(value,str) or not re.fullmatch("[0-9a-f]{"+str(n)+"}",value):
            return False
    if any(type(receipt.get(k)) is not int or receipt[k]<=0 for k in ("workflow_run_id","workflow_job_id")):
        return False
    return receipt.get("requests")==1 and receipt.get("paid_ai_calls")==0



def media_dhash64(samples):
    """Difference hash of an already decoded, orientation-normalized 9x8
    grayscale thumbnail. No decoder or pixel fetch is performed here.

    A similar hash is a duplicate-review signal, never identity proof.
    """
    if (not isinstance(samples,(list,tuple)) or len(samples)!=8
            or any(not isinstance(row,(list,tuple)) or len(row)!=9
                   or any(type(v) is not int or not 0<=v<=255 for v in row)
                   for row in samples)):
        raise ValueError("Expected an 8-row, 9-column grayscale thumbnail")
    bits=0
    for row in samples:
        for a,b in zip(row,row[1:]):
            bits=(bits<<1)|int(a>b)
    return f"{bits:016x}"


def media_dhash_distance(left,right):
    """Hamming distance for comparable dHash64 fingerprints."""
    if any(not isinstance(v,str) or not re.fullmatch(r"[0-9a-f]{16}",v)
           for v in (left,right)):
        raise ValueError("Invalid dHash64")
    return (int(left,16)^int(right,16)).bit_count()


def retained_media_sha256(record):
    """Use only an existing source-bound original-byte integrity receipt."""
    if retained_original_integrity(record):
        return record["original_integrity_receipt"]["sha256"]
    return None


def media_duplicate_review(records):
    """Read-only duplicate leads, bounded by the actual inventory size.

    File-page and byte matches are separate. Never infer pixel identity,
    freshness, licensing, or approval from a match. Different entities may
    legitimately share an image, and every cross-entity match needs review.
    """
    from collections import defaultdict
    if not isinstance(records,list) or len(records)>5000:
        raise ValueError("Invalid or oversized media inventory")
    ids=set()
    files=defaultdict(list)
    hashes=defaultdict(list)
    for row in records:
        if (not isinstance(row,dict) or not isinstance(row.get("media_id"),str)
                or not row["media_id"] or row["media_id"] in ids):
            raise ValueError("Missing or duplicate media ID")
        ids.add(row["media_id"])
        file_key=commons_file_key(row.get("source_url"))
        digest=retained_media_sha256(row)
        member={"media_id":row["media_id"],"entity_id":row.get("entity_id")}
        if file_key:
            files[file_key].append(member)
        if digest:
            hashes[digest].append(member)
    def groups(index,kind):
        out=[]
        for key,members in sorted(index.items()):
            if len(members)<2:
                continue
            entities={m["entity_id"] for m in members
                      if isinstance(m["entity_id"],str) and m["entity_id"]}
            out.append({"kind":kind,"key":key,
                        "members":sorted(members,key=lambda m:m["media_id"]),
                        "cross_entity_review":len(entities)>1,
                        "identity_verified":False,"publication_authorized":False})
        return out
    file_groups=groups(files,"SAME_SOURCE_FILE")
    byte_groups=groups(hashes,"SAME_RETAINED_ORIGINAL_SHA256")
    return {"policy":"MEDIA_DUPLICATE_REVIEW_ONLY_V1","records":len(records),
            "source_file_records":sum(map(len,files.values())),
            "retained_byte_hash_records":sum(map(len,hashes.values())),
            "source_file_groups":file_groups,"byte_hash_groups":byte_groups,
            "cross_entity_group_count":sum(g["cross_entity_review"] for g in file_groups+byte_groups),
            "perceptual_scan":"NOT_RUN_NO_DECODED_THUMBNAILS",
            "pixel_checks_performed":0,"external_calls":0,
            "identity_verified":False,"publication_authorized":False}


def load_index() -> Dict[str, Any]:
    try:
        return json.loads(MEDIA_INDEX.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"version": "1.0.0", "records": [], "updated_at": None}


def _media_identity_keys(record):
    return {key for key in (record.get("entity_id"),record.get("provider_entity_id"))
            if isinstance(key,str) and key.strip()}


def commons_file_key(url):
    """Identify a Commons file page, not every image on a category/gallery.

    The same file may appear as differently sized thumbnails or URL-encoded
    source links. Never treat a metadata alias as fresh pixel verification.
    """
    from urllib.parse import urlsplit, unquote
    if not isinstance(url,str) or not _media_https_url(url):
        return None
    try:
        parsed=urlsplit(url)
        if parsed.hostname!="commons.wikimedia.org" or not parsed.path.startswith("/wiki/"):
            return None
        title=unquote(parsed.path[len("/wiki/"):],errors="strict")
    except (ValueError,UnicodeError):
        return None
    if not title.startswith("File:"):
        return None
    # Match canonically equivalent filenames without changing the attribution URL.
    filename=unicodedata.normalize("NFC", " ".join(title[5:].replace("_"," ").split()))
    if not filename or len(filename)>500 or any(ord(c)<32 for c in filename):
        return None
    return "commons-file:"+filename[0].upper()+filename[1:]


def _media_block_keys(record):
    keys = {("url", url) for url in (record.get("source_url"), record.get("url") or record.get("image_url"))
            if isinstance(url, str) and url.strip()}
    source_key=commons_file_key(record.get("source_url"))
    if source_key:
        keys.add(("source_file", source_key))
    digest = retained_media_sha256(record)
    if digest:
        keys.add(("original_sha256", digest))
    return {(entity_id, kind, key) for entity_id in _media_identity_keys(record) for kind, key in keys}


def _is_blocked_record(record):
    return record.get("status") in BLOCKED_MEDIA_STATES or _publication_held(record)


def _blocked_media_keys(records):
    return {key for record in records if _is_blocked_record(record) for key in _media_block_keys(record)}


def _read_index():
    """Use one bounded snapshot and validate every record identity once."""
    with MEDIA_INDEX.open("rb") as stream:
        raw = stream.read(MAX_INDEX_BYTES + 1)
    if len(raw) > MAX_INDEX_BYTES:
        raise ValueError("MEDIA_INDEX_CAPACITY_REVIEW_REQUIRED")
    index = json.loads(raw)
    if not isinstance(index, dict) or not isinstance(index.get("records"), list):
        raise ValueError("MEDIA_INDEX_INVALID")
    seen = set()
    for record in index["records"]:
        media_id = record.get("media_id") if isinstance(record, dict) else None
        if not isinstance(media_id, str) or not media_id or media_id in seen:
            raise ValueError("MEDIA_INDEX_INVALID_RECORD")
        seen.add(media_id)
    return index, raw


def retained_image_reference_blocked(payload):
    """Apply a current retained hold to the resolver's exact provider reference."""
    provider_id = payload.get("entity_id")
    if not isinstance(provider_id, str) or not re.fullmatch(r"Q[1-9][0-9]*", provider_id):
        return False
    reference_keys = _media_block_keys({
        "entity_id": provider_id, "url": payload.get("image_url"), "source_url": payload.get("source_url"),
    })
    try:
        index, _ = _read_index()
    except FileNotFoundError:
        return MEDIA_INDEX.is_symlink()
    except (OSError, ValueError):
        return True
    scoped = (row for row in index["records"] if provider_id in _media_identity_keys(row))
    return bool(reference_keys & _blocked_media_keys(scoped))


def verified_images_for_entity(entity_id: str, subject: str, *, limit: int = 3):
    """Read the local approved image inventory by exact identity.

    Stored verification is not a fresh pixel check or proof of the newest
    photograph. Do not fetch remote files, accept label-only matches, or
    expose candidates, revoked records, or malformed inventory.
    """
    if not entity_id_present(entity_id) or not isinstance(subject,str) or not subject.strip():
        return None
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("Invalid image selection limit")
    try:
        doc, raw = _read_index()
    except (OSError, ValueError):
        return None
    label=" ".join(subject.casefold().split())
    matches=[]
    blocked_keys = _blocked_media_keys(doc["records"])
    for row in doc["records"]:
        url=row.get("url") or row.get("image_url")
        if row.get("entity_id") != entity_id or not isinstance(url,str):
            continue
        if (row.get("media_type")!="image" or not isinstance(row.get("entity_name"),str)
                or " ".join(row["entity_name"].casefold().split())!=label
                or not media_is_publishable(row)):
            continue
        matches.append(row)
    selected=[]
    urls=set()
    source_files=set()
    original_hashes=set()
    for row in sorted(matches,key=lambda r:r["media_id"]):
        url=row.get("url") or row.get("image_url")
        source_file=commons_file_key(row.get("source_url"))
        original_hash=retained_media_sha256(row)
        if (_media_block_keys(row) & blocked_keys or url in urls
                or (source_file and source_file in source_files)
                or (original_hash and original_hash in original_hashes)):
            continue
        urls.add(url)
        if source_file:
            source_files.add(source_file)
        if original_hash:
            original_hashes.add(original_hash)
        provenance=row.get("provenance") or {}
        license_value=row.get("license") or (provenance.get("license") if isinstance(provenance,dict) else "")
        selected.append({"media_id":row["media_id"],"entity_id":entity_id,
            "url":url,"source_url":row["source_url"],"license":license_value,
            "artist":str(row.get("artist") or "")[:200],
            "title":str(row.get("title") or "")[:200],
            "retrieved_at":row.get("retrieved_at") if isinstance(row.get("retrieved_at"),str) else None})
        if len(selected)>=limit:
            break
    return {"entity_id":entity_id,"inventory_sha256":hashlib.sha256(raw).hexdigest(),
            "images":selected,"pixel_checks_performed":0,"freshness_verified":False,
            "external_calls":0}


def is_inventory_request(question: str) -> bool:
    """Distinguish a stored-label audit from finding or certifying photos."""
    text = " ".join(re.sub(r"[^\wÀ-ỹĐđ→>\- ]+", " ", question.lower()).split())
    return (any(term in text for term in ("kho ảnh", "danh sách ảnh", "ảnh đã lưu"))
            and any(term in text for term in ("gắn sai", "thiếu bằng chứng", "thiếu nguồn",
                                              "loại bỏ", "kiểm tra", "kiểm duyệt", "kiểm kê")))


def render_stored_images(name, images):
    lines = [f"Ảnh về {name} có hồ sơ kiểm chứng và quyền sử dụng trong kho HDVIA:"]
    for index, row in enumerate(images, 1):
        title = row["title"] or f"Ảnh {index}"
        attribution = f"; tác giả: {row['artist']}" if row["artist"] else ""
        lines.append(f"• {title} — {row['license']}{attribution}. Nguồn: {row['source_url']}")
    lines.append("Đây là ảnh đã lưu có hồ sơ xác minh; không phải kết quả kiểm tra trực tuyến mới.")
    return lines


def inventory_subject(recognition):
    entities = recognition.get("entities") or []
    if (len(entities) != 1 or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or entities[0].get("is_geographic") is not True
            or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"
            or not entities[0].get("entity_id") or not entities[0].get("name")):
        return None
    return entities[0]


INVENTORY_READ_FAILURES = ("MISSING", "INVALID", "UNREADABLE")


def audit_inventory(subject: str) -> Dict[str, Any] | None:
    """Return the inventory audit when a valid stored-label read is available."""
    return read_inventory_audit(subject)[1]


def read_inventory_audit(subject: str) -> tuple[str, Dict[str, Any] | None]:
    """Audit exact stored labels, not pixel identity or all photos of a region.

    The report describes the actual local inventory at read time. Missing or
    malformed files must not be represented as an empty successful audit.
    """
    from collections import Counter
    def norm(value):
        return " ".join(str(value or "").strip().casefold().split())

    label = norm(subject)
    if not label:
        return "INVALID", None
    try:
        index, raw = _read_index()
    except FileNotFoundError:
        return "MISSING", None
    except ValueError:
        return "INVALID", None
    except OSError:
        return "UNREADABLE", None
    blocked_keys = _blocked_media_keys(index["records"])
    rows = []
    issues = Counter()
    blocked = 0
    publishable = 0
    for record in index["records"]:
        if norm(record.get("entity_name")) != label:
            continue
        reasons = review_reasons(record)
        is_blocked = _is_blocked_record(record) or bool(_media_block_keys(record) & blocked_keys)
        can_publish = not is_blocked and media_is_publishable(record)
        blocked += int(is_blocked)
        publishable += int(can_publish)
        issues.update(reasons)
        rows.append({"media_id":record["media_id"], "stored_status":record.get("status"),
                     "blocked":is_blocked,"publishable":can_publish,"review_reasons":reasons})
    return "READ", {"subject":subject,"scope":"EXACT_STORED_LABEL_ONLY",
            "origin":"LOCAL_MEDIA_INDEX","publication_authorized":False,
            "inventory_sha256":hashlib.sha256(raw).hexdigest(),
            "total":len(rows),"blocked":blocked,"publishable":publishable,
            "issue_counts":dict(issues),"records":rows,
            "pixel_checks_performed":0,"external_calls":0}


def upsert_records(records: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Serialize local writers while readers see a single atomic index revision."""
    MEDIA_INDEX.parent.mkdir(parents=True, exist_ok=True)
    directory = os.open(MEDIA_INDEX.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        return _upsert_locked(records, directory)
    finally:
        os.close(directory)


def _upsert_locked(records, directory):
    # Never turn a damaged index into an empty warehouse during a write.
    try:
        index, _ = _read_index()
    except FileNotFoundError:
        index = {"version": "1.0.0", "records": [], "updated_at": None}
    existing = {row["media_id"]: row for row in index["records"]}
    # A rejected record stays blocked until explicit review, not another
    # automated acquisition. Also retain blocks across alternate image URLs
    # pointing to the same source and entity.
    blocked_sources = _blocked_media_keys(existing.values())
    changed = blocked = 0
    for record in records:
        mid = record.get("media_id")
        if not isinstance(mid, str) or not mid:
            continue
        previous = existing.get(mid, {})
        source_keys = _media_block_keys(record)
        incoming_hold = _is_blocked_record(record)
        if _is_blocked_record(previous) or (source_keys & blocked_sources and not incoming_hold):
            blocked += 1
            continue
        if previous == record:
            continue
        existing[mid] = record
        if incoming_hold:
            blocked_sources.update(source_keys)
        changed += 1
    if changed:
        # Do not silently evict rejected/revoked evidence to fit a size cap.
        if len(existing) > 10000:
            raise ValueError("MEDIA_INDEX_CAPACITY_REVIEW_REQUIRED")
        index["records"] = list(existing.values())
        index["updated_at"] = now()
        payload = (json.dumps(index, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
        if len(payload) > MAX_INDEX_BYTES:
            raise ValueError("MEDIA_INDEX_CAPACITY_REVIEW_REQUIRED")
        tmp = None
        try:
            with NamedTemporaryFile(mode="wb", dir=MEDIA_INDEX.parent,
                                    prefix=f".{MEDIA_INDEX.name}.", delete=False) as stream:
                tmp = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            tmp.replace(MEDIA_INDEX)
            os.fsync(directory)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
    return {"changed": changed, "blocked": blocked, "total": len(existing), "path": str(MEDIA_INDEX)}
