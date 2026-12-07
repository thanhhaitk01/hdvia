"""Evidence-first destination dossiers. Missing facts are never inferred."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List
import re

VERSION = "1.0.0"
SPECS = (
    ("overview", "Tổng quan địa phương", ("overview",)),
    ("administration", "Địa lý và hành chính", ("geography", "administrative", "admin")),
    ("history", "Lịch sử hình thành và phát triển", ("history", "historical")),
    ("culture", "Văn hóa, con người và tín ngưỡng", ("culture", "people", "religion")),
    ("economy", "Kinh tế và thành tựu", ("economy", "industry", "achievement")),
    ("attractions", "Điểm tham quan và di sản", ("tourism", "landmarks", "heritage", "attraction")),
    ("photography", "Điểm chụp ảnh và cảnh quan", ("photo", "checkin", "scenic")),
    ("food", "Ẩm thực và đặc sản", ("food", "cuisine", "gastronomy")),
    ("festivals", "Lễ hội và sự kiện", ("festival", "event")),
    ("nature", "Thiên nhiên và môi trường", ("nature", "environment", "ecology")),
    ("guide_operations", "Cẩm nang dành cho hướng dẫn viên", ("guide", "operation", "safety", "transport")),
)

def _clean(value: Any, limit: int = 1800) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]

def _entry(title: Any, text: Any, source: Any, status: Any, metadata: Dict[str, Any] | None = None) -> Dict[str, Any]:
    state = str(status or "REFERENCE").upper()
    if state not in {"VERIFIED", "PUBLISHED", "CURATED", "REFERENCE", "CANDIDATE", "UNKNOWN"}:
        state = "REFERENCE"
    row = {"title": _clean(title, 240), "text": _clean(text), "source": _clean(source, 500),
           "status": state, "verified": state in {"VERIFIED", "PUBLISHED"}}
    meta = metadata if isinstance(metadata, dict) else {}
    if isinstance(meta.get("confidence"), (int, float)):
        row["confidence"] = max(0.0, min(1.0, float(meta["confidence"])))
    if meta.get("updated_at"):
        row["updated_at"] = _clean(meta["updated_at"], 80)
    if meta.get("knowledge_id"):
        row["knowledge_id"] = _clean(meta["knowledge_id"], 160)
    if isinstance(meta.get("keywords"), list):
        row["keywords"] = [_clean(x, 100) for x in meta["keywords"][:20]]
    return row

def _place_key(value: Any) -> str:
    return _clean(value, 240).casefold()

def reference_blocks_for_place(place: str, records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return exact-identity editorial records as explicitly unverified evidence blocks."""
    key = _place_key(place)
    if not key:
        return []
    out = []
    seen = set()
    for item in records or []:
        if not isinstance(item, dict) or _place_key(item.get("place")) != key:
            continue
        identity = str(item.get("knowledge_id") or item.get("source") or item.get("title") or "")
        if identity in seen:
            continue
        seen.add(identity)
        topic = _clean(item.get("topic"), 100).lower()
        if "itinerary" in topic or "tourism" in topic or "attraction" in topic or "heritage" in topic:
            domain = "attractions"
        elif "guide" in topic or "operation" in topic or "safety" in topic or "transport" in topic:
            domain = "guide_operations"
        elif "culture" in topic or "community" in topic:
            domain = "culture"
        elif "food" in topic or "cuisine" in topic:
            domain = "food"
        elif "festival" in topic or "event" in topic:
            domain = "festivals"
        elif "nature" in topic or "environment" in topic:
            domain = "nature"
        else:
            domain = topic or "overview"
        out.append({
            "domain": domain, "title": _clean(item.get("title") or place, 240),
            "extract": _clean(item.get("content") or item.get("summary")),
            "source": _clean(item.get("source") or "Nguồn tham khảo", 500),
            "status": str(item.get("status") or "REFERENCE").upper(),
            "confidence": item.get("confidence"), "updated_at": item.get("updated_at"),
            "knowledge_id": item.get("knowledge_id"), "keywords": item.get("keywords") or [],
        })
    return out

