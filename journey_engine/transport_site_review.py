"""Read-only transport facility inventory. Name observations are not routable POIs."""
import json
import re
import unicodedata
from copy import deepcopy
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FACILITY_PREFIXES = (
    ("AIRPORT", r"(?:cảng hàng không|sân bay)(?:\s+quốc tế)?"),
    ("RAIL_STATION", r"(?:nhà ga đường sắt|ga đường sắt|ga tàu hỏa|ga tàu hoả|ga)"),
    ("WATER_TERMINAL", r"(?:cảng biển|cảng tàu khách|cảng|bến cảng|bến tàu cao tốc|bến tàu|bến phà)"),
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


BASE_EVIDENCE = (
    "Nguồn chính thức và vị trí nội dung", "Ngày công bố hoặc kiểm tra",
    "Đúng cơ sở, không thay bằng trung tâm địa phương", "Phạm vi và giới hạn dữ liệu",
)
RAIL_COORDINATE_EVIDENCE = (
    "Phân biệt tọa độ cơ sở ga, cổng hành khách và điểm tập trung hoặc đón đoàn.",
    "Xác minh hệ quy chiếu gốc, địa giới hiện hành và nguồn độc lập cho từng vị trí.",
    "Đối chiếu cổng hành khách và điểm đón đoàn với đơn vị vận hành, kèm ngày hiệu lực.",
)
OTHER_COORDINATE_EVIDENCE = (
    "Phân biệt cơ sở, nhà ga hành khách, cầu bến, cổng ra vào, phòng vé và điểm đón đoàn.",
    "Xác minh hệ quy chiếu gốc, địa giới hiện hành và nguồn cho từng vị trí.",
)
WATER_EVIDENCE = {
    "IDENTITY": (
        "Xác minh cảng đa chức năng (cá, khách, hàng hóa, dân sinh, phà, du lịch); không loại trừ theo tên gọi.",
        "Phân biệt cảng, cầu bến và điểm đón; chỉ hợp nhất danh tính khi có bằng chứng.",
    ),
    "ADMIN_SCOPE": (
        "Phân biệt phạm vi cảng với địa chỉ đơn vị quản lý và cầu bến phục vụ khách.",
    ),
    "COORDINATES": (
        "Xác minh tọa độ đúng cầu bến hoặc điểm lên tàu, không thay bằng phòng vé hay tâm cảng.",
    ),
    "SERVICE": (
        "Nguồn xác nhận chức năng và khả năng chở khách hợp lệ tại bến; không suy ra từ tên cảng cá hoặc hàng hóa.",
        "Phân biệt tuyến và đơn vị vận hành với lịch hoặc tình trạng chuyến hiện hành chưa xác nhận.",
    ),
    "TRANSFER_RULES": (
        "Ghi ngày hiệu lực, thay đổi điểm đón và điều kiện làm thủ tục theo nguồn; không dùng bến cũ như bến hiện hành.",
    ),
    "ACCESSIBILITY": (
        "Xác minh lối đi dành cho khách, điều kiện tiếp cận và vị trí tập trung tại cảng dùng chung.",
    ),
}


def required_evidence_for(facility_type, field):
    """Research requirements only; neither a function assignment nor route approval."""
    extra = WATER_EVIDENCE.get(field, ()) if facility_type == "WATER_TERMINAL" else ()
    if field == "COORDINATES":
        extra += RAIL_COORDINATE_EVIDENCE if facility_type == "RAIL_STATION" else OTHER_COORDINATE_EVIDENCE
    return list(BASE_EVIDENCE + extra)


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
                       "source_reference": dict(row["source_reference"]) if isinstance(row.get("source_reference"), dict) else None,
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
              "status": "REVIEW_REQUIRED",
              "required_evidence": required_evidence_for(site["facility_type_hint"], field)}
             for site in sites for field, question in FIELDS]
    return {"site_count": len(sites), "task_count": len(tasks), "sites": sites,
            "tasks": tasks, "excluded": excluded, "policy": "READ_ONLY_NO_ROUTING_OR_PUBLICATION"}


STAGED_EVIDENCE_FILES = {
    mode: f"data/staging/beta3/transport_{mode}_evidence_2026-12-10.json"
    for mode in ("air", "rail", "water", "bus")
}

