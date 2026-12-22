"""Offline editorial library and reproducible daily discovery plan.
Only reviewed static site notes can be served. A lead never becomes a claim here.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo


def site_cards():
    # Operator / institution pages consulted on 2026-12-22. No current hours or fares.
    return {
        "Đoan Môn": (
            "Hà Nội",
            "Tại Hoàng thành Thăng Long, quý khách thử đếm các lối đi qua Đoan Môn. Có một cửa giữa và bốn cửa bên. "
            "Cửa giữa nằm trên đường trục nối Cột cờ Hà Nội với điện Kính Thiên. Nhìn lên phía trên cửa, ta còn thấy biển đá mang tên cổng.",
            "https://hoangthanhthanglong.vn/doan-mon/"),
        "Hang Đầu Gỗ": (
            "Quảng Ninh",
            "Hang Đầu Gỗ nằm trên đảo Đầu Gỗ ở vịnh Hạ Long. Điều thú vị là nước mưa có thể tạo nên những khoảng rỗng lớn trong lòng núi. "
            "Nước nhận khí CO₂ từ không khí và đất, len vào các khe rồi hòa tan dần đá vôi qua thời gian.",
            "https://halongbay.com.vn/p/1047-hang-dau-go-kiet-tac-dia-chat-duoc-kien-tao-qua-hang-trieu-nam"),
        "Địa đạo Vịnh Mốc": (
            "Quảng Trị",
            "Dưới vùng đất đỏ ven biển Quảng Trị, người dân Vịnh Mốc từng tổ chức cuộc sống trong lòng đất để tránh bom. "
            "Địa đạo có ba tầng, nối với nhau qua hệ thống đường hầm. Khi nhìn một lối vào, hãy hình dung phía sau đó là cả một ngôi làng.",
            "https://svhttdl.quangtri.gov.vn/chi-tiet/-/view-article/1/1647938258475/1685493350620"),
        "Bảo tàng Chứng tích Chiến tranh": (
            "TP. Hồ Chí Minh",
            "Ở Thành phố Hồ Chí Minh, Bảo tàng Chứng tích Chiến tranh khởi đầu từ một nhà trưng bày năm 1975. "
            "Mời quý khách chọn một hiện vật và đọc kỹ dòng chú thích. Nó từng thuộc về ai, và câu chuyện của người ấy cho ta thấy điều gì về giá trị của hòa bình?",
            "https://baotangchungtichchientranh.vn/vi/gioi-thieu"),
    }


TOPICS = ("di sản và kiến trúc", "lịch sử", "nghề và làng nghề", "ẩm thực",
          "lễ hội và phong tục", "địa lý tự nhiên", "nhân vật", "tiếp cận và an toàn")
START = date(2026, 12, 22)


def discovery_plan(day):
    """Stride 9 permutes the 34 province codes. Each full topic round spans 34 items."""
    from official_source_discovery import seeds
    rows = sorted(seeds().values(), key=lambda r: r["province_code"])
    if not isinstance(day, date) or day < START:
        raise ValueError("A date on or after launch is required")
    first = 4 * (day - START).days
    tasks = []
    for idx in range(first, first + 4):
        scope = rows[(9 * idx) % len(rows)]
        topic = TOPICS[(idx // len(rows)) % len(TOPICS)]
        tasks.append({"scope": scope["scope_entity_id"], "province": scope["province_name"],
                      "topic": topic, "government_directory": scope["url"], "publication_authorized": False})
    return tasks


if __name__ == "__main__":
    import json
    import sys
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    print(json.dumps(discovery_plan(day), ensure_ascii=False, indent=2))