def _append_admin_history(name: str, sections: Dict[str, List[Dict[str, Any]]], card: Dict[str, Any]) -> None:
    """Attach candidate historical identity links without asserting geographic equivalence."""
    try:
        from province_data import resolve_province
        if resolve_province(name):
            return
        from admin_reorg_crosswalk import find_admin_history
        history = find_admin_history(name)
        matches = history.get("matches") or []
        for match in matches[:8]:
            target = _clean(match.get("target_name"), 240)
            role = match.get("match_role")
            partial = str(match.get("relation_scope", "")).startswith("PARTIAL")
            if role == "CURRENT_UNIT_CANDIDATE":
                description = f"Điều khoản sắp xếp năm 2025 ghi nhận các đơn vị tiền thân: {match.get('predecessor_text') or 'Chưa tách được danh sách tiền thân'}. "
            else:
                description = f"Địa danh được tra cứu xuất hiện trong phần mô tả đơn vị tiền thân của {target}. "
            if partial:
                description += "Điều khoản có nội dung chuyển một phần hoặc phần còn lại; không được hiểu là toàn bộ địa giới cũ chuyển sang đơn vị mới. "
            else:
                description += "Quan hệ hành chính cần được đối chiếu mã và bản đồ địa giới trước khi xem là tương đương toàn bộ. "
            description += f"Căn cứ: Nghị quyết {match.get('resolution_number') or 'chưa xác định'}, mục {match.get('article_item_number') or '—'}."
            sections["administration"].append(_entry(
                "Đối chiếu địa giới lịch sử năm 2025 (dữ liệu ứng viên)",
                description, match.get("source_url") or "Cổng Thông tin điện tử Chính phủ",
                "REFERENCE", {"knowledge_id": match.get("resolution_number") or target, "keywords": [name, target]}
            ))
        if matches:
            card["administrative_history_status"] = "CANDIDATE_REQUIRES_BOUNDARY_REVIEW"
            card["administrative_history_ambiguous"] = bool(history.get("ambiguous"))
            card["administrative_history_matches"] = [
                {"role": x.get("match_role"), "target_name": x.get("target_name"),
                 "relation_scope": x.get("relation_scope")} for x in matches[:8]
            ]
            card["administrative_effective_date"] = "2025-07-01"
    except Exception:
        # Historical crosswalk is an optional evidence layer; it must never break dossier generation.
        return

