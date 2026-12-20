"""Read-only batch research planning for micro-site data; never publishes facts."""
import json

from journey_engine.micro_site import resolve_micro_site, _MICRO_SITE_TYPES

REVIEW_FIELDS = (
    ("SITE_COMPONENTS", "Danh mục công trình thành phần và định danh"),
    ("ACCESS_POINTS", "Cổng vào/ra, điều kiện hoạt động hiện hành"),
    ("ROUTE_ORDER", "Sơ đồ và thứ tự tham quan được phép"),
    ("WALKING_DISTANCE", "Quãng đường thực tế và phương pháp đo"),
    ("TIME_BUDGET", "Thời lượng tham quan, di chuyển và dừng"),
    ("AMENITIES", "Nhà vệ sinh, chỗ nghỉ, bãi xe và phương tiện hỗ trợ"),
    ("ACCESSIBILITY", "Điều kiện tiếp cận của từng tuyến và công trình"),
    ("GUIDE_FACTS", "Tư liệu thuyết minh đúng công trình"),
)


def build_review_queue(labels):
    """Plan research by recognized identity. A name reference is not verified evidence."""
    sites = {}
    unresolved = []
    for label in labels:
        if not isinstance(label, str) or not label.strip():
            continue
        site = resolve_micro_site(label)
        if not site:
            if label not in unresolved:
                unresolved.append(label)
            continue
        # The existing explicit Hue alias has no shared registry ID; keep a
        # separate local scope instead of inventing a warehouse identity.
        key = site["entity_id"] or "micro-site:local:dai-noi-hue"
        sites.setdefault(key, site)
    tasks = [
        {"task_key": key + ":" + field, "site_key": key, "entity_id": site["entity_id"],
         "site": site["name"], "field": field, "question": question,
         "status": "REVIEW_REQUIRED", "publication_policy": "REVIEW_REQUIRED",
         "preferred_sources": ["Đơn vị quản lý điểm tham quan", "Cơ quan quản lý du lịch hoặc di sản"],
         "required_evidence": ["Đúng định danh và phạm vi", "URL nguồn và vị trí nội dung",
                               "Ngày công bố hoặc ngày kiểm tra", "Phạm vi và giới hạn dữ liệu"]}
        for key, site in sorted(sites.items()) for field, question in REVIEW_FIELDS
    ]
    return {"site_count": len(sites), "task_count": len(tasks),
            "unresolved_labels": unresolved, "tasks": tasks,
            "policy": "READ_ONLY_RESEARCH_PLAN_NO_AUTOMATIC_PUBLICATION"}


def registry_review_queue():
    """Generate a bounded catalog-derived research plan without network or writes."""
    from knowledge_recognition import build_index
    index, _ = build_index()
    labels = {"Đại Nội Huế"}
    for rows in index[False].values():
        for row in rows.values():
            if row.get("entity_type") in _MICRO_SITE_TYPES and row.get("is_geographic"):
                if row.get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION" and row.get("name"):
                    labels.add(row["name"])
    return build_review_queue(sorted(labels))


def learning_batch(report, *, offset=0, limit=100):
    """Translate a research plan into held observations, without executing research.

    Use an explicit offset so the same first batch need not be retried forever.
    This adapter has no scheduler, provider calls, or publication side effects.
    """
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid micro-site research batch bounds")
    if report.get("policy") != "READ_ONLY_RESEARCH_PLAN_NO_AUTOMATIC_PUBLICATION":
        raise ValueError("Expected a read-only micro-site research plan")
    tasks = report.get("tasks")
    if not isinstance(tasks, list) or report.get("task_count") != len(tasks) or offset > len(tasks):
        raise ValueError("Invalid micro-site research plan")
    fields = dict(REVIEW_FIELDS)
    keys = set()
    for task in tasks:
        if (not isinstance(task, dict) or not task.get("site_key") or not task.get("site")
                or task.get("field") not in fields
                or task.get("question") != fields.get(task.get("field"))
                or task.get("task_key") != task["site_key"] + ":" + task["field"]
                or task.get("task_key") in keys
                or task.get("status") != "REVIEW_REQUIRED"
                or task.get("publication_policy") != "REVIEW_REQUIRED"
                or not task.get("required_evidence") or not task.get("preferred_sources")
                or (task.get("entity_id") is not None and task["entity_id"] != task["site_key"])
                or (task.get("entity_id") is None and task["site_key"] != "micro-site:local:dai-noi-hue")):
            raise ValueError("Invalid micro-site research task")
        keys.add(task["task_key"])
    records = []
    for task in tasks[offset:offset + limit]:
        records.append({
            "entity": task["site"], "place": task["site"], "entity_id": task.get("entity_id"),
            "candidate_id": task["task_key"], "candidate_status": "CANDIDATE",
            "identity_resolution_status": "PENDING_REVIEW",
            "curator_approved_for_publication": False, "publication_policy": "REVIEW_REQUIRED",
            "domain": "MICRO_SITE_REVIEW", "question": task["site"] + ": " + task["question"],
            "research_field": task["field"], "site_key": task["site_key"],
            "preferred_sources": list(task["preferred_sources"]),
            "required_evidence": list(task["required_evidence"]),
        })
    end = offset + len(records)
    return {"offset": offset, "count": len(records), "total": len(tasks),
            "next_offset": end if end < len(tasks) else None,
            "records": records, "policy": "REVIEW_ONLY_NO_ACQUISITION"}


if __name__ == "__main__":
    print(json.dumps(registry_review_queue(), ensure_ascii=False, indent=2))
