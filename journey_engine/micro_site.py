"""Dated, exact-site references for internal sightseeing; not live routing."""
import re
import unicodedata

# Only reviewed site-specific evidence; no inferred links, distances or opening status.
_SITE_REFERENCES = {
    "đại nội huế": {
        "site": "Đại Nội Huế",
        "references": [
            {"as_of": "2019-09-12", "source": "Trung tâm Bảo tồn Di tích Cố đô Huế",
             "url": "https://tuongtac.hue.gov.vn/phan-anh/gop-y-de-xuat-cho-du-lich-ve-quan-dai-noi-hue-a10014.html",
             "locator": "Kết quả xử lý, ngày xử lý 12/09/2019",
             "entry": ["Ngọ Môn"], "exit": ["Hiển Nhơn"],
             "mentioned_areas": ["Điện Thái Hòa", "Phủ Nội vụ", "Đông Khuyết Đài"]},
            {"as_of": "2020-09-09", "source": "Trung tâm Bảo tồn Di tích Cố đô Huế",
             "url": "https://tuongtac.hue.gov.vn/phan-anh/kien-nghi-ve-phong-bao-ve-va-cho-du-khach-luu-thong-di-ra-tai-cong-ngo-mon-a27132.html",
             "locator": "Kết quả xử lý và cập nhật ngày 09/09/2020",
             "entry": ["Ngọ Môn"], "exit": ["Hòa Bình", "Hiển Nhơn"],
             "mentioned_areas": []},
            {"as_of": "2025-09-21", "source": "Trung tâm Bảo tồn Di tích Cố đô Huế",
             "url": "https://tuongtac.hue.gov.vn/phan-anh/kien-nghi-dat-bien-chi-dan-loi-di-tai-dien-can-chanh-a200344.html",
             "locator": "Kết quả xử lý, ngày xử lý 21/09/2025",
             "entry": [], "exit": [],
             "mentioned_areas": ["Điện Thái Hòa", "Đại Cung Môn"],
             "note": "Phản hồi xác nhận đã đặt biển chỉ dẫn tại sân sau Điện Thái Hòa, trước Đại Cung Môn."}
        ]
    }
}


# Editorial proposals are kept separate from operator statements. The source's
# time budget includes returning to the parking area; it is not a measured
# internal walking duration or a promise that paths are open.
_ROUTE_PROPOSALS = {
    "đại nội huế": [
        {"id": "hue-short-reference", "budget_minutes": [60, 60],
         "stops": ["Ngọ Môn", "Hồ Thái Dịch và sân Đại Triều", "Điện Thái Hòa",
                   "Khu Tử Cấm Thành (Thái Bình Lâu, Duyệt Thị Đường)", "Hiển Nhơn"]},
        {"id": "hue-extended-reference", "budget_minutes": [90, 120],
         "stops": ["Ngọ Môn", "Hồ Thái Dịch và sân Đại Triều", "Điện Thái Hòa",
                   "Thế Miếu", "Cung Diên Thọ",
                   "Khu Tử Cấm Thành (Thái Bình Lâu, Duyệt Thị Đường)", "Hiển Nhơn"]},
    ]
}
_PROPOSAL_SOURCE = {
    "source": "Vietnamdrive",
    "url": "https://www.vietnamdrive.com/vn/kham-pha-dai-noi-hue/",
    "locator": "Hướng dẫn sơ đồ thứ tự các điểm tham quan trong Đại Nội; mục 1 tiếng và 1,5–2 tiếng; mục Thư Viện và Nhà Hát",
    "reviewed_on": "2026-12-09",
    "source_date": "2025-05-04",
    "budget_scope": "SOURCE_PROPOSAL_INCLUDES_RETURN_TO_PARKING",
    "status": "EDITORIAL_REFERENCE_NOT_CONFIRMED",
}


