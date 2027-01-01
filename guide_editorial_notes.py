"""Spoken interpretation bound to current public evidence, outside general QA.

A reading is an editorial draft for a destination. It cannot define a new
knowledge claim, raise evidence coverage, close a topic gap or verify a tour.
Require the active records including their scope and revision, not just the
name of the destination. Keep the supplementary reading trail independently
reproducible, separate from the trace of the actual warehouse quotations.
"""
from hashlib import sha256
import json
import os
import re

from knowledge_claims import claim_source_urls
from knowledge_ledger import LedgerUnavailable
from knowledge_recognition import normalize

_HEAD = "Bản nháp thuyết minh"
_POLICY = "EDITORIAL_READING_WITH_LIVE_ANCHORS_V1"
_ANCHOR_SET = "04df1a8e9d181568a0abd7be566914199bd0380fcc4a4007e51b09b7c8b0f5cf"
_SITE = "rec:a88e364283ff0feb5bd6"
_CITY = "dst:hoi-an"
# SHA-256 of canonical JSON from the authority, including *all* qualifiers,
# sources, locators, review and publication metadata. Any change needs review.
_BINDINGS = (
    ("world", _SITE, "overview", "ca66f92e4381019cc903e9e9f88cc5702891a1960a35764633210e8208377146"),
    ("goods", _CITY, "topic:12", "58d3eccf847f6c5fcc05b417fcbbde607d1c5f4a4dd3d58e82a7466e79402255"),
    ("bridge", _CITY, "topic:09", "518d53da59f9463fc0df4b4a0d2fd2048076d60716a26c302299302be7e245f2"),
)


