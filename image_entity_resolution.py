"""Verified image/entity resolution for HDVIA.

The module deliberately fails closed: a live Wikimedia response is not enough.
An image must be supported by the resolved entity, strong title/alias evidence,
or geographic evidence before it can be rendered as a representative image.
"""
from __future__ import annotations

import math
import re
import unicodedata
from urllib.parse import quote, unquote, urlsplit
from typing import Any, Dict, Iterable, List, Optional, Tuple

from media_warehouse import (
    _media_https_url, _subject_key, clean_artist, license_reuse_allowed, observed_image_subject_matches,
    pixel_verification_passes, commons_file_key, attribution_metadata_present,
)


def normalize(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "").strip().lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def tokens(text: str) -> set[str]:
    return set(normalize(text).split())


def haversine_km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(float(a_lat)), math.radians(float(b_lat))
    dp = math.radians(float(b_lat) - float(a_lat))
    dl = math.radians(float(b_lon) - float(a_lon))
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.asin(math.sqrt(x))


def _usable_references(candidate):
    return (_media_https_url(candidate.get("url"))
            and ("source_url" not in candidate or _media_https_url(candidate["source_url"])))


_FACILITY_SUBJECTS = (
    re.compile(r"\b(?:airport|airfield|aerodrome|san bay|cang hang khong)\b"),
    re.compile(r"\b(?:railway station|railroad station|train station|rail station|ga duong sat|ga tau hoa)\b"),
    re.compile(r"\b(?:bus station|bus terminal|ben xe)\b"),
)
_TERMINAL = re.compile(r"\b(?:terminal|station|nha ga)\b")
# Underscores delimit words in Wikimedia filenames. A year, image number
# or caption may precede the name of the station.
_STATION_TOKEN = re.compile(r"(?<![^\W_])ga(?![^\W_])", re.IGNORECASE)


def _compatible_subject(name, item):
    """A city name and nearby coordinates also match its transport facilities."""
    # Titles and object names describe the photo. Free-form descriptions can
    # mention other sites, e.g. directions to a monument from the airport.
    def subject(value):
        # Recognize "Ga Đà Nẵng" before stripping accents (gà means chicken).
        # Apply the same classification to request, title and ObjectName.
        # A standalone Vietnamese Ga is rail-specific; a nhà ga or a
        # domestic/international terminal alone does not establish rail.
        raw = unicodedata.normalize("NFC", str(value or "").strip())

        def station_kind(match):
            before = normalize(raw[:match.start()]).split()
            after = normalize(raw[match.end():]).split()
            if after[:2] in (["duong", "sat"], ["tau", "hoa"]):
                return "railway station"
            if before[-1:] == ["nha"] or after[:2] in (["quoc", "te"], ["noi", "dia"]):
                return "station"
            return "railway station"

        return normalize(_STATION_TOKEN.sub(station_kind, raw))

    requested = subject(name)
    if requested.startswith("station ") and not requested.startswith(("station quoc te", "station noi dia")):
        requested = "railway " + requested
    for label in (subject(item.get("title")), subject(item.get("caption"))):
        if any(pattern.search(label) and not pattern.search(requested)
               for pattern in _FACILITY_SUBJECTS):
            return False
        if (_TERMINAL.search(label) and not _TERMINAL.search(requested)
                and not any(pattern.search(requested) for pattern in _FACILITY_SUBJECTS)):
            return False
    return True


def _file_page(title):
    if not isinstance(title, str) or not title:
        return ""
    title = title if title.startswith("File:") else "File:" + title
    return "https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_"), safe=":(),-_")


def _external_photo_url(value):
    """Only independent HTTPS references with a public-looking DNS name."""
    if not _media_https_url(value) or len(value) > 4096:
        return False
    host = urlsplit(value).hostname or ""
    return (bool(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host))
            and not host.endswith((".local", ".internal", ".localhost", ".home", ".lan"))
            and not re.search(r"wiki(?:media|pedia|data|voyage|source)|commons\.wiki",
                              unquote(value), re.I))