# Keep facility evidence separate from routing, and from current availability.
_AMENITY_REFERENCES = {
    "đại nội huế": [
        {"kind": "PARKING", "label": "Eo Bầu Nam Thắng",
         "text": "Phản hồi của đơn vị quản lý ngày 30/07/2025 nêu đây là nơi giữ xe phục vụ khách tham quan Đại Nội ban ngày.",
         "as_of": "2025-07-30", "source": "Trung tâm Bảo tồn Di tích Cố đô Huế",
         "url": "https://tuongtac.hue.gov.vn/phan-anh/de-nghi-bat-dan-den-chieu-sang-tai-eo-bau-nam-thang-a193072.html",
         "locator": "Kết quả xử lý, ngày xử lý 30/07/2025",
         "status": "DATED_OPERATOR_REFERENCE", "current_availability": None,
         "wheelchair_access": None, "distance_m": None}
    ]
}
_AMENITY_KINDS = (
    ("PARKING", "Bãi xe và điểm đón trả khách"),
    ("TOILET", "Nhà vệ sinh"),
    ("REST", "Chỗ ngồi nghỉ và nơi tránh nắng mưa"),
    ("ACCESSIBILITY", "Lối đi và tiện ích hỗ trợ tiếp cận"),
    ("INTERNAL_TRANSPORT", "Phương tiện hỗ trợ di chuyển nội điểm"),
)


def micro_amenity_review(site):
    """Do not infer facilities from a site type or historical mention."""
    from copy import deepcopy
    key = " ".join(unicodedata.normalize("NFC", str(site or "")).casefold().split())
    references = _AMENITY_REFERENCES.get(key, [])
    return [
        {"kind": kind, "label": label,
         "references": [deepcopy(row) for row in references if row["kind"] == kind],
         "status": "REVIEW_REQUIRED", "current_availability": None,
         "task": "Xác nhận vị trí, điều kiện sử dụng và tình trạng phục vụ với đơn vị quản lý."}
        for kind, label in _AMENITY_KINDS
    ]


def micro_site_reference(site):
    """Return a fresh reference for one explicit site; do not match by substring."""
    from copy import deepcopy
    key = " ".join(unicodedata.normalize("NFC", str(site or "")).casefold().split())
    record = _SITE_REFERENCES.get(key)
    if not record:
        return {"site": site, "status": "INSUFFICIENT_DATA", "references": [],
                "route": None, "distance_m": None, "duration_minutes": None, "route_proposals": [],
                "amenity_review": micro_amenity_review(site)}
    proposals = [{**deepcopy(p), **deepcopy(_PROPOSAL_SOURCE), "distance_m": None,
                  "opening_status": None, "wheelchair_access": None} for p in _ROUTE_PROPOSALS.get(key, [])]
    return {**deepcopy(record), "route_proposals": proposals, "status": "REVIEW_REQUIRED",
            "amenity_review": micro_amenity_review(site),
            "reference_status": "DATED_OPERATOR_STATEMENTS",
            "route": None, "distance_m": None, "duration_minutes": None,
            "opening_status": None, "wheelchair_access": None,
            "checklist": ["Xác nhận cổng vào/ra đang hoạt động.",
                          "Đối chiếu biển chỉ dẫn, công trình đóng cửa và tuyến được phép.",
                          "Xác nhận quãng đi bộ, thời lượng, chỗ nghỉ và nhà vệ sinh.",
                          "Kiểm tra điều kiện tiếp cận với đơn vị quản lý trước khi chốt."]}


# Preparation prompts, not historical claims or verified scripts.
_GUIDE_TOPICS = {
    "đại nội huế": {
        "Ngọ Môn": ["Tên gọi và chức năng", "Kiến trúc", "Nghi lễ gắn với công trình"],
        "Hồ Thái Dịch và sân Đại Triều": ["Bố cục không gian", "Vai trò cảnh quan", "Nghi lễ tại sân"],
        "Điện Thái Hòa": ["Lịch sử xây dựng và tu bổ", "Kiến trúc và trang trí", "Chức năng nghi lễ"],
        "Thế Miếu": ["Chức năng thờ tự", "Lịch sử công trình", "Quy tắc tham quan"],
        "Cung Diên Thọ": ["Chức năng cung điện", "Nhân vật lịch sử liên quan", "Kiến trúc"],
        "Khu Tử Cấm Thành (Thái Bình Lâu, Duyệt Thị Đường)": ["Phân biệt từng công trình", "Chức năng và lịch sử", "Đời sống văn hóa cung đình"],
        "Hiển Nhơn": ["Tên gọi và lịch sử cổng", "Kết nối lối ra theo thông báo hiện hành"],
    }
}


