"""Evidence-preserving parser for Vietnam's 2025 commune reorganization provisions."""
from __future__ import annotations
import re
import unicodedata
from typing import Any, Dict, List

TARGET_RE = re.compile(
    r"thành\s*(xã|phường|đặc khu)\s*(?:mới\s*)?có\s*tên gọi là\s*\*{0,2}((?:xã|phường|đặc khu)\s*[^*.\n]+)\*{0,2}",
    re.IGNORECASE,
)
NUMBERED_RE = re.compile(r"^(\d{1,3})\\?\.\s*(?:Sắp xếp|Nhập)(.*)$", re.IGNORECASE)
RESOLUTION_RE = re.compile(r"Nghị quyết số\s+(\d+/NQ-UBTVQH15)", re.IGNORECASE)
MENTION_RE = re.compile(
    r"\b(xã|phường|thị trấn|đặc khu|huyện|quận|thị xã|thành phố)\s*([^,.;]+?)(?=\s*(?:,|;|\.|$|\())",
    re.IGNORECASE,
)

def parse_official_markdown(markdown: str, source_url: str) -> Dict[str, Any]:
    records: List[Dict[str, Any]] = []
    seen, section, resolution = set(), "", ""
    unchanged_summaries, resolution_numbers = set(), set()
    for raw in (markdown or "").splitlines():
        line = unicodedata.normalize("NFC", raw.strip())
        if re.match(r"^#{2,4}\s+", line) and "danh sách" in line.casefold() and not re.search(
            r"chủ tịch|bí thư|trụ sở|chi tiết", line, re.IGNORECASE
        ):
            section = re.sub(r"^#{2,4}\s+", "", line).strip()
        rm = RESOLUTION_RE.search(line)
        if rm:
            resolution = rm.group(1)
            resolution_numbers.add(resolution)
        if "không thực hiện sắp xếp là" in line.casefold():
            unchanged_summaries.add(re.sub(r"^#{1,6}\s*", "", line).strip())
        numbered = re.sub(r"^#{1,6}\s*", "", line).replace(r"\.", ".")
        item = NUMBERED_RE.match(numbered)
        if not item:
            continue
        provision = item.group(0).strip()
        target = TARGET_RE.search(provision)
        if not target:
            continue
        target_type, target_name = target.groups()
        target_name = re.sub(r"\s+", " ", target_name).strip().rstrip(".")
        target_name = re.sub(r"^(xã|phường|đặc khu)(?=\S)", r"\1 ", target_name, flags=re.I)
        old_part = provision[:target.start()]
        mentions = [{"type": m.group(1).lower(), "name": re.sub(r"\s+", " ", m.group(2)).strip()}
                    for m in MENTION_RE.finditer(old_part)]
        partial = bool(re.search(r"một phần diện tích|phần còn lại của", provision, re.IGNORECASE))
        record_id = f"{resolution or 'resolution-unresolved'}:{item.group(1)}:{target_name}"
        if record_id in seen:
            continue
        seen.add(record_id)
        records.append({
            "record_id": record_id, "target_type": target_type.lower(), "target_name": target_name,
            "current_province_section": section, "resolution_number": resolution or None,
            "article_item_number": int(item.group(1)), "predecessor_mentions": mentions,
            "relation_scope": "PARTIAL_OR_REMAINDER_REQUIRES_LEGAL_REVIEW" if partial else "WHOLE_OR_UNSPECIFIED_REQUIRES_REVIEW",
            "legal_provision": provision, "evidence_status": "REFERENCE",
            "publication_status": "CANDIDATE_NOT_PUBLISHED", "source_url": source_url,
        })
    return {"records": records, "audit": {
        "record_count": len(records), "resolution_numbers": sorted(resolution_numbers),
        "unchanged_summary_line_count": len(unchanged_summaries),
        "partial_or_remainder_count": sum(x["relation_scope"].startswith("PARTIAL") for x in records),
        "completeness": "INCOMPLETE_REQUIRES_RECONCILIATION", "publishable": False,
    }}

def validate_crosswalk_payload(payload: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        return ["records phải là một danh sách"]
    seen = set()
    for i, row in enumerate(records):
        if not isinstance(row, dict):
            errors.append(f"records[{i}] không phải object")
            continue
        for field in ("record_id", "target_name", "legal_provision", "source_url"):
            if not row.get(field):
                errors.append(f"records[{i}] thiếu {field}")
        key = row.get("record_id")
        if key in seen:
            errors.append(f"record_id trùng: {key}")
        seen.add(key)
        if row.get("publication_status") != "CANDIDATE_NOT_PUBLISHED":
            errors.append(f"records[{i}] có trạng thái xuất bản không an toàn")
        if str(row.get("relation_scope", "")).startswith("PARTIAL") and not row.get("legal_provision"):
            errors.append(f"records[{i}] thiếu căn cứ cho quan hệ một phần")
    return errors