COMMON_COORDINATE_SCOPES = {
    "FACILITY_REFERENCE": "FACILITY",
    "PASSENGER_TERMINAL_REFERENCE": "PASSENGER_TERMINAL",
    "TICKET_OFFICE_REFERENCE": "TICKET_OFFICE",
    "OPERATOR_PUBLIC_DIRECTIONS_TARGET": "UNSPECIFIED_DIRECTIONS_TARGET",
    "PASSENGER_ENTRANCE_REFERENCE": "PASSENGER_ENTRANCE",
    "GROUP_PICKUP_POINT_REFERENCE": "GROUP_PICKUP",
}
MODE_COORDINATE_SCOPES = {
    "rail": {
        "RAIL_STATION_MAP_NODE_REFERENCE": "FACILITY",
        "STATION_BUILDING_MAP_REFERENCE": "FACILITY",
        "CULTURAL_SITE_REFERENCE": "FACILITY",
        "HISTORICAL_GAZETTEER_CENTER_REFERENCE": "FACILITY",
    },
    "air": {"AERODROME_REFERENCE_POINT": "FACILITY"},
    "water": {"BERTH_REFERENCE": "BERTH"},
    "bus": {},
}
RAIL_REVIEW_STATUSES = {
    "MAP_REFERENCE_ONLY_PUBLIC_PICKUP_UNCONFIRMED",
    "HISTORICAL_GAZETTEER_REFERENCE_PUBLIC_PICKUP_UNCONFIRMED",
    "FACILITY_LOCATION_CORROBORATED_PUBLIC_PICKUP_UNCONFIRMED",
}
COORDINATE_FIELDS = {
    "latitude", "longitude", "scope", "source_url", "locator", "observed_on",
    "target_url", "source_year", "original_coordinates_dms", "coordinate_datum",
    "historical_administrative_label", "source_dependency", "osm_object_type",
    "osm_object_id", "osm_feature",
}


def _source_url(value):
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and url.username is None
    except ValueError:
        return False


def _coordinate_review(mode, observations, status, note):
    allowed_statuses = RAIL_REVIEW_STATUSES if mode == "rail" else {"REVIEW_REQUIRED"}
    label = "rail" if mode == "rail" else "transport"
    if observations is None:
        observations = []
    if (not isinstance(observations, list)
            or (observations and (status is None or note is None))
            or (status is not None and (not isinstance(status, str) or status not in allowed_statuses))
            or (note is not None and (not isinstance(note, str) or not note.strip()))):
        raise ValueError(f"Invalid {label} coordinate review")
    scopes = {**COMMON_COORDINATE_SCOPES, **MODE_COORDINATE_SCOPES[mode]}
    by_scope = {scope: [] for scope in dict.fromkeys(scopes.values())}
    for index, row in enumerate(observations):
        if not isinstance(row, dict) or set(row) - COORDINATE_FIELDS:
            raise ValueError(f"Invalid {label} coordinate observation")
        scope, observed = row.get("scope"), row.get("observed_on")
        if (not isinstance(scope, str) or scope not in scopes
                or not _source_url(row.get("source_url"))
                or not isinstance(row.get("locator"), str) or not row["locator"].strip()
                or ("target_url" in row and not _source_url(row["target_url"]))
                or any(type(row.get(key)) not in (int, float) or not -bound <= row[key] <= bound
                       for key, bound in (("latitude", 90), ("longitude", 180)))):
            raise ValueError(f"Invalid {label} coordinate source, scope or values")
        try:
            if date.fromisoformat(observed).isoformat() != observed:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"Invalid {label} coordinate observation date") from None
        if scope == "HISTORICAL_GAZETTEER_CENTER_REFERENCE":
            dms = row.get("original_coordinates_dms")
            if (row.get("coordinate_datum") != "NOT_VERIFIED_FOR_WGS84_ROUTING"
                    or not isinstance(dms, dict) or set(dms) != {"latitude", "longitude"}
                    or not all(isinstance(value, str) and value.strip() for value in dms.values())
                    or not isinstance(row.get("historical_administrative_label"), str)
                    or not row["historical_administrative_label"].strip()):
                raise ValueError("Historical rail coordinates require original datum and locality context")
        by_scope[scopes[scope]].append(index)
    return {
        "coordinate_observations": deepcopy(observations),
        "observation_indexes_by_scope": by_scope,
        "source_review_status": status,
        "source_review_note": note,
        "datum_verification": "UNVERIFIED",
        "current_admin_scope_verification": "UNVERIFIED",
        "verification_status": "REVIEW_REQUIRED",
    }