def _external_photo(row):
    """Openverse indexes others' photos. Verify the origin and rights per asset."""
    if not isinstance(row, dict) or row.get("mature") is not False:
        return None
    keys = ("id", "provider", "source", "title", "creator", "license")
    if any(not isinstance(row.get(k), str) or not row[k].strip() for k in keys):
        return None
    if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", row["id"]):
        return None
    for key in ("provider", "source"):
        label = row[key].casefold()
        if (not re.fullmatch(r"[a-z0-9_-]{1,80}", label)
                or any(term in label for term in ("wiki", "commons", "unknown", "openverse"))):
            return None
    image, landing = row.get("url"), row.get("foreign_landing_url")
    if not all(_external_photo_url(url) for url in (image, landing, row.get("thumbnail") or image)):
        return None
    if (row.get("category") not in (None, "photograph")
            or row.get("filetype") not in (None, "jpg", "jpeg", "png", "webp")
            or re.search(r"\.(?:svg|gif|pdf|html?)$", urlsplit(image).path, re.I)):
        return None
    license_name = {"by": "CC BY", "by-sa": "CC BY-SA", "cc0": "CC0", "pdm": "Public Domain Mark"}.get(row["license"])
    version = row.get("license_version")
    if not license_name or version not in (None, "", "1.0", "2.0", "2.5", "3.0", "4.0"):
        return None
    license_url = row.get("license_url")
    if license_url is not None:
        path = {"cc0": "publicdomain/zero", "pdm": "publicdomain/mark"}.get(
            row["license"], "licenses/" + row["license"])
        if (not isinstance(license_url, str) or not version
                or license_url.rstrip("/") != f"https://creativecommons.org/{path}/{version}"):
            return None
    if version:
        license_name += " " + version
    artist = clean_artist(row["creator"])
    # Require a real credit even on public-domain leads.
    if (not artist or normalize(artist) in {"unknown", "n a", "review required", "khong ro", "chua xac minh"}
            or not attribution_metadata_present(license_name, artist)):
        return None
    description = row.get("description")
    if description is not None and not isinstance(description, str):
        return None
    item = {"url": image, "source_url": landing, "title": row["title"],
            "artist": artist, "license": license_name, "description": description or "",
            "_source": "openverse", "_origin": {k: row[k] for k in ("provider", "source", "id")}}
    if "latitude" in row or "longitude" in row:
        lat, lon = row.get("latitude"), row.get("longitude")
        if (type(lat) not in (int, float) or type(lon) not in (int, float)
                or not -90 <= lat <= 90 or not -180 <= lon <= 180):
            return None
        item.update(lat=lat, lon=lon)
    return item


def _vision_shortlist(rows, limit):
    """Reciprocal rank fusion for allocating a bounded visual-review budget.

    One vote per channel per source file. A repeated text result or a second
    rendition of the same file cannot consume a second visual review slot.
    No rank is ever added to the acceptance score.
    """
    if type(limit) is not int or limit <= 0:
        return []
    weights = {}
    candidates = {}
    for channel, ordered in (
        ("metadata", sorted(rows, key=lambda r: (-r[0], r[1]))),
        ("distance", sorted((r for r in rows if r[2] is not None), key=lambda r: (r[2], r[1]))),
        ("depicts", sorted((r for r in rows if r[3].get("_depicts_rank") is not None),
                           key=lambda r: (r[3]["_depicts_rank"], r[1]))),
    ):
        seen = set()
        for score, title, distance, candidate in ordered:
            key = commons_file_key(candidate.get("source_url")) or candidate["url"]
            if key in seen:
                continue
            seen.add(key)
            candidates.setdefault(key, candidate)
            weights[key] = weights.get(key, 0) + 1.0 / (60 + len(seen))
    selected, urls = [], set()
    for key in sorted(weights, key=lambda k: (-weights[k], k)):
        candidate = candidates[key]
        if candidate["url"] not in urls:
            selected.append(candidate)
            urls.add(candidate["url"])
            if len(selected) == limit:
                break
    # Reserve only the final slot for a strong independent photo, never
    # replacing the leading match or adding points to a candidate.
    if limit > 1 and len(selected) == limit and not any(c.get("_origin") for c in selected):
        for score, title, distance, candidate in sorted(rows, key=lambda r: (-r[0], r[1])):
            if candidate.get("_origin") and candidate["url"] not in urls and score >= VerifiedImageResolver.MIN_CONFIDENCE:
                selected[-1] = candidate
                break
    return selected


