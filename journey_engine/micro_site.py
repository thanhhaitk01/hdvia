"""Dated, exact-site references for internal sightseeing; not live routing."""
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


def micro_site_reference(site):
    """Return a fresh reference for one explicit site; do not match by substring."""
    from copy import deepcopy
    key = " ".join(unicodedata.normalize("NFC", str(site or "")).casefold().split())
    record = _SITE_REFERENCES.get(key)
    if not record:
        return {"site": site, "status": "INSUFFICIENT_DATA", "references": [],
                "route": None, "distance_m": None, "duration_minutes": None}
    return {**deepcopy(record), "status": "REVIEW_REQUIRED",
            "reference_status": "DATED_OPERATOR_STATEMENTS",
            "route": None, "distance_m": None, "duration_minutes": None,
            "opening_status": None, "wheelchair_access": None,
            "checklist": ["Xác nhận cổng vào/ra đang hoạt động.",
                          "Đối chiếu biển chỉ dẫn, công trình đóng cửa và tuyến được phép.",
                          "Xác nhận quãng đi bộ, thời lượng, chỗ nghỉ và nhà vệ sinh.",
                          "Kiểm tra điều kiện tiếp cận với đơn vị quản lý trước khi chốt."]}
