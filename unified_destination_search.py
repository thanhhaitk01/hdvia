"""Unified Hanh Trinh AI search.

One input can resolve either a destination/place question or a multi-stop itinerary.
The resolver reads curated catalog data, 34-province administrative master data,
knowledge records and the linked 8-warehouse Data Core when available.
"""
from __future__ import annotations
import re
import unicodedata
from typing import Any, Dict, List

from destination_catalog import DESTINATIONS
from province_data import PROVINCES_CURRENT
from knowledge_layer import search_knowledge


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text or "").lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text.replace("đ", "d")).strip()


def _score(query: str, values: List[str]) -> int:
    q = norm(query)
    if not q:
        return 0
    q_tokens = {t for t in q.split() if len(t) >= 3}
    score = 0
    for value in values:
        v = norm(value)
        if not v:
            continue
        if v == q:
            score = max(score, 100)
        elif v and v in q and len(v) >= 3:
            score = max(score, 90)
        elif q and q in v and len(q) >= 3:
            score = max(score, 80)
        else:
            overlap = q_tokens & {t for t in v.split() if len(t) >= 3}
            if len(overlap) >= 2:
                score = max(score, 45 + len(overlap) * 5)
    return score


# Keep the public binary intent contract. Informational requests use PLACE even
# when the subject is not a geographic place. These patterns are not factual
# evidence or a replacement for the entity recognizer.
_PLAN_REQUEST = re.compile(
    r"\b(?:lap|phan tich|thiet ke|goi y|len|xay dung|sap xep|toi uu)\s+"
    r"(?:(?:cho|minh|mot|giup|toi|tui|anh|em|chung ta)\s+){0,4}"
    r"(?:hanh trinh|lich trinh|tour|ke hoach|lich tham quan|lich di|chuong trinh du lich)\b"
)
_NEGATED_PLAN = re.compile(
    r"\b(?:khong can|khong muon|khong yeu cau|khong|dung)\s+(?:phai\s+)?"
    r"(?:(?:ban|anh|em|minh|toi|chung ta)\s+){0,2}(?:phai\s+)?"
    r"(?:lap|len|thiet ke|xay dung|sap xep|phan tich|goi y)\b"
)
_INFORMATION = re.compile(
    r"\b(?:gia bao nhieu|bao nhieu tien|gia tour|bao gia|gia ve|gia xe|"
    r"co bao gom|da bao gom|bao gom nhung gi|an sang khong|co an|lich su|la gi|"
    r"o dau|bao xa|bao lau|may gio|khi nao|ngay nao|thoi tiet|mo cua|dong cua|"
    r"ve vao|duoc cong nhan|so sanh|co phu hop|co tot khong|co nen|co bat buoc|"
    r"thong tin|gioi thieu|phuong tien gi|da di|co nhung diem nao)\b"
)
_TRIP_DESIRE = re.compile(r"\b(?:muon|du dinh|dinh|se) di\b")
_TRAVEL_GOAL = re.compile(r"\bde (?:tim hieu|kham pha|tham quan|nghi duong)\b")
_DURATION = re.compile(r"\b\d+\s*(?:ngay|n\s*\d+\s*d)\b")
_ROUTE_SEPARATOR = re.compile(r"\s[-–—]\s|→|->")


def _has_known_route_stops(query: str) -> bool:
    """Recognize route syntax without selecting an ambiguous entity or verifying facts."""
    raw_segments = _ROUTE_SEPARATOR.split(query)
    if len(raw_segments) < 2:
        return False
    # Reuse the canonical alias index (including POIs), not substring matching
    # of arbitrary descriptions. Load only on implicit-route queries.
    from knowledge_recognition import build_index, normalize

    index, _ = build_index()
    names = {
        norm(v) for row in (*DESTINATIONS, *PROVINCES_CURRENT)
        for v in (row.get("name", ""), *(row.get("aliases") or [])) if v
    }

    def geographic_alias(value: str) -> bool:
        exact = normalize(value)
        folded = normalize(value, fold=True)
        rows = index[False].get(exact, {})
        if not rows and exact == folded:
            rows = index[True].get(folded, {})
        # An ambiguous name may establish travel syntax only when every
        # candidate is geographic. Identity resolution stays with its owner.
        if rows:
            return all(row.get("is_geographic") is True for row in rows.values())
        # Keep the existing catalog fallback for names not in the index.
        return norm(value) in names

    # Some single entities contain a dash in their official name.
    if geographic_alias(query):
        return False
    # A route stop may itself contain a dash. Try up to three adjacent
    # fragments, longest first, so one compound name counts as one stop.
    matched = i = 0
    while i < len(raw_segments):
        for end in range(min(i + 3, len(raw_segments)), i, -1):
            if geographic_alias(" ".join(raw_segments[i:end])):
                matched += 1
                i = end
                break
        else:
            i += 1
        if matched >= 2:
            return True
    return False