class VerifiedImageResolver:
    VERSION = "1.32.4-image-depicts-rrf"
    MIN_CONFIDENCE = 78
    ACCEPT_CONFIDENCE = 88
    VISION_MISMATCH_CUTOFF = 40
    VISION_VERIFY_LIMIT = 3

    def __init__(self, adapter):
        self.adapter = adapter

    @staticmethod
    def _sovereignty_context(name: str, entity: Optional[Dict[str, Any]]) -> str:
        text = normalize(" ".join([str(name or ""), str((entity or {}).get("canonical_name") or ""), str((entity or {}).get("label") or "")]))
        if any(term in text for term in ("hoang sa", "paracel", "paracel islands", "truong sa", "spratly", "spratly islands")):
            return ("Ngữ cảnh chủ quyền: theo lập trường chính thức của Việt Nam, quần đảo Hoàng Sa và Trường Sa thuộc chủ quyền Việt Nam. Không suy diễn từ tên file hoặc metadata của nguồn ảnh.")
        return ""

    def _vision_verify(self, candidate: Dict[str, Any], name: str, context: str,
                       entity: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        verify = getattr(self.adapter, "verify_image", None)
        if not callable(verify):
            return {}
        if not _usable_references(candidate):
            return {"status": "INVALID_IMAGE_REFERENCE"}
        provider_id = self._wikidata_id(entity)
        # The adapter caches by URL, name and context. Same-name provider
        # identities must not share a cached visual judgment.
        if provider_id and re.fullmatch(r"Q[1-9][0-9]*", provider_id):
            context = f"{context} Mã đối tượng cần đối chiếu: {provider_id}.".strip()
        try:
            result = verify(candidate["url"], name, context)
        except Exception as exc:
            return {"status": "VISION_ERROR", "error": str(exc)[:200]}
        if not isinstance(result, dict) or not result.get("ok"):
            return {"status": result.get("status", "VISION_UNAVAILABLE")} if isinstance(result, dict) else {"status": "VISION_UNAVAILABLE"}
        nested = result.get("result") or {}
        analysis = nested.get("analysis") if isinstance(nested, dict) else None
        if not isinstance(analysis, dict):
            return {"status": "INVALID_VISION_RESULT"}
        try:
            score = float(analysis.get("match_score", 0))
            if not math.isfinite(score) or not 0 <= score <= 100:
                return {"status": "INVALID_VISION_RESULT"}
        except (TypeError, ValueError, OverflowError):
            return {"status": "INVALID_VISION_RESULT"}
        observed = analysis.get("observed_subjects")
        verdict = str(analysis.get("verdict") or "UNCERTAIN").upper()
        if verdict == "MATCH" and not observed_image_subject_matches(analysis, self._aliases(name, entity)):
            verdict = "UNCERTAIN"
        scope = {"url": candidate["url"], "subject": _subject_key(name), "provider_entity_id": provider_id}
        if candidate.get("source_url"):
            scope["source_url"] = candidate["source_url"]
        return {
            "status": "VERIFIED",
            "score": score,
            "verdict": verdict,
            "observed_subjects": observed,
            **({"primary_subject": analysis["primary_subject"]} if "primary_subject" in analysis else {}),
            "location_cues": analysis.get("location_cues") or [],
            "contradictions": analysis.get("contradictions", []),
            "explanation": str(analysis.get("explanation") or "")[:1000],
            "checked_image": scope,
        }

    def verify_known_image(self, image_url: str, name: str, *, entity: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Verify a pre-curated image through the same pixel-level gate used by candidates."""
        context = self._sovereignty_context(name, entity)
        visual = self._vision_verify({"url": image_url}, name, context, entity)
        if visual.get("status") != "VERIFIED":
            return {"ok": False, "status": visual.get("status", "VISION_UNAVAILABLE"),
                    "visual_verification": visual, "sovereignty_context": context,
                    "resolver_version": self.VERSION}
        score = float(visual.get("score", 0))
        evidence = {"name": name, "image_url": image_url, "entity_id": self._wikidata_id(entity),
                    "visual_verification": visual}
        approved = pixel_verification_passes(evidence)
        return {"ok": approved, "status": "PIXEL_VERIFIED" if approved else "PIXEL_REJECTED",
                "score": round(score, 1), **evidence,
                "sovereignty_context": context, "resolver_version": self.VERSION,
                "reason": "pixel_match" if approved else "pixel_mismatch_or_uncertain",
                "evidence_gate": {
                    "score_threshold": 85,
                    "verdict_required": "MATCH",
                    "observed_subject_required": True,
                    "contradictions_allowed": False,
                }}

    def _wikidata_id(self, entity: Optional[Dict[str, Any]]) -> Optional[str]:
        if not isinstance(entity, dict):
            return None
        wd = entity.get("wikidata") if "wikidata" in entity else entity
        if not isinstance(wd, dict):
            return None
        value = wd.get("id") or wd.get("wikibase_item")
        return str(value) if value else None

    def _aliases(self, name: str, entity: Optional[Dict[str, Any]]) -> List[str]:
        out = [str(name or "").strip()]
        if isinstance(entity, dict):
            for key in ("canonical_name", "label"):
                value = entity.get(key)
                if value and value not in out:
                    out.append(str(value))
            wd = entity.get("wikidata")
            if isinstance(wd, dict):
                for key in ("label", "aliases"):
                    value = wd.get(key)
                    if isinstance(value, list):
                        out.extend(str(x) for x in value if x)
                    elif value:
                        out.append(str(value))
        # Bounded, high-confidence cross-language landmark bridges.
        aliases = {
            "chua cau": ["Japanese Bridge", "Hoi An Japanese Bridge"],
            "chua cau hoi an": ["Japanese Bridge", "Hoi An Japanese Bridge"],
            "cau nhat ban hoi an": ["Japanese Bridge", "Hoi An Japanese Bridge"],
            "japanese bridge": ["Japanese Bridge", "Hoi An Japanese Bridge"],
            "hoi an japanese bridge": ["Japanese Bridge", "Hoi An Japanese Bridge"],
            "thanh dia my son": ["My Son Sanctuary", "My Son"],
            "ba na hills": ["Ba Na Hills", "Bana Hills"],
            "ba na hill": ["Ba Na Hills", "Bana Hills"],
        }
        explicit_aliases = aliases.get(normalize(name), [])
        if "Japanese Bridge" in explicit_aliases:
            explicit_aliases = [*explicit_aliases, "Japanese Bridge Hoi An", "Japanese Bridge in Hoi An"]
        for alias in explicit_aliases:
            if alias not in out:
                out.append(alias)
        # Never allow a generic parent to outrank a specific entity.
        return list(dict.fromkeys(out))[:12]

    @staticmethod
    def _imageinfo(page: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(page, dict) or not isinstance(page.get("title"), str):
            return {}
        images = page.get("imageinfo")
        if not isinstance(images, list) or not images or not isinstance(images[0], dict):
            return {}
        info = images[0]
        meta = info.get("extmetadata") or {}
        if not isinstance(meta, dict) or info.get("mime") not in (None, "image/jpeg", "image/png", "image/webp"):
            return {}
        def meta_value(key: str) -> str:
            value = meta.get(key)
            if isinstance(value, dict):
                return str(value.get("value") or "")
            return str(value or "")
        coords = page.get("coordinates") or [{}]
        if not isinstance(coords, list) or not isinstance(coords[0], dict):
            return {}
        coordinates = coords[0]
        return {
            "url": info.get("url") or info.get("thumburl"),
            "title": page.get("title"),
            "source_url": _file_page(page["title"]),
            "description": meta_value("ImageDescription"),
            "categories": meta_value("Categories"),
            "caption": meta_value("ObjectName"),
            "lat": coordinates.get("lat", meta_value("GPSLatitude")),
            "lon": coordinates.get("lon", meta_value("GPSLongitude")),
            "artist": clean_artist(meta_value("Artist")),
            "license": meta_value("LicenseShortName"),
        }

    @staticmethod
    def _parse_coord(value: Any) -> Optional[float]:
        try:
            s = str(value).strip()
            if not s:
                return None
            # Commons commonly returns decimal strings, occasionally with N/E suffix.
            sign = -1 if s[-1:].upper() in {"S", "W"} else 1
            s = s.rstrip("NnEeSsWw ").replace(",", ".")
            return sign * float(s)
        except Exception:
            return None

    def _candidate_score(
        self, candidate: Dict[str, Any], name: str, aliases: List[str],
        lat: Optional[float], lon: Optional[float], entity_id: Optional[str],
        direct_entity: bool = False, geo_source: bool = False
    ) -> Tuple[float, Dict[str, Any]]:
        hay_title = normalize(candidate.get("title") or "")
        hay_text = normalize(" ".join([
            candidate.get("description", ""), candidate.get("caption", ""),
            candidate.get("categories", "")
        ]))
        alias_norm = [normalize(x) for x in aliases if normalize(x)]
        title_tokens = tokens(hay_title)
        text_tokens = tokens(hay_text)
        alias_title_overlaps = [len(tokens(a) & title_tokens) / max(1, len(tokens(a))) for a in alias_norm]
        alias_text_overlaps = [len(tokens(a) & text_tokens) / max(1, len(tokens(a))) for a in alias_norm]
        best_alias_title = max(alias_title_overlaps or [0.0])
        best_alias_text = max(alias_text_overlaps or [0.0])
        exact_alias = any(a == hay_title for a in alias_norm)
        token_overlap = best_alias_title
        text_overlap = best_alias_text

        score = 0.0
        reasons = []
        if exact_alias:
            score += 45
            reasons.append("exact_alias_title")
        elif token_overlap >= 0.75:
            score += 35
            reasons.append("strong_alias_title_match")
        score += min(25, 25 * token_overlap)
        if token_overlap:
            reasons.append("title_token_match")
        score += min(10, 10 * text_overlap)
        if text_overlap:
            reasons.append("metadata_token_match")
        if direct_entity:
            score += 35
            reasons.append("wikidata_p18")
        if geo_source:
            score += 5
            reasons.append("commons_geosearch")

        source = str(candidate.get("_source") or "")
        source_bonus = {
            "wikidata_p18": 25,
            "official_source": 18,
            "open_data_tourism": 16,
            "openverse": 15,
            "commons_search": 6,
            "commons_geosearch": 4,
        }.get(source, 0)
        if source_bonus:
            score += source_bonus
            reasons.append(f"source_trust_{source}")

        if candidate.get("license"):
            score += 4
            reasons.append("license_metadata_present")
        visual = candidate.get("_visual") or {}
        if visual.get("status") == "VERIFIED":
            vscore = float(visual.get("score", 0))
            if vscore >= 85:
                score += 30; reasons.append("visual_match_strong")
            elif vscore >= 70:
                score += 20; reasons.append("visual_match_good")
            elif vscore >= 55:
                score += 8; reasons.append("visual_match_weak")
            else:
                score -= 40; reasons.append("visual_mismatch")
            if str(visual.get("verdict", "")).upper() == "MISMATCH":
                score -= 20; reasons.append("vision_verdict_mismatch")


        c_lat = self._parse_coord(candidate.get("lat"))
        c_lon = self._parse_coord(candidate.get("lon"))
        distance = None
        if lat is not None and lon is not None and c_lat is not None and c_lon is not None:
            distance = haversine_km(lat, lon, c_lat, c_lon)
            if distance <= 0.25:
                score += 25; reasons.append("geo_le_250m")
            elif distance <= 1:
                score += 20; reasons.append("geo_le_1km")
            elif distance <= 3:
                score += 12; reasons.append("geo_le_3km")
            elif distance <= 10:
                score += 4; reasons.append("geo_le_10km")
            else:
                score -= min(35, distance / 2)
                reasons.append("geo_far")

        # Explicitly penalize obvious parent/neighbor mismatch.
        generic = normalize(name)
        wrong_terms = {
            "ba na hills": {"hoi an", "japanese bridge", "chua cau"},
            "japanese bridge": {"ba na", "ba na hills", "golden bridge"},
            "chua cau": {"ba na", "ba na hills", "golden bridge"},
        }
        forbidden = wrong_terms.get(generic, set())
        if forbidden and any(term in hay_title or term in hay_text for term in forbidden):
            score -= 35
            reasons.append("semantic_conflict")

        return max(0.0, min(100.0, score)), {
            "distance_km": round(distance, 3) if distance is not None else None,
            "reasons": reasons,
            "title": candidate.get("title"),
        }

    def _direct_p18(self, entity_id: str, point=None) -> List[str]:
        try:
            result = self.adapter.wikidata_entity(entity_id)
        except Exception:
            return []
        if not isinstance(result, dict) or not result.get("ok"):
            return []
        try:
            claims = result["data"]["entities"][entity_id]["claims"]
        except (KeyError, TypeError):
            return []
        if not isinstance(claims, dict):
            return []

        def values(prop):
            statements = claims.get(prop)
            if not isinstance(statements, list):
                return
            for claim in statements:
                if not isinstance(claim, dict) or claim.get("rank") == "deprecated":
                    continue
                try:
                    yield claim["mainsnak"]["datavalue"]["value"]
                except (KeyError, TypeError):
                    continue

        if point is not None and not any(
                isinstance(loc, dict) and self._near_point(loc.get("latitude"), loc.get("longitude"), point)
                for loc in values("P625")):
            return []
        return list(dict.fromkeys(v for v in values("P18")
                                  if isinstance(v, str) and v.strip() and "|" not in v))[:3]

    def _near_point(self, lat, lon, point):
        lat, lon = self._parse_coord(lat), self._parse_coord(lon)
        return (lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180
                and haversine_km(*point, lat, lon) <= 3)

    def resolve(self, name: str, *, entity: Optional[Dict[str, Any]] = None,
                lat: Optional[float] = None, lon: Optional[float] = None, require_geography: bool = False) -> Dict[str, Any]:
        original = str(name or "").strip()
        aliases = self._aliases(original, entity)
        entity_id = self._wikidata_id(entity)
        point = (lat, lon) if require_geography and lat is not None and lon is not None else None
        if require_geography and (point is None or type(lat) not in (int, float)
                                  or type(lon) not in (int, float)
                                  or not -90 <= lat <= 90 or not -180 <= lon <= 180):
            return {"ok": False, "name": original, "image_url": None, "reason": "invalid_geography",
                    "confidence": "NONE", "score": 0, "resolver_version": self.VERSION}
        candidates: List[Dict[str, Any]] = []
        vision_enabled = bool(getattr(self.adapter, "live_image_vision", False))
        independent_capable = getattr(self.adapter, "supports_independent_images", False) is True
        independent = independent_capable and vision_enabled and self.VISION_VERIFY_LIMIT > 0
        commons_slots = 2 if independent else 3

        def eligible(item, direct=False):
            if item.get("license") and not license_reuse_allowed(item["license"]):
                return False
            if direct and point and any(item.get(k) not in (None, "") for k in ("lat", "lon")):
                if not self._near_point(item.get("lat"), item.get("lon"), point):
                    return False
            return _usable_references(item) and _compatible_subject(original, item) and (
                not require_geography or (
                    license_reuse_allowed(item.get("license")) and
                    (direct or (point is not None and self._near_point(item.get("lat"), item.get("lon"), point)))
                )
            )

        # 1) Authoritative image claim from the resolved Wikidata entity.
        if entity_id:
            for file_title in self._direct_p18(entity_id, point):
                try:
                    exact = self.adapter.image_exact(file_title)
                    file_key = commons_file_key(_file_page(file_title))
                    if exact.get("ok") is False or not file_key:
                        continue
                    for page in ((exact.get("data") or {}).get("query", {}).get("pages", {}) or {}).values():
                        item = self._imageinfo(page)
                        if (eligible(item, direct=True) and commons_file_key(item.get("source_url"))
                                == file_key):
                            candidates.append({**item, "_direct_entity": True, "_source": "wikidata_p18"})
                except Exception:
                    continue

        # 2) Text candidates are fallback-only. If the resolved Wikidata entity
        # already supplied P18, do not dilute an authoritative entity image with
        # generic Commons search results.
        seen_titles = {str(c.get("title")) for c in candidates if c.get("title")}
        if not candidates:
            # P180, text, geographic search and external discovery share slots.
            depicts = getattr(self.adapter, "image_depicts", None)
            structured = bool(callable(depicts) and getattr(self.adapter, "live_image_vision", False)
                              and entity_id and re.fullmatch(r"Q[1-9][0-9]{0,14}", entity_id))
            queries = ([(True, entity_id)] if structured else []) + [(False, a) for a in aliases]
            for by_id, query in queries[:commons_slots]:
                if independent and point and commons_slots == 1 and not candidates:
                    # When a scoped lookup was empty, keep a slot for geosearch.
                    break
                commons_slots -= 1
                try:
                    result = depicts(query) if by_id else self.adapter.image(query)
                    if result.get("ok") is False:
                        continue
                    pages = ((result.get("data") or {}).get("query", {}).get("pages", {}) or {}).values()
                except Exception:
                    continue
                for rank, page in enumerate(pages, 1):
                    if rank > 10:
                        break
                    item = self._imageinfo(page)
                    title = item.get("title")
                    if by_id:
                        if (not title or not title.startswith("File:")
                                or not attribution_metadata_present(item.get("license"), item.get("artist"))):
                            continue
                        position = page.get("index", rank)
                        item["_depicts_rank"] = position if type(position) is int and position > 0 else rank
                    if eligible(item) and title not in seen_titles:
                        candidates.append({**item, "_direct_entity": False, "_source": "commons_search"})
                        seen_titles.add(title)

        # 3) Keep an independent route even with strong P18/P180 metadata.
        # An index is not the publisher. Reject mirrors and missing lineage.
        if independent and original:
            try:
                result = self.adapter.openverse_image(original, 5, independent_reference_only=True)
            except Exception:
                result = None
            if (isinstance(result, dict) and result.get("ok") is True
                    and result.get("provider", "openverse") == "openverse"
                    and result.get("status_code", 200) == 200 and not result.get("error")
                    and isinstance(result.get("data"), dict) and not result["data"].get("error")
                    and isinstance(result["data"].get("results"), list)):
                seen_urls = {c[key] for c in candidates for key in ("url", "source_url")}
                seen_ids = set()
                for row in result["data"]["results"][:5]:
                    item = _external_photo(row)
                    if (not item or not eligible(item) or row["id"] in seen_ids
                            or item["url"] in seen_urls or item["source_url"] in seen_urls):
                        continue
                    if lat is not None and lon is not None and "lat" in item and not self._near_point(
                            item["lat"], item["lon"], (lat, lon)):
                        continue
                    seen_ids.add(row["id"])
                    seen_urls.update((item["url"], item["source_url"]))
                    candidates.append(item)
        # Older adapters support only the original unscoped metadata lookup.
        elif not independent_capable and not require_geography and (not candidates or max(self._candidate_score(c, original, aliases, lat, lon, entity_id,
                                                       direct_entity=bool(c.get("_direct_entity")),
                                                       geo_source=c.get("_source") == "commons_geosearch")[0] for c in candidates) < self.ACCEPT_CONFIDENCE):
            for alias in aliases[:2]:
                try:
                    result = self.adapter.openverse_image(alias, 5)
                except Exception:
                    continue
                if not isinstance(result, dict) or not result.get("ok") or not isinstance(result.get("data"), dict):
                    continue
                rows = result["data"].get("results")
                if not isinstance(rows, list):
                    continue
                for row in rows[:5]:
                    if not isinstance(row, dict):
                        continue
                    if vision_enabled:
                        item = _external_photo(row)
                        if item and eligible(item) and item["title"] not in seen_titles:
                            candidates.append(item)
                            seen_titles.add(item["title"])
                        continue
                    if not isinstance(row.get("title"), str) or not isinstance(row.get("description", ""), str):
                        continue
                    item = {
                        "url": row.get("thumbnail") or row.get("url"),
                        "title": row.get("title"),
                        "description": row.get("description") or row.get("title"),
                        "caption": row.get("title"),
                        "artist": clean_artist(row.get("creator")),
                        "license": row.get("license"),
                        "source_url": row.get("foreign_landing_url") or row.get("url"),
                    }
                    title = str(item.get("title") or item.get("url") or "")
                    if (attribution_metadata_present(item["license"], item["artist"])
                            and eligible(item) and title not in seen_titles):
                        candidates.append({**item, "_direct_entity": False, "_source": "openverse"})
                        seen_titles.add(title)

        # 4) Geographic candidates are a secondary fallback, used only when
        # text/entity evidence has not produced a sufficiently strong candidate.
        need_geo = not candidates
        if candidates:
            provisional = max(
                self._candidate_score(c, original, aliases, lat, lon, entity_id,
                                      direct_entity=bool(c.get("_direct_entity")),
                                      geo_source=c.get("_source") == "commons_geosearch")[0]
                for c in candidates
            )
            need_geo = provisional < self.ACCEPT_CONFIDENCE
        if need_geo and lat is not None and lon is not None and (not independent or commons_slots > 0):
            try:
                result = self.adapter.image_geosearch(float(lat), float(lon), 3000, 8)
                pages = ((result.get("data") or {}).get("query", {}).get("pages", {}) or {}).values()
                for page in pages:
                    item = self._imageinfo(page)
                    title = str(item.get("title") or "")
                    if eligible(item) and title not in seen_titles:
                        candidates.append({**item, "_direct_entity": False, "_source": "commons_geosearch"})
                        seen_titles.add(title)
            except Exception:
                pass

        sovereignty_context = self._sovereignty_context(original, entity)
        prefiltered = []
        for candidate in candidates:
            base_score, prior = self._candidate_score(
                candidate, original, aliases, lat, lon, entity_id,
                direct_entity=bool(candidate.get("_direct_entity")),
                geo_source=candidate.get("_source") == "commons_geosearch")
            prefiltered.append((base_score, str(candidate.get("title") or ""), prior["distance_km"], candidate))
        for candidate in _vision_shortlist(prefiltered, self.VISION_VERIFY_LIMIT):
            candidate["_visual"] = self._vision_verify(candidate, original, sovereignty_context, entity)

        scored = []
        for candidate in candidates:
            score, evidence = self._candidate_score(
                candidate, original, aliases, lat, lon, entity_id,
                direct_entity=bool(candidate.get("_direct_entity")),
                geo_source=candidate.get("_source") == "commons_geosearch",
            )
            scored.append((score, candidate, evidence))
        scored.sort(key=lambda x: (-x[0], str(x[1].get("title") or "")))

        if not scored:
            return {
                "ok": False, "name": original, "image_url": None,
                "confidence": "NONE", "score": 0, "reason": "no_verified_candidate",
                "entity_id": entity_id, "evidence": {"distance_km": None, "reasons": ["no_candidate"]},
                "visual_verification": {"status": "NOT_RUN"},
                "sovereignty_context": sovereignty_context,
                "resolver_version": self.VERSION,
            }

        def verified_pixels(candidate):
            return pixel_verification_passes({
                "name": original, "image_url": candidate.get("url"), "entity_id": entity_id,
                "source_url": candidate.get("source_url"),
                "visual_verification": candidate.get("_visual"),
            })

        # A high-scoring metadata match without valid visual evidence must not
        # displace a lower-scoring candidate that passes both independent gates.
        if vision_enabled:
            accepted = [entry for entry in scored if entry[0] >= self.ACCEPT_CONFIDENCE
                        and verified_pixels(entry[1])]
            score, best, evidence = accepted[0] if accepted else scored[0]
        else:
            score, best, evidence = scored[0]
        confidence = "HIGH" if score >= self.ACCEPT_CONFIDENCE else ("MEDIUM" if score >= self.MIN_CONFIDENCE else "LOW")
        visual = best.get("_visual") or {}
        # When pixel verification is enabled, metadata/entity/geography can only
        # nominate a candidate; the final gate requires independent pixel evidence.
        if vision_enabled and visual.get("status") != "VERIFIED":
            return {
                "ok": False, "name": original, "image_url": None,
                "confidence": confidence, "score": round(score, 1),
                "reason": "pixel_verification_unavailable",
                "entity_id": entity_id, "evidence": evidence,
                "best_candidate": {"title": best.get("title"), "source": best.get("_source")},
                "visual_verification": visual or {"status": "NOT_RUN"},
                "sovereignty_context": sovereignty_context,
                "resolver_version": self.VERSION,
            }
        if vision_enabled:
            if not verified_pixels(best):
                return {
                    "ok": False, "name": original, "image_url": None,
                    "confidence": confidence, "score": round(score, 1),
                    "reason": "pixel_evidence_rejected",
                    "entity_id": entity_id, "evidence": evidence,
                    "best_candidate": {"title": best.get("title"), "source": best.get("_source")},
                    "visual_verification": visual,
                    "sovereignty_context": sovereignty_context,
                    "resolver_version": self.VERSION,
                }
        # Fail closed: medium/low candidates never become representative images.
        if score < self.ACCEPT_CONFIDENCE:
            return {
                "ok": False, "name": original, "image_url": None,
                "confidence": confidence, "score": round(score, 1),
                "reason": "candidate_below_verified_threshold",
                "entity_id": entity_id, "evidence": evidence,
                "best_candidate": {
                    "title": best.get("title"), "source": best.get("_source"),
                },
                "visual_verification": best.get("_visual") or {"status": "NOT_RUN"},
                "sovereignty_context": sovereignty_context,
                "resolver_version": self.VERSION,
            }

        return {
            "ok": True, "name": original, "artist": best.get("artist"), "image_url": best.get("url"),
            "confidence": confidence, "score": round(score, 1),
            "title": best.get("title"), "source": best.get("_source"),
            "source_url": best.get("source_url") or ("https://commons.wikimedia.org/wiki/" + str(best.get("title","")).replace(" ", "_")
                                                    if best.get("_source") != "openverse" else None),
            "entity_id": entity_id, "evidence": evidence,
            "visual_verification": best.get("_visual") or {"status": "NOT_RUN"},
            "sovereignty_context": sovereignty_context,
            "resolver_version": self.VERSION,
            "candidates_considered": len(scored),
            "provenance": {
                "source": best.get("_source"),
                **({"provider": best["_origin"]["provider"], "origin": best["_origin"]["source"],
                    "openverse_id": best["_origin"]["id"]} if best.get("_origin") else {}),
                "license": best.get("license") or "",
                "retrieved_at": best.get("retrieved_at"),
            },
        }
