"""Deterministic HDVIA real-world route QA matrix.

The matrix is intentionally small enough for CI but broad enough to exercise
different Vietnamese tourism route shapes, durations and field conditions.
"""
from __future__ import annotations

ROUTE_SEEDS = [
    ("DN-HOI-HUE", "Đà Nẵng → Hội An → Huế", ["Đà Nẵng","Hội An","Huế"], "di_san"),
    ("DN-HUE", "Đà Nẵng → Huế", ["Đà Nẵng","Lăng Cô","Huế"], "di_san"),
    ("DN-SONTRA", "Đà Nẵng → Sơn Trà", ["Đà Nẵng","Sơn Trà"], "bien_dao"),
    ("DN-BANA", "Đà Nẵng → Bà Nà", ["Đà Nẵng","Bà Nà Hills"], "nui_rung"),
    ("HOI-MYSON", "Hội An → Mỹ Sơn", ["Hội An","Mỹ Sơn"], "di_san"),
    ("HUE-QB", "Huế → Quảng Bình", ["Huế","Phong Nha"], "di_san"),
    ("HUE-HANOI", "Huế → Hà Nội", ["Huế","Hà Nội"], "xuyen_vung"),
    ("HANOI-NB", "Hà Nội → Ninh Bình", ["Hà Nội","Ninh Bình","Tràng An"], "di_san"),
    ("HANOI-HALONG", "Hà Nội → Hạ Long", ["Hà Nội","Hạ Long"], "bien_dao"),
    ("HANOI-SAPA", "Hà Nội → Sa Pa", ["Hà Nội","Sa Pa"], "nui_rung"),
    ("HANOI-HAIPHONG", "Hà Nội → Hải Phòng", ["Hà Nội","Hải Phòng"], "ven_bien"),
    ("HANOI-DIENBIEN", "Hà Nội → Điện Biên", ["Hà Nội","Điện Biên"], "bien_gioi"),
    ("SG-MEKONG", "TP.HCM → Mỹ Tho → Cần Thơ", ["TP.HCM","Mỹ Tho","Cần Thơ"], "song_nuoc"),
    ("SG-CUCHI", "TP.HCM → Củ Chi", ["TP.HCM","Củ Chi"], "lich_su"),
    ("SG-VUNGTAU", "TP.HCM → Vũng Tàu", ["TP.HCM","Vũng Tàu"], "bien_dao"),
    ("DALAT", "Đà Lạt → Langbiang", ["Đà Lạt","Langbiang"], "cao_nguyen"),
    ("DALAT-NHA", "Đà Lạt → Nha Trang", ["Đà Lạt","Nha Trang"], "lien_vung"),
    ("NHA-PHANYET", "Nha Trang → Phan Thiết", ["Nha Trang","Phan Thiết"], "ven_bien"),
    ("KONTUM-PLEIKU", "Kon Tum → Pleiku", ["Kon Tum","Pleiku"], "cao_nguyen"),
    ("BUONMATHUOT", "Buôn Ma Thuột → hồ Lắk", ["Buôn Ma Thuột","hồ Lắk"], "cao_nguyen"),
    ("QUYNHON-PHUYEN", "Quy Nhơn → Phú Yên", ["Quy Nhơn","Tuy Hòa"], "ven_bien"),
    ("QUANGNGAI-LYSON", "Quảng Ngãi → Lý Sơn", ["Quảng Ngãi","Lý Sơn"], "hai_dao"),
    ("PHUQUOC", "Phú Quốc", ["Phú Quốc","Hòn Thơm"], "hai_dao"),
    ("CONDAO", "Côn Đảo", ["Côn Đảo"], "hai_dao"),
    ("HAIPHONG-CATBA", "Hải Phòng → Cát Bà", ["Hải Phòng","Cát Bà"], "hai_dao"),
    ("HAUGIANG-CAN", "Cần Thơ → Hậu Giang", ["Cần Thơ","Hậu Giang"], "song_nuoc"),
    ("CHAU-DOC", "Châu Đốc → Hà Tiên", ["Châu Đốc","Hà Tiên"], "bien_gioi"),
    ("HANOI-HUE-SG", "Hà Nội → Huế → TP.HCM", ["Hà Nội","Huế","TP.HCM"], "xuyen_viet"),
    ("XUYENVIET", "Hà Nội → Cà Mau", ["Hà Nội","Ninh Bình","Huế","Đà Nẵng","TP.HCM","Cà Mau"], "xuyen_viet"),
    ("DN-HANOI", "Đà Nẵng → Hà Nội", ["Đà Nẵng","Hà Nội"], "xuyen_viet"),
]

CONDITIONS = [
    ("normal", "Ngày thường, thời tiết ổn định"),
    ("rain", "Có mưa"),
    ("peak", "Cao điểm/đông khách"),
    ("changed_plan", "Thay đổi kế hoạch"),
]

def build_real_world_route_matrix() -> list[dict]:
    rows = []
    for route_id, name, places, route_type in ROUTE_SEEDS:
        for condition_id, condition in CONDITIONS:
            rows.append({
                "route_id": f"{route_id}-{condition_id}",
                "name": name,
                "places": list(places),
                "route_type": route_type,
                "condition": condition_id,
                "condition_note": condition,
                "days": max(1, min(7, len(places) + (1 if condition_id == "changed_plan" else 0))),
                "checks": [
                    "day_place_coverage",
                    "route_order",
                    "weather_7_day",
                    "weather_impact",
                    "plan_b",
                    "quality_score",
                ],
            })
    return rows