def link_staged_evidence(report, payloads):
    """Join held observations by exact candidate ID; never promote a location."""
    if report.get("policy") != "READ_ONLY_NO_ROUTING_OR_PUBLICATION":
        raise ValueError("Expected a held transport inventory")
    if set(payloads) != set(STAGED_EVIDENCE_FILES):
        raise ValueError("Incomplete staged transport evidence files")
    sites = report["sites"]
    expected = {
        s["candidate_id"]: s for s in sites
        if s["candidate_id"].startswith("transport-lead:")
    }
    linked = {}
    summary = {}
    for mode, payload in payloads.items():
        if (not isinstance(payload, dict)
                or payload.get("policy") != "REVIEW_REQUIRED_NO_ROUTING_OR_PUBLICATION"
                or not isinstance(payload.get("records"), list)):
            raise ValueError("Invalid staged evidence policy")
        count = addresses = 0
        for row in payload["records"]:
            if not isinstance(row, dict):
                raise ValueError("Invalid staged evidence record")
            cid = row.get("candidate_id")
            source = row.get("identity_source")
            if (not isinstance(cid, str) or cid not in expected
                    or not cid.startswith(f"transport-lead:{mode}:") or cid in linked
                    or row.get("review_status") != "REVIEW_REQUIRED"
                    or row.get("publication_status") != "NOT_PUBLISHED"
                    or row.get("route_ready") is not False
                    or row.get("service_status") != "UNCONFIRMED"
                    or any(row.get(k) is not None for k in ("entity_id", "lat", "lon"))
                    or not isinstance(source, dict)
                    or not isinstance(source.get("url"), str)
                    or not source["url"].startswith("https://")
                    or not isinstance(source.get("locator"), str)
                    or not source["locator"].strip()
                    or not row.get("observed_on")):
                raise ValueError("Invalid held transport evidence")
            address = row.get("observed_address") or row.get("observed_contact_admin_scope")
            linked[cid] = {
                "candidate_id": cid,
                "source_file": STAGED_EVIDENCE_FILES[mode],
                "identity_source": dict(source),
                "observed_on": row["observed_on"],
                "has_address_observation": bool(address),
                "review_status": "REVIEW_REQUIRED",
            }
            linked[cid]["coordinate_review"] = _coordinate_review(
                mode, row.get("coordinate_observations", []), row.get("coordinate_review_status"),
                row.get("coordinate_review_note"),
            )
            count += 1
            addresses += bool(address)
        summary[mode] = {"observations": count, "with_address_observation": addresses}
    if set(linked) != set(expected):
        raise ValueError("Staged evidence does not cover the source-lead inventory")
    return {
        **report,
        "sites": [
            {**site, "staged_evidence_ref": linked[site["candidate_id"]]}
            if site["candidate_id"] in linked else site
            for site in sites
        ],
        "staged_evidence_summary": {
            "linked_observations": len(linked),
            "unlinked_inventory_sites": len(sites) - len(linked),
            "by_mode": summary,
            "policy": "REVIEW_ONLY_NOT_VERIFIED",
        },
    }


def registry_transport_inventory():
    path = ROOT / "data" / "warehouse" / "poi_name_candidates_v1.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    staging = ROOT / "data" / "staging" / "beta3" / "transport_source_leads_2026-12-09.json"
    leads = json.loads(staging.read_text(encoding="utf-8"))
    if leads.get("policy") != "REVIEW_REQUIRED_NO_ROUTING_OR_PUBLICATION":
        raise ValueError("Invalid transport source-lead policy")
    for lead in leads["candidates"]:
        reference = lead.get("source_reference") or {}
        if (lead.get("publication_status") != "NOT_PUBLISHED"
                or lead.get("identity_resolution_status") != "UNRESOLVED"
                or lead.get("route_ready") is not False
                or any(lead.get(k) is not None for k in ("entity_id", "lat", "lon"))
                or not all(reference.get(k) for k in ("source", "url", "locator", "evidence_status"))
                or not reference["url"].startswith("https://")):
            raise ValueError("Invalid held transport source lead")
    report = inventory_from_candidates([*payload["candidates"], *leads["candidates"]])
    evidence = {
        mode: json.loads((ROOT / path).read_text(encoding="utf-8"))
        for mode, path in STAGED_EVIDENCE_FILES.items()
    }
    return link_staged_evidence(report, evidence)