def classify_query(query: str) -> str:
    q = norm(query)
    clauses = [part for c in re.split(r"[,;.!?\n]+", query)
               for part in re.split(r"\b(?:nhung|tuy nhien|ma(?=\s+hay\b))\b", norm(c)) if part.strip()]
    if (query.rstrip().endswith("?") and not query.lstrip().startswith("AI ")
            and re.match(r"^ai\s+(?:da\s+)?(?:lap|len|thiet ke|xay dung)\b", q)
            and not re.search(r"\b(?:giup|cho toi|cho minh)\b", q)):
        return "PLACE"
    if any(_PLAN_REQUEST.search(c) and not _NEGATED_PLAN.search(c) for c in clauses):
        return "ITINERARY"
    if _NEGATED_PLAN.search(q):
        return "PLACE"
    # An explicitly stated travel goal is distinct from a history lookup.
    if _TRIP_DESIRE.search(q) and _TRAVEL_GOAL.search(q) and not any(
        _INFORMATION.search(c) for c in clauses if not _TRAVEL_GOAL.search(c)
    ) and "?" not in query:
        return "ITINERARY"
    if _INFORMATION.search(q) or re.search(r"\b(?:bao nhieu|chua|khong)\s*$", q):
        return "PLACE"
    if re.search(r"(?im)^\s*(?:ngày|ngay)\s+\d+\s*:", query):
        return "ITINERARY"
    if "->" in query or "→" in query:
        return "ITINERARY"
    if _ROUTE_SEPARATOR.search(query) and (_DURATION.search(q) or _has_known_route_stops(query)):
        return "ITINERARY"
    if _TRIP_DESIRE.search(q) or re.search(r"\bdi .+ roi .+\b", q):
        return "ITINERARY"
    if _DURATION.search(q) and re.search(r"\b(?:hanh trinh|lich trinh|tour|di qua|ve lai|tu .+ den)\b", q):
        return "ITINERARY"
    return "PLACE"


def search_catalog(q):
    """Rank local records independently so equal names keep their own links."""
    destination_hits: List[Dict[str, Any]] = []
    province_hits: List[Dict[str, Any]] = []

    for d in DESTINATIONS:
        score = _score(q, [d.get("name", ""), d.get("slug", ""), *(d.get("aliases") or []), *(d.get("highlights") or [])])
        if score >= 15:
            destination_hits.append({"score": score, "record": d})
    destination_hits.sort(key=lambda x: -x["score"])

    for p in PROVINCES_CURRENT:
        score = _score(q, [p.get("name", ""), p.get("slug", ""), *(p.get("aliases") or []), *(p.get("tourism_hubs") or [])])
        if score >= 15:
            province_hits.append({"score": score, "record": p})
    province_hits.sort(key=lambda x: -x["score"])

    return destination_hits, province_hits


def unified_search(query: str, *, warehouse_context: Dict[str, List[Dict[str, Any]]] | None = None) -> Dict[str, Any]:
    q = str(query or "").strip()
    if not q:
        return {"intent": "EMPTY", "query": q, "matches": [], "context": {}}

    intent = classify_query(q)
    destination_hits, province_hits = search_catalog(q)

    knowledge = search_knowledge(q, limit=8)
    linked = warehouse_context or {}
    linked_hits = []
    for kind, rows in linked.items():
        if kind == "lineage":
            continue
        for row in rows:
            hay = [row.get("name"), row.get("title"), row.get("place"), row.get("topic"), row.get("content"), row.get("insight")]
            score = _score(q, [str(v) for v in hay if v])
            if score:
                linked_hits.append({"score": score, "kind": kind, "record": row})
    linked_hits.sort(key=lambda x: -x["score"])

    parent = destination_hits[0]["record"] if destination_hits else None
    if not parent and province_hits:
        pn = norm(province_hits[0]["record"].get("name", ""))
        for d in DESTINATIONS:
            if pn and pn in norm(d.get("name", "")):
                parent = d
                break

    related_destinations = destination_hits[:8]
    if parent and not related_destinations:
        related_destinations = [{"score": 100, "record": parent}]
    if province_hits:
        # Province-level searches should not surface unrelated national destinations.
        # The province master data already carries compact tourism hubs for the UI.
        province_top = province_hits[0]["record"]
        province_name = norm(province_top.get("name", ""))
        exact_dest = [x for x in destination_hits if province_name in norm(x["record"].get("name", ""))]
        if exact_dest:
            related_destinations = exact_dest[:8]

    context = {
        "primary_destination": parent,
        "provinces": [x["record"] for x in province_hits[:5]],
        "destinations": [x["record"] for x in related_destinations[:10]],
        "knowledge": knowledge,
        "warehouse": linked_hits[:20],
    }
    return {
        "intent": intent,
        "query": q,
        "summary": _summary(q, intent, parent, province_hits, destination_hits, knowledge),
        "context": context,
        "matches": destination_hits[:10],
    }


def _summary(q, intent, parent, province_hits, destination_hits, knowledge):
    if intent == "ITINERARY":
        return "HDVIA nhận diện đây là yêu cầu về hành trình và sẽ kết hợp phân tích lịch trình với dữ liệu điểm đến, thời tiết, rủi ro và kinh nghiệm HDV."
    if parent:
        return f"HDVIA nhận diện {q} là điểm đến/địa danh liên quan đến {parent.get('name')}."
    if province_hits:
        return f"HDVIA nhận diện {q} là khu vực hành chính/điểm đến và đang tổng hợp dữ liệu liên quan."
    if knowledge:
        return f"HDVIA đã tìm thấy {len(knowledge)} nội dung tri thức liên quan đến {q}."
    if destination_hits:
        return f"HDVIA tìm thấy {len(destination_hits)} điểm đến phù hợp với {q}."
    return f"Chưa có dữ liệu đủ mạnh cho {q}. Hãy kiểm tra lại tên điểm đến hoặc thử từ khóa cụ thể hơn."