def build_destination_dossier(card: Dict[str, Any]) -> Dict[str, Any]:
    c = dict(card) if isinstance(card, dict) else {}
    name = _clean(c.get("name"), 240)
    sections: Dict[str, List[Dict[str, Any]]] = {key: [] for key, _, _ in SPECS}
    if c.get("overview"):
        sections["overview"].append(_entry(name, c["overview"], "HDVIA Destination Catalog", c.get("knowledge_status", "CURATED")))
    # Resolve current province/city identity using the national 2025 registry.
    try:
        from province_data import resolve_province, load_provinces, load_provinces_2025
        admin = resolve_province(name)
        if admin:
            registry = load_provinces()
            snapshot_date = str(registry.get("effective_date") or "")
            baseline = load_provinces_2025()
            previous = next((p for p in baseline.get("provinces", [])
                             if str(p.get("code")) == str(admin.get("code"))), None)
            unchanged = previous is not None and all(
                admin.get(k) == previous.get(k) for k in ("name", "type", "formed_from"))
            # The updated registry's snapshot date is not a legal effective date.
            effective = str(admin.get("effective_from") or
                            (baseline.get("effective_date") if unchanged else "") or "NOT_ESTABLISHED")
            source = str(registry.get("source") or "Danh mục hành chính HDVIA")
            formed = ", ".join(admin.get("formed_from") or [])
            hubs = ", ".join(admin.get("tourism_hubs") or [])
            admin_text = f"{admin.get('name')} ({admin.get('type') or 'đơn vị hành chính'}), thuộc {admin.get('region') or 'Việt Nam'}. "
            if formed:
                admin_text += f"Được hình thành từ các đơn vị trước đây: {formed}. "
            if hubs:
                admin_text += f"Các địa bàn du lịch được danh mục nhận diện: {hubs}. "
            admin_text += (f"Thông tin hành chính áp dụng từ {effective}. " if effective != "NOT_ESTABLISHED" else "Chưa xác định ngày hiệu lực pháp lý. ")
            if snapshot_date:
                admin_text += f"Danh mục cập nhật đến {snapshot_date}. "
            admin_text += f"Nguồn danh mục: {source}."
            c["administrative_snapshot_date"] = snapshot_date
            sections["administration"].append(_entry("Đơn vị hành chính hiện hành và phạm vi sau sắp xếp", admin_text, source, "REFERENCE"))
            c["administrative_effective_date"] = effective
            c["administrative_source"] = source
            c["administrative_formed_from"] = admin.get("formed_from") or []
            c["administrative_tourism_hubs"] = admin.get("tourism_hubs") or []
    except Exception:
        pass
    _append_admin_history(name, sections, c)
    if c.get("region"):
        sections["administration"].append(_entry("Vùng địa lý", c["region"], "HDVIA Destination Catalog", "CURATED"))
    for key, field, title in (("history", "history", "Thông tin lịch sử hiện có"),
                              ("culture", "culture", "Văn hóa địa phương"),
                              ("food", "food", "Ẩm thực và đặc sản")):
        if c.get(field):
            sections[key].append(_entry(title, c[field], "HDVIA Destination Catalog", c.get("knowledge_status", "CURATED")))
    highlights = c.get("highlights") or []
    if isinstance(highlights, list) and highlights:
        sections["attractions"].append(_entry("Điểm nổi bật trong danh mục", " · ".join(map(str, highlights[:30])), "HDVIA Destination Catalog", "CURATED"))
    for block in (c.get("knowledge_blocks") or [])[:80]:
        if not isinstance(block, dict):
            continue
        domain = _clean(block.get("domain") or block.get("category") or block.get("topic"), 80).lower()
        text = _clean(block.get("extract") or block.get("content") or block.get("summary"))
        if not text:
            continue
        target = next((key for key, _, aliases in SPECS if any(alias in domain for alias in aliases)), "overview")
        sections[target].append(_entry(block.get("title") or name, text, block.get("source") or "Nguồn tham khảo", block.get("status") or "REFERENCE", block))
    for item in (c.get("related_entities") or [])[:30]:
        if isinstance(item, dict) and (item.get("label") or item.get("title")) and (item.get("description") or item.get("extract")):
            sections["culture"].append(_entry(item.get("label") or item.get("title"), item.get("description") or item.get("extract"), item.get("source") or "Nguồn tham khảo", item.get("status") or "REFERENCE"))
    sources = []
    for item in (c.get("web_sources") or [])[:40]:
        if isinstance(item, dict) and (item.get("url") or item.get("source")):
            sources.append(_clean(item.get("url") or item.get("source"), 500))
    for rows in sections.values():
        sources.extend(x["source"] for x in rows if x["source"])
    missing = [{"section": key, "label": label} for key, label, _ in SPECS if not sections[key]]
    populated = sum(bool(rows) for rows in sections.values())
    return {"version": VERSION, "name": name, "generated_at": datetime.now(timezone.utc).isoformat(),
            "administrative_effective_date": c.get("administrative_effective_date") or "NOT_ESTABLISHED",
            "administrative_snapshot_date": c.get("administrative_snapshot_date") or "",
            "administrative_source": c.get("administrative_source") or "",
            "administrative_formed_from": c.get("administrative_formed_from") or [],
            "administrative_tourism_hubs": c.get("administrative_tourism_hubs") or [],
            "administrative_history_status": c.get("administrative_history_status") or "NOT_FOUND",
            "administrative_history_ambiguous": c.get("administrative_history_ambiguous", False),
            "administrative_history_matches": c.get("administrative_history_matches") or [],
            "sections": sections, "coverage": {"populated_sections": populated, "total_sections": len(SPECS),
            "ratio": round(populated / len(SPECS), 3), "missing": missing},
            "sources": list(dict.fromkeys(sources))[:80], "knowledge_status": c.get("knowledge_status", "UNKNOWN"),
            "evidence_policy": "Giữ nguyên trạng thái nguồn; không suy diễn dữ kiện còn thiếu."}

def render_destination_dossier(dossier: Dict[str, Any], max_chars: int = 5000) -> str:
    d = dossier if isinstance(dossier, dict) else {}
    labels = {key: label for key, label, _ in SPECS}
    lines = [f"HỒ SƠ ĐỊA PHƯƠNG: {_clean(d.get('name'), 240)}"]
    for key, rows in (d.get("sections") or {}).items():
        if not rows:
            continue
        lines.append("\n" + labels.get(key, key))
        for row in rows[:5]:
            text = _clean(row.get("text"), 900)
            if text:
                lines.append("• " + text)
    missing = [x.get("label") for x in (d.get("coverage") or {}).get("missing", []) if isinstance(x, dict)]
    if missing:
        lines.append("\nNội dung chưa đủ tư liệu xác minh: " + ", ".join(missing[:8]) + ".")
    return "\n".join(lines)[:max(500, int(max_chars))]