def learning_batch(report, *, offset=0, limit=100):
    """Prepare bounded review-only observations; no provider calls or writes."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid transport research batch bounds")
    if report.get("policy") != "READ_ONLY_NO_ROUTING_OR_PUBLICATION":
        raise ValueError("Expected a read-only transport inventory")
    sites, tasks = report.get("sites"), report.get("tasks")
    if (not isinstance(sites, list) or not isinstance(tasks, list)
            or report.get("site_count") != len(sites) or report.get("task_count") != len(tasks)
            or offset > len(tasks)):
        raise ValueError("Invalid transport inventory")
    by_id = {}
    for site in sites:
        if not isinstance(site, dict):
            raise ValueError("Invalid transport site")
        cid = site.get("candidate_id")
        if (not isinstance(cid, str) or not cid.strip() or cid in by_id
                or not facility_type_hint(site.get("label"))
                or facility_type_hint(site["label"]) != site.get("facility_type_hint")
                or site.get("status") != "REVIEW_REQUIRED"
                or site.get("publication_policy") != "REVIEW_REQUIRED"
                or site.get("route_ready") is not False
                or any(site.get(k) is not None for k in ("entity_id", "lat", "lon"))):
            raise ValueError("Invalid transport site or review boundary")
        evidence = site.get("staged_evidence_ref")
        if evidence is None and cid.startswith("transport-lead:"):
            raise ValueError("Missing staged transport coordinate review")
        if evidence is not None:
            mode = cid.split(":")[1] if cid.startswith("transport-lead:") and cid.count(":") == 2 else None
            evidence_keys = {"candidate_id", "source_file", "identity_source", "observed_on",
                             "has_address_observation", "review_status", "coordinate_review"}
            if (not isinstance(evidence, dict)
                    or set(evidence) != evidence_keys
                    or evidence["candidate_id"] != cid
                    or mode not in STAGED_EVIDENCE_FILES
                    or evidence["source_file"] != STAGED_EVIDENCE_FILES[mode]
                    or evidence["review_status"] != "REVIEW_REQUIRED"
                    or type(evidence["has_address_observation"]) is not bool
                    or not isinstance(evidence["observed_on"], str) or not evidence["observed_on"].strip()
                    or not isinstance(evidence["identity_source"], dict)
                    or not isinstance(evidence["identity_source"].get("url"), str)
                    or not evidence["identity_source"]["url"].startswith("https://")
                    or not isinstance(evidence["identity_source"].get("locator"), str)
                    or not evidence["identity_source"]["locator"].strip()):
                raise ValueError("Invalid staged evidence reference")
            review = evidence["coordinate_review"]
            if not isinstance(review, dict) or review != _coordinate_review(
                mode, review.get("coordinate_observations"), review.get("source_review_status"),
                review.get("source_review_note"),
            ):
                raise ValueError("Invalid staged coordinate review")
        by_id[cid] = site
    fields = dict(FIELDS)
    keys = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("Invalid transport task")
        cid, field = task.get("candidate_id"), task.get("field")
        site = by_id.get(cid)
        if (site is None or field not in fields or task.get("label") != site["label"]
                or task.get("question") != fields[field]
                or task.get("task_key") != cid + ":" + field or task["task_key"] in keys
                or task.get("status") != "REVIEW_REQUIRED"
                or task.get("publication_policy") != "REVIEW_REQUIRED"
                or not isinstance(task.get("required_evidence"), list)
                or not all(isinstance(e, str) and e.strip() for e in task["required_evidence"])
                or not set(required_evidence_for(site["facility_type_hint"], field)).issubset(task["required_evidence"])):
            raise ValueError("Invalid transport research task")
        keys.add(task["task_key"])
    if len(keys) != len(by_id) * len(FIELDS):
        raise ValueError("Incomplete transport research inventory")
    records = []
    for task in tasks[offset:offset + limit]:
        site = by_id[task["candidate_id"]]
        records.append({
            "entity": site["label"], "place": site["label"], "entity_id": None,
            "candidate_id": "transport-review:" + task["task_key"],
            "candidate_status": "CANDIDATE", "identity_resolution_status": "PENDING_REVIEW",
            "curator_approved_for_publication": False, "publication_policy": "REVIEW_REQUIRED",
            "site_key": site["candidate_id"], "research_field": task["field"],
            "domain": "TRANSPORT_SITE_REVIEW", "question": site["label"] + ": " + task["question"],
            "preferred_sources": ["Đơn vị vận hành cơ sở vận chuyển", "Cơ quan quản lý giao thông"],
            "required_evidence": list(task["required_evidence"]),
            "source_reference": site.get("source_reference"),
            **({"staged_evidence_ref": deepcopy(site["staged_evidence_ref"])}
               if site.get("staged_evidence_ref") is not None else {}),
        })
    end = offset + len(records)
    return {"offset": offset, "count": len(records), "total": len(tasks),
            "next_offset": end if end < len(tasks) else None, "records": records,
            "policy": "REVIEW_ONLY_NO_ACQUISITION"}


if __name__ == "__main__":
    print(json.dumps(registry_transport_inventory(), ensure_ascii=False, indent=2))