# Individual historical reference facts reviewed against the publisher text.
# They are not published warehouse claims, current access facts or full scripts.
_HUE_HERITAGE_URL = "https://dsvh.gov.vn/di-tich-lich-su-va-kien-truc-nghe-thuat-quan-the-kien-truc-co-do-hue-2944"
_HUE_GATE_URL = "https://visithue.vn/chiem-nguong-bon-cua-vao-hoang-thanh-hue/?pid=MjMzNzJ8Y3NkbGRs0"
_GUIDE_FACTS = {
    "đại nội huế": {
        "Ngọ Môn": [
            ("Ngọ Môn được dựng năm 1833, thời Minh Mạng; lầu Ngũ Phụng phía trên từng phục vụ nghi lễ cung đình.",
             "Cục Di sản văn hóa", _HUE_HERITAGE_URL, "Đoạn Ngọ môn")],
        "Điện Thái Hòa": [
            ("Điện Thái Hòa khởi dựng năm 1805. Khu vực từ Ngọ Môn đến điện gắn với các đại lễ triều Nguyễn, trong đó có lễ đăng quang.",
             "Cục Di sản văn hóa", _HUE_HERITAGE_URL, "Đoạn Điện Thái Hòa và khu vực cử hành đại lễ")],
        "Thế Miếu": [
            ("Thế Miếu thuộc nhóm công trình thờ tự vua chúa nhà Nguyễn trong Đại Nội.",
             "Cục Di sản văn hóa", _HUE_HERITAGE_URL, "Khu vực các miếu thờ")],
        "Cung Diên Thọ": [
            ("Cung Diên Thọ cùng cung Trường Sanh thuộc khu sinh hoạt dành cho Hoàng thái hậu và Thái Hoàng thái hậu.",
             "Cục Di sản văn hóa", _HUE_HERITAGE_URL, "Khu vực ăn ở của Hoàng thái hậu và Thái Hoàng thái hậu")],
        "Khu Tử Cấm Thành (Thái Bình Lâu, Duyệt Thị Đường)": [
            ("Tử Cấm Thành vốn là khu sinh hoạt riêng của nhà vua và hoàng gia. Đây là thông tin chung về khu vực, chưa phải tư liệu riêng của hai công trình.",
             "Cục Di sản văn hóa", _HUE_HERITAGE_URL, "Khu vực Tử Cấm Thành")],
        "Hiển Nhơn": [
            ("Cửa Hiển Nhơn được xây dưới thời Gia Long năm 1805, có trang trí ghép sành được bổ sung vào năm 1833.",
             "Cổng thông tin du lịch Huế", _HUE_GATE_URL, "Đoạn giới thiệu cửa Hiển Nhơn")],
    }
}


def micro_guide_preparation(site, proposal):
    """Keep preparation topics in source order, without generating unsourced facts."""
    key = " ".join(unicodedata.normalize("NFC", str(site or "")).casefold().split())
    topics = _GUIDE_TOPICS.get(key, {})
    facts = _GUIDE_FACTS.get(key, {})
    return [
        {"stop": stop, "topics": list(topics.get(stop, ["Xác minh tên, chức năng và nội dung thuyết minh"])),
         "reference_facts": [
             {"text": value, "source": source, "url": url, "locator": locator,
              "reviewed_on": "2026-12-09", "status": "REVIEWED_HISTORICAL_REFERENCE"}
             for value, source, url, locator in facts.get(stop, [])
         ],
         "status": "RESEARCH_REQUIRED", "script": None, "dwell_minutes": None,
         "walking_minutes": None, "distance_m": None}
        for stop in proposal.get("stops", [])
    ]


def choose_reference_budget(proposals, available_minutes, additional_reserve_minutes=0):
    """Compare published budgets only, not verified travel or visit duration."""
    if available_minutes is None:
        return {"status": "BUDGET_NOT_STATED", "available_minutes": None, "preferred_id": None, "options": []}
    effective_minutes = available_minutes - additional_reserve_minutes
    options = []
    for proposal in proposals:
        low, high = proposal["budget_minutes"]
        fit = ("REFERENCE_RANGE_WITHIN_BUDGET" if high <= effective_minutes else
               "REFERENCE_RANGE_PARTIAL" if low <= effective_minutes else "REFERENCE_EXCEEDS_BUDGET")
        options.append({"id": proposal["id"], "fit": fit})
    fits = [p for p in proposals if p["budget_minutes"][1] <= effective_minutes]
    preferred = max(fits, key=lambda p: p["budget_minutes"][1])["id"] if fits else None
    return {"status": "REVIEW_REQUIRED" if preferred else "NO_FULL_REFERENCE_RANGE",
            "available_minutes": available_minutes, "preferred_id": preferred, "options": options,
            "additional_reserve_minutes": additional_reserve_minutes,
            "reference_budget_minutes": effective_minutes,
            "unallocated_minutes": effective_minutes - max(p["budget_minutes"][1] for p in fits) if fits else None}


