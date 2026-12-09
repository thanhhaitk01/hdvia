"""Read-only transport facility inventory. Name observations are not routable POIs."""
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FACILITY_PREFIXES = (
    ("AIRPORT", r"(?:cảng hàng không|sân bay)(?:\s+quốc tế)?"),
    ("RAIL_STATION", r"(?:nhà ga đường sắt|ga đường sắt|ga tàu hỏa|ga tàu hoả|ga)"),
    ("WATER_TERMINAL", r"(?:cảng biển|cảng tàu khách|cảng|bến tàu cao tốc|bến tàu|bến phà)"),
    ("BUS_TERMINAL", r"bến xe"),
)
FIELDS = (
    ("IDENTITY", "Tên chính thức, bí danh, mã cơ sở và loại điểm trung chuyển"),
    ("ADMIN_SCOPE", "Địa chỉ, đơn vị hành chính và phạm vi cơ sở"),
    ("COORDINATES", "Tọa độ đúng điểm đón/trả khách và nguồn đo"),
    ("SERVICE", "Đơn vị vận hành, tuyến phục vụ và thông tin liên hệ"),
    ("TRANSFER_RULES", "Điểm làm thủ tục, thời hạn và điều kiện chuyển tiếp"),
    ("ACCESSIBILITY", "Lối tiếp cận, hành lý, điểm tập trung và tiện ích"),
)


def facility_type_hint(label):
    """Strict prefix hints only, not verified classification."""
    if not isinstance(label, str):
        return None
    key = " ".join(unicodedata.normalize("NFC", label).casefold().split())
    for kind, prefix in FACILITY_PREFIXES:
        if re.fullmatch(prefix + r"\s+[\wÀ-ỹ][\wÀ-ỹ .()–-]{0,120}", key):
            return kind
    return None


def inventory_from_candidates(candidates):
    """Preserve each source candidate ID, including same-name distinct candidates."""
    observations = {}
    conflicts = set()
    excluded = []
    for row in candidates:
        if not isinstance(row, dict):
            continue
        label = row.get("canonical_name_candidate")
        hint = facility_type_hint(label)
        if not hint:
            continue
        cid = row.get("candidate_id")
        if not isinstance(cid, str) or not cid.strip():
            excluded.append({"label": label, "reason": "MISSING_CANDIDATE_ID"})
            continue
        if any(str(row.get(k) or "").upper().startswith("HOLD_") for k in
               ("candidate_status", "identity_resolution_status", "type_assignment_status")):
            excluded.append({"candidate_id": cid, "label": label, "reason": "EXISTING_HOLD"})
            conflicts.add(cid)
            continue
        observation = {"candidate_id": cid, "label": label, "facility_type_hint": hint,
                       "source_files": list(row.get("source_files") or []),
                       "status": "REVIEW_REQUIRED", "publication_policy": "REVIEW_REQUIRED",
                       "entity_id": None, "lat": None, "lon": None, "route_ready": False}
        if cid in observations and observations[cid] != observation:
            conflicts.add(cid)
            excluded.append({"candidate_id": cid, "label": label, "reason": "CONFLICTING_CANDIDATE"})
        else:
            observations[cid] = observation
    sites = [row for cid, row in sorted(observations.items()) if cid not in conflicts]
    tasks = [{"task_key": site["candidate_id"] + ":" + field,
              "candidate_id": site["candidate_id"], "label": site["label"], "field": field,
              "question": question, "publication_policy": "REVIEW_REQUIRED",
              "status": "REVIEW_REQUIRED", "required_evidence": [
                  "Nguồn chính thức và vị trí nội dung", "Ngày công bố hoặc kiểm tra",
                  "Đúng cơ sở, không thay bằng trung tâm địa phương", "Phạm vi và giới hạn dữ liệu"]}
             for site in sites for field, question in FIELDS]
    return {"site_count": len(sites), "task_count": len(tasks), "sites": sites,
            "tasks": tasks, "excluded": excluded, "policy": "READ_ONLY_NO_ROUTING_OR_PUBLICATION"}


def registry_transport_inventory():
    path = ROOT / "data" / "warehouse" / "poi_name_candidates_v1.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return inventory_from_candidates(payload["candidates"])


if __name__ == "__main__":
    print(json.dumps(registry_transport_inventory(), ensure_ascii=False, indent=2))