def _digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _fingerprint(row):
    return _digest(json.dumps(row, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")))


def long_topic(masked):
    """Affirmative general introductions or histories only, never a sub-question."""
    text = re.sub("zzsubjectboundaryzz(?: zzsubjectboundaryzz)*", "@", normalize(masked, fold=True))
    return bool(len(text) <= 240 and "thuyet minh" in text and re.fullmatch(
        r"(?:(?:xin|hay|vui long|soan|viet|chuan bi|cho toi|giup toi|mot|bai|loi|thuyet minh|"
        r"tren xe|tai diem|sinh dong|chuyen sau|tong quan|khoang|trong|tam|dai|"
        r"(?:30|60) ?(?:phut|p)|ve|lich su|cua) )*@"
        r"(?: (?:tren xe|tai diem|khoang|trong|tam|dai|(?:30|60) ?(?:phut|p)|nhe|a|giup toi))*", text))


def _active_bindings(index, evidence):
    from knowledge_sync_engine import confirm_cognition_selection
    from reviewed_overview import _supported
    anchors = {}
    for key, eid, topic, digest in _BINDINGS:
        rows = index.get((eid, topic), ())
        if len(rows) != 1 or _fingerprint(rows[0]) != digest or not _supported(rows[0]):
            return None
        row = rows[0]
        ref = dict(knowledge_id=row["knowledge_id"], revision=row["revision"])
        selection = dict(claim_ids=[ref["knowledge_id"]], claim_revisions=[ref],
                         source_urls=claim_source_urls(row))
        matches = [item for item in evidence if item.get("entity_id") == eid and item.get("claim_key") == topic]
        if matches:
            if (len(matches) != 1 or matches[0].get("status") != "VERIFIED"
                    or any(matches[0].get(k) != v for k, v in selection.items())):
                return None
        elif not confirm_cognition_selection(eid, topic, selection):
            return None
        anchors[key] = {**ref, "entity_id": eid, "topic": topic, "url": selection["source_urls"][0],
                        "record_sha256": digest}
    return anchors if _fingerprint(anchors) == _ANCHOR_SET else None


def reading_scope(plan, index, evidence):
    """Fail closed on changed or ambiguous sources, even in a shared snapshot."""
    from knowledge_layer import shared_knowledge_authority
    delivery = plan.get("guide_delivery_request") or {}
    jobs = plan.get("jobs") or ()
    if (not jobs or not jobs[-1].get("long_topic") or not evidence
            or plan.get("action") != "GUIDE_SCRIPT" or plan.get("scope_mode") != "SHARED"
            or plan.get("guide_mode") not in ("GENERAL", "ON_SITE", "ON_COACH")
            or plan.get("guide_format") != "SPOKEN" or plan.get("guide_audience") != "GENERAL"
            or plan.get("guide_style") not in {"STORY", "VIVID"} or plan.get("excluded_topics")
            or plan.get("time_unresolved") or plan.get("year") or plan.get("duration_minutes") not in (30, 60)
            or any(delivery.get(k) == "REVIEW_REQUIRED" for k in ("style_state", "duration_state", "audience_state", "language_state"))
            or delivery.get("style_exclusions") or any(x != "vi" for x in delivery.get("output_languages", ()))
            or os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or not shared_knowledge_authority()):
        return None
    ids = {j["entity"]["entity_id"] for j in jobs}
    if (any(j.get("hold") for j in jobs)
            or (plan.get("historical_context") and ids != {_CITY, _SITE})
            or (not plan.get("historical_context") and ids not in ({_CITY}, {_SITE}))):
        return None
    try:
        return _active_bindings(index, evidence)
    except (AttributeError, KeyError, IndexError, LedgerUnavailable, OSError, TypeError, ValueError):
        return None


def _paragraphs(group):
    # Only editorial notes can be split, never quoted warehouse text.
    # Keep full sentences and choose a pause near the middle of a long
    # paragraph for the 120-unit offline speech serializer.
    for keys, text in group:
        if len(text.split()) <= 120:
            yield keys, text
            continue
        stops = [m.start() for m in re.finditer(r"(?<=[.?!]) ", text)]
        cut = min(stops, key=lambda i: abs(i - len(text) / 2))
        yield keys, text[:cut]
        yield keys, text[cut + 1:]


def _edition(interleaved, minutes):
    from guide_hoian_notes import PORT, MERCHANTS, BRIDGE, REFERENCES
    refs = REFERENCES.copy()
    coast = PORT
    trades = MERCHANTS
    town = BRIDGE
    if minutes == 60:
        from guide_hoian_notes import ISLAND, WORKSHOPS, HOUSES, CONSERVATION, EXTENDED_REFERENCES
        refs.update(EXTENDED_REFERENCES)
        coast = PORT[:6] + ISLAND + PORT[6:]
        trades = MERCHANTS[:8] + WORKSHOPS + MERCHANTS[8:]
        town = BRIDGE[:9] + HOUSES + BRIDGE[9:12] + CONSERVATION + BRIDGE[12:]
    if not interleaved:
        # Shorter alternative when native narration also covers other facets.
        coast = coast[:4] + coast[5:]
        trades = (("goods", "Đầu thế kỷ mười bảy, các thương nhân Nhật Bản và Trung Hoa được phép lập phố ở Hội An."), *trades)
        town = (("bridge", "Năm 1719 là năm chúa Nguyễn Phúc Chu đặt tên Lai Viễn Kiều."), *town)
    return [tuple(_paragraphs(g)) for g in (coast, trades, town)], refs


def weave(reading, report, spoken, budget, interleaved):
    """Insert intact chapters between existing anchors. Never pad to a target."""
    if (not reading or _fingerprint(reading) != _ANCHOR_SET or not budget
            or not report.get("rendered_claims") or report.get("story_arc")):
        return spoken
    traces = report["rendered_claims"]
    if interleaved and [t["claim_ids"] for t in traces] != [[r["knowledge_id"]] for r in reading.values()]:
        return spoken
    groups, refs = _edition(interleaved, report["duration_target"]["target_seconds"] // 60)
    # Compact the choice only by holding an entire reading that cannot fit.
    if sum(len(p.split()) for p in spoken) + sum(len(p.split()) for g in groups for _, p in g) > budget:
        return spoken
    new, segments = [], []
    pos = {t["answer_line_index"] // 2 - 1: t for t in traces}
    chapters = iter(groups)
    for i, text in enumerate(spoken):
        if i in pos:
            pos[i]["answer_line_index"] = 2 + 2 * len(new)
        new.append(text)
        insert = next(chapters) if interleaved and i in pos else ()
        if not interleaved and i == 0:
            insert = [item for g in groups for item in g]
        for keys, paragraph in insert:
            segments.append({"answer_line_index": 2 + 2 * len(new), "readings": keys.split(),
                             "paragraph_sha256": _digest(paragraph)})
            new.append(paragraph)
    report["editorial_reading"] = {
        "policy": _POLICY, "anchors": reading, "references": refs.copy(), "segments": segments,
        "interleaved": interleaved, "checked_on": "2027-01-01",
        "independent_editorial_review_required": True, "publication_authorized": False,
    }
    return new


def reading_matches(lines, report):
    """Audit the text, reference list, order and exact position of each aside."""
    note = report.get("editorial_reading")
    if not note and (not lines or not lines[0].startswith(_HEAD + " · ")):
        return True
    try:
        if (not isinstance(note, dict) or note["policy"] != _POLICY or note["publication_authorized"] is not False
                or note["independent_editorial_review_required"] is not True or type(note["interleaved"]) is not bool
                or report["format"] != "SPOKEN" or report["audience"] != "GENERAL"
                or not lines[0].startswith(_HEAD + " · ") or _fingerprint(note["anchors"]) != _ANCHOR_SET):
            return False
        for key, eid, facet, digest in _BINDINGS:
            anchor = note["anchors"][key]
            if (anchor["record_sha256"], anchor["entity_id"], anchor["topic"]) != (digest, eid, facet):
                return False
        groups, refs = _edition(note["interleaved"], report["duration_target"]["target_seconds"] // 60)
        if note["references"] != refs:
            return False
        expected = []
        i = 4
        for j, group in enumerate(groups):
            if note["interleaved"]:
                t = report["rendered_claims"][j]
                if t["answer_line_index"] != i or t["claim_ids"] != [note["anchors"][_BINDINGS[j][0]]["knowledge_id"]]:
                    return False
                i += 2
            for keys, text in group:
                if lines[i] != text:
                    return False
                expected.append({"answer_line_index": i, "readings": keys.split(), "paragraph_sha256": _digest(text)})
                i += 2
        return expected == note["segments"]
    except (IndexError, KeyError, AttributeError, TypeError, ValueError):
        return False