_MICRO_SITE_TYPES = frozenset({"LANDMARK", "HISTORIC_SITE", "HERITAGE_SITE", "PAGODA",
                               "COMMUNAL_HOUSE", "TEMPLE", "SHRINE", "CHURCH", "CAVE",
                               "MUSEUM", "ATTRACTION", "TOURIST_SITE"})


def resolve_micro_site(label):
    """Require a single exact recognized site, not a parent city or partial match."""
    from knowledge_recognition import normalize, recognize
    key = normalize(label)
    if key in {"đại nội", "đại nội huế"}:
        return {"name": "Đại Nội Huế", "entity_id": None}
    recognition = recognize(label)
    entities = recognition.get("entities", [])
    if recognition.get("ambiguities") or recognition.get("unresolved_specific") or len(entities) != 1:
        return None
    entity = entities[0]
    spans = recognition.get("mention_spans", [])
    if (entity.get("entity_type") not in _MICRO_SITE_TYPES or not entity.get("is_geographic")
            or not entity.get("entity_id") or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"
            or not any(span.get("entity_id") == entity["entity_id"] and span.get("start") == 0
                       and span.get("end") == len(key.split()) for span in spans)):
        return None
    return {"name": entity["name"], "entity_id": entity["entity_id"]}


def micro_site_answer(query):
    """Recognize explicit single-site internal sightseeing requests."""
    text = " ".join(unicodedata.normalize("NFC", str(query or "")).casefold().split()).rstrip(" .?!")
    # Do not intercept regional routes, historical questions, multi-site queries,
    # or requests to mutate an existing multi-day itinerary.
    match = re.fullmatch(
        r"(?:(?:hãy|vui lòng)\s+)?(?:(?:lập|gợi ý|cho tôi|cho mình|thiết kế)\s+)?"
        r"(?:tuyến đi bộ|lộ trình đi bộ|lịch trình tham quan|tuyến tham quan|lộ trình tham quan)"
        r"\s+(?:bên trong|trong|nội bộ)\s+([^,;!?\n]{1,120}?)"
        r"(?:\s+(?:trong|với)\s+(\d{1,3}(?:[,.]\d{1,2})?)\s*(phút|giờ|tiếng))?"
        r"(?:\s*,?\s+dành thêm\s+(\d{1,3})\s*phút\s+(nghỉ|tập trung đoàn|thuyết minh))?"
        r"(?:\s+(?:như thế nào|thế nào|ra sao))?", text)
    if not match:
        return None
    site = resolve_micro_site(match[1])
    if not site:
        return None
    record = micro_site_reference(site["name"])
    if site["entity_id"]:
        record["entity_id"] = site["entity_id"]
    minutes = None
    if match[2]:
        value = float(match[2].replace(",", "."))
        minutes = value * (1 if match[3] == "phút" else 60)
        if not 0 < minutes <= 1440:
            return None
    reserve = int(match[4]) if match[4] else 0
    if match[4] and (minutes is None or not 0 < reserve <= minutes):
        return None
    budget_review = choose_reference_budget(record["route_proposals"], minutes, reserve)
    if match[5]:
        budget_review["additional_reserve_purpose"] = match[5]
    record["budget_review"] = budget_review
    for proposal in record["route_proposals"]:
        proposal["guide_preparation"] = micro_guide_preparation(record["site"], proposal)
    lines = [f"Tham quan nội điểm {record['site']} — thông tin tham chiếu:",
             "Chưa có tuyến đi bộ hiện hành đã xác minh. Không dùng các công bố cũ để khẳng định cổng đang mở."]
    if not record["route_proposals"]:
        lines.append("Chưa có hồ sơ tuyến tham quan nội điểm đã đối chiếu cho địa danh này. Cần sơ đồ hoặc hướng dẫn của đơn vị quản lý; không dùng tuyến của địa điểm khác thay thế.")
    for row in record["references"]:
        details = []
        if row["entry"]:
            details.append("cổng vào được nêu: " + ", ".join(row["entry"]))
        if row["exit"]:
            details.append("lối ra được nêu: " + ", ".join(row["exit"]))
        if row["mentioned_areas"]:
            details.append("khu vực được nhắc đến: " + ", ".join(row["mentioned_areas"]))
        if row.get("note"):
            details.append(row["note"])
        lines.append(f"• {row['as_of']}: " + "; ".join(details) + ".")
    for proposal in record.get("route_proposals", []):
        low, high = proposal["budget_minutes"]
        budget = str(low) if low == high else f"{low}–{high}"
        lines.append(f"• Tuyến tham khảo ({budget} phút theo Vietnamdrive, gồm thời gian trở lại bãi xe): "
                     + " → ".join(proposal["stops"]) + ".")
    if minutes is not None:
        lines.append(f"Quỹ thời gian bạn nêu: {minutes:g} phút.")
        if reserve:
            lines.append(f"Dành riêng thêm {reserve} phút cho {match[5]} theo yêu cầu; còn {budget_review['reference_budget_minutes']:g} phút để đối chiếu tuyến tham khảo.")
        preferred = budget_review["preferred_id"]
        if preferred:
            selected = next(p for p in record["route_proposals"] if p["id"] == preferred)
            low, high = selected["budget_minutes"]
            label = str(low) if low == high else f"{low}–{high}"
            lines.append(f"Ưu tiên đối chiếu tuyến tham khảo {label} phút; đây chưa phải cam kết hoàn thành trong quỹ thời gian.")
            lines.append(f"Phần thời gian chưa phân bổ khi lấy mức trên của tuyến tham khảo: {budget_review['unallocated_minutes']:g} phút; không phải thời gian nghỉ được bảo đảm.")
        else:
            lines.append("Chưa có tuyến tham khảo nào có toàn bộ khoảng thời gian nằm trong quỹ thời gian đã nêu; cần xác nhận hoặc rút gọn với đơn vị quản lý.")
        lines.append("Cần chừa thời gian thực tế cho nghỉ, tập trung đoàn và thuyết minh; chưa tự phân bổ phút cho từng điểm.")
    if record["route_proposals"]:
        lines.append("Các tuyến trên là đề xuất tham khảo; chưa kiểm chứng lối nối, độ dài đường đi hoặc thời gian thực tế.")
    preferred = budget_review["preferred_id"]
    selected = next((p for p in record["route_proposals"] if p["id"] == preferred), None)
    if selected:
        lines.append("Chủ đề chuẩn bị thuyết minh theo tuyến ưu tiên (cần kiểm chứng tư liệu):")
        for row in selected["guide_preparation"]:
            lines.append("• " + row["stop"] + ": " + "; ".join(row["topics"]) + ".")
            for fact in row["reference_facts"]:
                lines.append("  Tư liệu lịch sử tham khảo: " + fact["text"])
            if not row["reference_facts"]:
                lines.append("  Chưa có tư liệu lịch sử riêng đã đối chiếu.")
        lines.append("Chưa có bài thuyết minh đã duyệt và thời lượng dừng đã xác minh cho từng điểm.")
    lines.append("Tiện ích cần xác nhận trước khi tham quan:")
    for amenity in record["amenity_review"]:
        lines.append("• " + amenity["label"] + ": chưa xác nhận tình trạng hiện hành.")
        for reference in amenity["references"]:
            lines.append("  Tham chiếu có ngày: " + reference["text"])
    lines.append("Trước khi chốt tuyến:")
    lines.extend("• " + item for item in record.get("checklist", ["Xác nhận sơ đồ, cổng vào/ra và các công trình được phép tham quan.", "Xác nhận thời lượng, quãng đi bộ và điều kiện tiếp cận."]))
    lines.append("Chưa đủ dữ liệu để tính quãng đường, thời lượng đi bộ hay khẳng định khả năng tiếp cận.")
    return {"ok": True, "intent": "ROUTE", "answer": "\n".join(lines),
            "query": query, "days": [], "places": [], "data_status": "UNKNOWN",
            "confidence": "LOW", "micro_site": record,
            "predicted_questions": [f"Cần kiểm tra gì trước khi tham quan {record['site']}?"]}
