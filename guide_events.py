"""Suggestions for guides. Never certify safety, availability, reservations or prices."""
import re


def protocol(q):
    if re.search(r"\b(?:cấp cứu|công an|bị thương|mất tích|ngất|cướp|cháy|thuốc|dị ứng|bất tỉnh|sơ cứu|cướp giật|lạc đoàn|kiện|bồi thường bao nhiêu)\b", q):
        return
    if (re.search(r"\b(?:khách sạn|lễ tân|resort|cơ sở lưu trú)\b", q)
            and re.search(r"\b(?:thiếu|hết|không (?:có|đủ|còn)|giao thiếu|đặt trùng|quá số)\b.{0,25}\bphòng\b|\boverbook(?:ed|ing)?\b", q)
            and re.search(r"\b(?:xử lý|cần làm|làm sao|làm gì|giải quyết|thứ tự|ra sao|thế nào)\b", q)):
        return "LODGING_SHORTFALL", (
            "1. Mời đoàn nghỉ ở sảnh, bố trí người trông hành lý. Đối chiếu mã xác nhận, ngày ở, loại và số phòng với lễ tân. Nhận trước các phòng đúng thỏa thuận nếu thuận tiện.\n"
            "2. Nhờ quản lý trực xác nhận phần thiếu và thời hạn giải quyết. Báo điều hành cùng lúc để tìm phòng tương đương gần đó và phương tiện đưa đón.\n"
            "3. Chốt nơi ở, chi phí và bên thanh toán bằng văn bản trước khi chuyển khách. Thông báo riêng cho người bị ảnh hưởng và hẹn giờ cập nhật. Không tự ý ghép phòng hoặc hứa bồi thường."
        )
    if (re.search(r"\b(?:chùa|đền|miếu|nhà thờ|nơi thờ tự)\b", q)
            and re.search(r"\b(?:hành lễ|cầu nguyện|làm lễ|tụng kinh|ứng xử|phép lịch sự|giữ trật tự)\b", q)
            and re.search(r"\b(?:nhắc|lưu ý|ứng xử|làm gì|cư xử|hướng dẫn khách|nói gì)\b", q)
            and not re.search(r"\b(?:giá|giờ|vé|phạt|luật|nguồn gốc|lịch sử|tiếng anh|tiếng pháp)\b", q)):
        return "ETIQUETTE", (
            "Mời đoàn dừng ngoài khu hành lễ để nghe thuyết minh. Tắt loa, chọn chỗ đứng không chắn lối và làm theo hướng dẫn tại điểm.\n\n"
            "Có thể nhắc khách “Mời anh chị để điện thoại ở chế độ im lặng, nói khẽ và nhường lối cho người đang hành lễ. Xin chỉ chụp ảnh ở nơi được phép và tránh chụp người đang làm lễ khi chưa được đồng ý.”"
        )


def adjust_day(q, day):
    """Advice only for a single, previously resolved day. No mutation or forecast."""
    if re.search(r"\b(?:cấp cứu|bị thương|ngã|khẩn cấp|hiện đang|mắc kẹt|cảnh báo|đang ở trên|tàu đang|dự báo|giá vé|đóng cửa|đặt vé|nguy hiểm)\b", q):
        return
    sites = [p for p in day.get("places", []) if isinstance(p, str)]
    if not sites:
        return
    title = f"Ngày {day['day']} · {' → '.join(sites[:4])}"
    if (re.search(r"\b(?:đi bộ ít|ít đi bộ|hạn chế đi bộ|khó đi|không đi bộ|xe lăn|đi chậm|cầu thang|leo bậc|ít bậc|không leo|khó leo)\b", q)
            and re.search(r"\b(?:điều chỉnh|chỉnh|sắp xếp|nhẹ hơn|giảm|bớt|lên lại|thay đổi|gợi ý|phù hợp|tư vấn)\b", q)
            and not re.search(r"\b(?:thêm|xóa|bỏ|chuyển|mưa|bão|biển động)\b", q)):
        candidates = [p.get("name") for p in day.get("proposed_visits", []) if isinstance(p,dict) and p.get("name")]
        scope = f"Với {candidates[0]}, " if candidates else "Ở điểm chính, "
        return (title + "\nĐề xuất giảm đi bộ, vẫn giữ lịch gốc. " + scope +
                "hỏi trước nơi xe có thể trả khách, lối không bậc và vị trí có ghế nghỉ. Chỉ chọn một đoạn ngắn trên nền bằng khi đã kiểm tra được lối đi.\n\n"
                "Nếu phải leo thang, chuyển phần kể chuyện xuống điểm nghỉ dễ tiếp cận. Thống nhất với khách và điều hành về người hỗ trợ, điểm hẹn và giờ đón trước khi tách nhóm.")
    if (re.search(r"\b(?:biển động|sóng lớn|cấm biển|tàu (?:ngừng|không) chạy|dừng tàu|không ra đảo)\b", q)
            and re.search(r"\b(?:nếu|giả sử|lỡ|phòng khi|dự phòng)\b", q)
            and re.search(r"\b(?:thay|đổi|làm gì|làm sao|phương án|dự phòng|thì sao)\b",q)):
        option = "Tổ chức buổi kể chuyện về nghề biển tại nơi lưu trú và mời khách nhận biết các dụng cụ đi biển qua ảnh."
        if "Nha Trang" in sites:
            option = ("Có thể chuyển sang phần trưng bày trong nhà của Viện Hải dương học Nha Trang. "
                      "Mời khách chọn một mẫu vật biển rồi giải thích môi trường sống của loài đó.")
        return (title + "\nNếu biển động, tạm dừng phương án ra biển và liên hệ đơn vị vận hành cùng cơ quan chức năng tại địa phương. " + option +
                "\n\nChỉ đi khi đường đến an toàn và nơi đón khách xác nhận còn hoạt động. Nếu chưa đủ điều kiện, giữ đoàn tại nơi trú an toàn. Đây là phương án dự phòng, chưa có xác nhận về thời tiết hay thay đổi lịch.")
