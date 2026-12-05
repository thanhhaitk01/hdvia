"""Evidence-preserving parser and lookup for Vietnam's 2025 commune reorganization."""
from __future__ import annotations
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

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

def _normalize(value: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value or "")).casefold()).strip()

def _bare_admin_name(value: str) -> str:
    return re.sub(r"^(?:xã|phường|thị trấn|đặc khu|huyện|quận|thị xã|thành phố)\s+", "", value, flags=re.I).strip()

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
        predecessor_text = provision[:target.start()].strip()
        mentions = [{"type": m.group(1).lower(), "name": re.sub(r"\s+", " ", m.group(2)).strip()}
                    for m in MENTION_RE.finditer(predecessor_text)]
        partial = bool(re.search(r"một phần diện tích|phần còn lại của", provision, re.IGNORECASE))
        record_id = f"{resolution or 'resolution-unresolved'}:{item.group(1)}:{target_name}"
        if record_id in seen:
            continue
        seen.add(record_id)
        records.append({
            "record_id": record_id, "target_type": target_type.lower(), "target_name": target_name,
            "current_province_section": section, "resolution_number": resolution or None,
            "article_item_number": int(item.group(1)), "predecessor_text": predecessor_text,
            "predecessor_mentions": mentions,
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

@lru_cache(maxsize=1)
def load_crosswalk_records() -> List[Dict[str, Any]]:
    """Load the six committed candidate parts once per process."""
    root = Path(__file__).resolve().parent / "data" / "admin_reorg_crosswalk_2025"
    records: List[Dict[str, Any]] = []
    seen = set()
    for path in sorted(root.glob("part_*.json")):
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        for row in payload.get("records", []):
            if not isinstance(row, dict):
                continue
            record_id = row.get("record_id")
            if record_id and record_id not in seen:
                seen.add(record_id)
                records.append(row)
    return records

def find_admin_history(query: str, records: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Find exact current names or predecessor-name mentions; never assert boundary equivalence."""
    q = _normalize(query)
    if not q:
        return {"query": query, "matches": [], "ambiguous": False, "complete": False, "status": "NOT_FOUND"}
    bare_q = _normalize(_bare_admin_name(q))
    # A one-word query without an administrative type is too collision-prone.
    has_type = bool(re.match(r"^(xã|phường|thị trấn|đặc khu|huyện|quận|thị xã|thành phố)\s+", q))
    if len(bare_q.split()) == 1 and not has_type:
        return {"query": query, "matches": [], "ambiguous": False, "complete": False, "status": "NEEDS_MORE_CONTEXT"}
    source_rows = records if records is not None else load_crosswalk_records()
    matches: List[Dict[str, Any]] = []
    seen = set()
    for row in source_rows:
        if not isinstance(row, dict):
            continue
        target_name = str(row.get("target_name") or "")
        target_bare = _normalize(_bare_admin_name(target_name))
        target_norm = _normalize(target_name)
        role = None
        if q in {target_norm, target_bare} or bare_q == target_bare:
            role = "CURRENT_UNIT_CANDIDATE"
        predecessor_text = str(row.get("predecessor_text") or "")
        if not predecessor_text:
            predecessor_text = str(row.get("legal_provision") or "").split("thành", 1)[0]
        predecessor_norm = _normalize(predecessor_text)
        needle = bare_q if not has_type else q
        if needle and re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", predecessor_norm):
            role = "HISTORICAL_PREDECESSOR_CANDIDATE"
        if not role:
            continue
        identity = (row.get("record_id"), role)
        if identity in seen:
            continue
        seen.add(identity)
        matches.append({
            "match_role": role, "target_name": target_name,
            "predecessor_text": predecessor_text,
            "resolution_number": row.get("resolution_number"),
            "article_item_number": row.get("article_item_number"),
            "relation_scope": row.get("relation_scope", "UNKNOWN_REQUIRES_REVIEW"),
            "legal_provision": row.get("legal_provision", ""),
            "source_url": row.get("source_url", ""),
            "publication_status": row.get("publication_status", "CANDIDATE_NOT_PUBLISHED"),
            "boundary_review_required": True,
        })
    matches.sort(key=lambda x: (x["target_name"], x["match_role"]))
    return {
        "query": query, "matches": matches,
        "ambiguous": len({x["target_name"] for x in matches}) > 1,
        "complete": False,
        "status": "CANDIDATE_MATCHES" if matches else "NOT_FOUND",
    }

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
