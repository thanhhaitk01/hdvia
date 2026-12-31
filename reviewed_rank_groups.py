"""Disambiguate two same-name heritage sites within one approved locality FAQ.

A pair of official orders is distinct from a single event. Never copy one
date to another subject, resolve a new identity or synthesize a new fact.
"""
from datetime import datetime, date
from urllib.parse import urlsplit
import os
import re
import unicodedata

from knowledge_claims import claim_citations
from knowledge_recognition import normalize
from source_freshness import temporal_status


def _references(row):
    """Require two different orders and a third locator covering both entries."""
    cited = claim_citations(row)
    if len(cited) < 3 or len(cited) != len(row["provenance"]) or len(cited) != len(row["sources"]):
        return {}
    orders, index = {}, []
    for item in cited:
        if (item.get("conflicts") or item.get("conflict_count") or item.get("related_entity_id")
                or item.get("publication_authorized", True) is not True
                or temporal_status(item) != "CURRENT_OR_UNDATED"):
            return {}
        locator = item.get("locator") or ""
        refs = re.findall(r"\bđợt (\d+), mục (\d+)\b", locator.casefold())
        if "date_issued" not in item:
            if refs:
                index.append(refs)
            continue
        decision = re.match(r"Quyết định ([1-9]\d{0,5}/QĐ-TTg)(?:,|$)", locator)
        host = urlsplit(item.get("url") or item.get("source_url")).hostname
        if (not decision or len(refs) != 1 or decision[1] in orders
                or host not in ("vanban.chinhphu.vn", "datafiles.chinhphu.vn")
                or item["source"] != "Thủ tướng Chính phủ"
                or item.get("decision_number", decision[1]) != decision[1]
                or item.get("decision_date", item["date_issued"]) != item["date_issued"]):
            return {}
        orders[decision[1]] = (item["date_issued"], refs[0])
    entries = {entry for _, entry in orders.values()}
    if (len(orders) != 2 or len(entries) != 2 or not index
            or any(len(g) != 2 or set(g) != entries or g != index[0] for g in index)):
        return {}
    by_entry = {entry: number for number, (_, entry) in orders.items()}
    return {by_entry[entry]: orders[by_entry[entry]] for entry in index[0]}


def _bound_order(sentence, orders):
    numbers = re.findall(r"\bQuyết định ([1-9]\d{0,5}/QĐ-TTg)\b", sentence)
    days = re.findall(r"\bngày (\d{2}/\d{2}/\d{4})\b", sentence)
    batches = re.findall(r"\bđợt (\d+)\b", sentence)
    if len(days) != 1 or len(numbers) != 1 or numbers[0] not in orders:
        return None
    issued, entry = orders[numbers[0]]
    try:
        day = datetime.strptime(days[0], "%d/%m/%Y").date()
    except ValueError:
        return None
    if day > date.today() or day.isoformat() != issued or (batches and batches != [entry[0]]):
        return None
    return numbers[0]


def ranked_pair(row, unresolved):
    """Called only after exact scoped review and single parent recognition."""
    if (os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or row.get("domain") != "HERITAGE" or row.get("topic_id") != "topic:16"
            or row.get("related_entity_id") or row.get("conflicts") or row.get("conflict_count")
            or any(k in row for k in ("event_year", "event_date", "decision_number", "decision_date"))
            or temporal_status(row) != "CURRENT_OR_UNDATED"):
        return False
    q = normalize(row["question"])
    if (len(q) > 220 or len(row["value"]) > 750
            or not re.search(r" được xếp hạng (?:vào )?(?:những thời điểm nào|khi nào|những năm nào)$", q)):
        return False
    # Keep the full local qualifiers and each type of monument. A common
    # name alone is ambiguous when an entire district shares that name.
    parts = q.partition(" được xếp hạng ")[0].split(" và cụm ")
    if len(parts) != 2:
        return False
    left, right = [re.split(r" (?:ở|tại) ", part) for part in parts]
    if len(left) != 2 or len(right) != 2:
        return False
    kind, _, shared = left[0].partition(" ")
    group = right[0].split()
    types = {"đền", "đình", "chùa", "miếu"}
    if (kind not in types or not 2 <= len(group) <= 4 or not set(group) <= types
            or len(set(group)) != len(group) or len(shared.split()) < 2 or len(left[1].split()) < 2
            or right[1] not in {prefix + " " + shared for prefix in ("quận","huyện","xã","phường")}
            or left[1] in (shared, right[1])
            or any(normalize(x, fold=True) not in {normalize(t, fold=True) for t in group + [kind]}
                   for x in unresolved)):
        return False
    text = unicodedata.normalize("NFC", row["value"])
    sentences = text.removesuffix(".").split(". ")
    if len(sentences) != 3 or re.search(r"\b(?:chưa|không|hoặc|dự kiến|có thể|phủ nhận)\b", text, re.I):
        return False
    intro, first, second = map(normalize, sentences)
    if (not intro.startswith("ở " + normalize(row["entity"]) + " có hai di tích mang tên "
                             + shared + " được xếp hạng ")
            or not first.startswith(tuple(f"{kind} {prep} {left[1]} được xếp hạng di tích quốc gia đặc biệt "
                                         for prep in ("ở", "tại")))
            or not second.replace(" và ", " ").startswith(tuple(
                f"cụm {right[0]} {prep} {right[1]} được xếp cùng hạng " for prep in ("ở", "tại")))):
        return False
    orders = _references(row)
    return (len(orders) == 2 and len({d for d, _ in orders.values()}) == 2
            and [_bound_order(s, orders) for s in sentences[1:]] == list(orders))
