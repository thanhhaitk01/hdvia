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


if __name__ == "__main__":
    print(json.dumps(registry_review_queue(), ensure_ascii=False, indent=2))
