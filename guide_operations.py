"""Short, advisory field procedures. No live checks, booking or schedule mutation."""
import re
import unicodedata

_WATER = "https://cangvuduongthuynoidiakv4.gov.vn/index.aspx?id=1662&page=detail"
_ROAD = "https://congan.phutho.gov.vn/article/Canh-giac-nguy-co-sat-lo-tren-cac-tuyen-duong-qua-31383-58"
_PORT = "https://moc.gov.vn/vn/tin-tuc/1184/86960/da-nang-siet-chat-an-toan-duong-thuy-noi-dia.aspx"
_EMERGENCY = re.compile(
    r"\b(?:ngất|cấp cứu|chìm|đuối nước|bất tỉnh|chảy máu|mất tích|bị thương|rơi xuống|"
    r"mắc kẹt|vùi lấp|khó thở|phản vệ|đau ngực|cứu hộ|tai nạn|lật thuyền|rơi khỏi)\b"
)
_ARRIVE = re.compile(
    r"\b(?:có mặt|đến|tới|tập trung|giờ hẹn|giờ đến|phải vào)\b"
    r"[^\d.,?!;]{0,45}?(?<![\w:/.-])([01]?\d|2[0-3])"
    r"(?::([0-5]\d)|\s*(?:giờ|h)(?:\s*([0-5]?\d)(?:\s*phút)?)?)"
    r"(?:\s*(sáng|chiều|tối|trưa))?(?![\w:/-])"
)
_DURATION = re.compile(r"(?<![\w:.,/-])(?:(\d{1,2})\s*(?:giờ|h)\s*)?(\d{1,3})\s*(?:phút|ph)\b|"
                       r"(?<![\w:.,/-])(\d{1,2})\s*(?:giờ|h)\b")


def _departure(q):
    if not re.search(r"\b(?:khởi hành|xuất phát|xe (?:đi|chạy|lăn bánh)|rời|đi lúc|đi từ mấy giờ)\b", q):
        return
    if re.search(r"\b(?:hoặc|hơn|khoảng|chưa biết|đã gồm|bao gồm|đã tính|không|kém|rưỡi|trước|sau|"
                 r"cất cánh|hạ cánh|giờ bay|chuyến bay|giờ tàu|lịch trình|thay đổi|đổi giờ|tắc đường|"
                 r"soạn|nhắn|viết|tiếng anh|[ap]\.?m)\b", q.replace("sớm hơn", "sớm")):
        return
    arrival = list(_ARRIVE.finditer(q))
    if len(arrival) != 1:
        return
    mark = arrival[0]
    hour, minute, period = int(mark[1]), int(mark[2] or mark[3] or 0), mark[4]
    if (period == "sáng" and hour >= 12) or (period in {"chiều", "tối", "trưa"} and hour == 0):
        return
    if period in {"chiều", "tối", "trưa"} and hour < 12:
        hour += 12
    other = q[:mark.start()] + " ; " + q[mark.end():]
    if re.search(r"\d|\b(?:nửa tiếng|một giờ|một tiếng|đi sớm)\b", _DURATION.sub("", other)):
        return
    amounts = {}
    previous = 0
    for match in _DURATION.finditer(other):
        prefix = re.split(r"[,.;!?]", other[previous:match.start()])[-1].strip()
        previous = match.end()
        if re.search(r"\b(?:dư|dự phòng|dự trù|đệm|trừ hao|phòng hờ|dành thêm|chừa thêm|sớm hơn)(?: thêm| là)?$", prefix):
            kind = "buffer"
        elif re.search(r"\b(?:mất|đi|đi đường|chạy xe|xe chạy|di chuyển|hết|cần)(?: là| hết| thêm)?$", prefix):
            kind = "travel"
        else:
            return
        mins = int(match[2] or 0)
        amount = int(match[1] or match[3] or 0) * 60 + mins
        if kind in amounts or not 0 < amount < 1440 or match[1] and mins >= 60:
            return
        amounts[kind] = amount
    travel, buffer = amounts.get("travel"), amounts.get("buffer", 0)
    if not buffer and re.search(r"\b(?:dư|dự phòng|dự trù|đệm|trừ hao|phòng hờ|dành thêm|chừa thêm|sớm hơn)\b", other):
        return
    if not travel or travel + buffer >= 1440:
        return
    start = hour * 60 + minute - travel - buffer
    departure = f"{start % 1440 // 60:02d}:{start % 60:02d}" + (" ngày hôm trước" if start < 0 else "")
    extra = f" − {buffer} phút dự phòng" if buffer else ""
    return (f"Nên cho xe khởi hành lúc {departure}. "
            f"Giờ cần có mặt {hour:02d}:{minute:02d} − {travel} phút di chuyển{extra} = {departure}.")


def _reply(code, text, source=None):
    links = [source] if source else []
    return dict(ok=True, intent="SERVICE", field_task=code, data_status="REFERENCE",
                answer=text, subjects=[], places=[], days=[], predicted_questions=[],
                sources=links, guide_sources=links, guide_choices=[])


def field_answer(message):
    """Answer unambiguous independent field questions, including mid-tour."""
    if not isinstance(message, str) or not 0 < len(message) <= 380:
        return
    q = " ".join(unicodedata.normalize("NFC", message).casefold().split())
    if _EMERGENCY.search(q):
        return
    if "áo phao" in q and re.search(r"\b(?:thiếu|không (?:có|đủ)|chưa (?:có|đủ)|hết|không vừa|bị hỏng)\b", q):
        return _reply("LIFE_JACKET_SUPPLY",
                      "Không cho đoàn xuống thuyền hoặc khởi hành khi chưa đủ áo phao, dù chặng đi ngắn. "
                      "Giữ đoàn ở vị trí an toàn trên bờ, điểm danh và yêu cầu đơn vị vận hành bổ sung áo vừa cỡ cho từng người. "
                      "Kiểm tra mọi người đã mặc và cài khóa đúng cách, đặc biệt là trẻ em.\n\n"
                      "Nếu chưa đáp ứng được, báo điều hành đổi phương tiện hoặc hoãn chuyến. "
                      "Nếu đã ở trên nước, báo ngay thuyền trưởng và làm theo hướng dẫn an toàn của thuyền viên.", _WATER)
    if (re.search(r"\b(?:sạt(?: lở)?|lở đất|đá rơi|đất đá tràn|sụt lún|đá lăn)\b", q)
            and re.search(r"\b(?:đèo|đường|xe|tuyến|tài xế)\b", q)
            and re.search(r"\b(?:tin|nghe|báo|đang|qua được|tiếp tục|có nên|làm gì|xử lý|an toàn|thật không)\b", q)):
        return _reply("ROAD_CHECK",
                      "Chưa thể xác nhận đoạn đường có bị sạt lở hay không. Không cho xe đi vào đoạn nghi nguy hiểm. "
                      "Đề nghị tài xế chờ ở điểm đỗ an toàn, tránh chân dốc, taluy và vị trí có đá rơi.\n\n"
                      "Nhờ điều hành xác minh đúng đoạn đường, chiều đi và thời điểm với cảnh sát giao thông hoặc đơn vị quản lý đường. "
                      "Chỉ tiếp tục khi được xác nhận an toàn và được phép đi. Nếu chưa rõ, hoãn hoặc chọn tuyến thay thế đã kiểm tra rồi báo đoàn.", _ROAD)
    if (re.search(r"\b(?:để quên|bỏ quên|thất lạc|đánh rơi|làm rơi|làm mất|mất|quên)\b", q)
            and re.search(r"\b(?:ví|bóp|túi|va li|vali|ba lô|balo|hành lý|điện thoại|đồ đạc|đồ|máy ảnh|máy tính)\b", q)
            and not re.search(r"\b(?:hộ chiếu|giấy tờ|căn cước|cướp|trộm|giật|lạc đoàn|lạc khách)\b", q)):
        if re.search(r"\b(?:trên xe|trong xe|ghế xe|cốp xe|xe đã rời|taxi|xe khách|xe đưa đón|xe du lịch)\b", q):
            first = ("Liên hệ ngay điều hành xe hoặc tài xế. Nhờ tài xế khi đã đỗ an toàn kiểm tra đúng hàng ghế khách ngồi, "
                     "gầm ghế, ngăn hành lý và cốp xe. Cung cấp giờ, điểm xuống xe và biển số nếu biết.")
        elif re.search(r"\b(?:khách sạn|nhà hàng|nhà nghỉ|resort|quầy lễ tân)\b", q):
            first = ("Gọi ngay lễ tân hoặc quản lý nơi khách vừa rời đi. Nêu vị trí, thời điểm khách ở đó "
                     "và nhờ kiểm tra khu vực cùng bộ phận giữ đồ thất lạc.")
        else:
            return
        return _reply("LOST_PROPERTY", first + "\n\n"
                      "Hỏi riêng khách đặc điểm nhận dạng món đồ. Không đăng thông tin cá nhân lên nhóm. "
                      "Nếu tìm thấy, nhờ người giữ bảo quản, xác minh đúng chủ và ghi nhận người giao, người nhận, thời gian bàn giao. "
                      "Nếu chưa thấy, báo điều hành và hẹn thời điểm cập nhật cho khách.")
    boat = re.search(r"\b(?:ca nô|cano|canô|thuyền|xuồng|ghe|tàu cao tốc|tàu du lịch|tàu ra đảo|phà)\b", q)
    marine_route = (re.search(r"\btàu\b", q) and re.search(r"\b(?:đảo|biển|cảng|bến tàu|cảng vụ|tàu thủy|tàu thuỷ)\b", q)
                    and not re.search(r"\b(?:tàu hỏa|tàu hoả|đường sắt|ga tàu|tàu điện)\b", q))
    if ((boat or marine_route)
            and not re.search(r"\b(?:nếu|giả sử|lỡ|phòng khi|dự phòng)\b", q)
            and re.search(r"\b(?:xuất bến|rời bến|được (?:phép )?(?:chạy|đi)|có chạy|còn chạy|có hoạt động|cấm biển|ngừng chạy|cấm chạy|được ra khơi|"
                          r"chốt (?:vé|lịch|chuyến|tàu)|hỏi lịch|lịch (?:tàu|phà|chạy|khởi hành)|mấy giờ|xác nhận chuyến)\b", q)):
        return _reply("SAILING_CHECK",
                      "Chưa nên chốt chuyến. Mình chưa xác minh được lịch chạy và quyền xuất bến. Hãy gọi bến hoặc cảng vụ phụ trách tuyến và đơn vị vận chuyển, "
                      "nêu rõ bến đi, điểm đến, ngày và giờ dự kiến. Hỏi chuyến đã được phép rời bến chưa và có thông báo tạm dừng do thời tiết không.\n\n"
                      "Kiểm tra lại ngay trước khi đưa đoàn xuống tàu. Nếu chưa có xác nhận, giữ đoàn trên bờ và báo điều hành chuẩn bị phương án khác.", _PORT)
    if "cáp treo" in q and re.search(r"\b(?:mấy giờ|giờ nào|giờ mở|mở cửa|đóng cửa|chuyến cuối|có chạy|còn chạy|lịch chạy|lịch vận hành)\b", q):
        operator, url = "đơn vị vận hành", None
        if re.search(r"\b(?:fansipan|phan xi păng|phan xi păn)\b", q):
            operator, url = "Sun World Fansipan Legend", "https://sunworld.vn/vi/fansipan"
        elif "bà nà" in q:
            operator, url = "Sun World Ba Na Hills", "https://sunworld.vn/banahills"
        return _reply("SERVICE_CHECK",
                      f"Mình chưa xác minh được giờ hoạt động của tuyến cáp treo vào ngày bạn hỏi. "
                      f"Hãy xem thông báo mới nhất của {operator} hoặc gọi trực tiếp nhà ga. "
                      "Hỏi riêng giờ ngừng bán vé, chuyến lên cuối và chuyến xuống cuối, rồi xác nhận lại trước khi đưa đoàn đi.", url)
    if (re.search(r"\b(?:ăn chay|thuần chay|suất chay|kiêng thịt|kiêng (?:thịt )?heo|không ăn thịt|kiêng (?:thịt )?lợn)\b", q)
            and re.search(r"\b(?:nhà hàng|nhà bếp|suất ăn|bữa ăn|thực đơn|hợp đồng|đặt cơm)\b", q)
            and re.search(r"\b(?:làm gì|làm sao|xử lý|giải quyết|mới biết|báo muộn|phát sinh|đổi suất)\b", q)):
        return _reply("SPECIAL_MEAL",
                      "Hỏi riêng từng khách ngay để xác nhận số suất và món cần tránh. Nếu ăn chay, hỏi có dùng trứng, sữa hay không và có dị ứng gì không.\n\n"
                      "Nhờ quản lý nhà hàng kiểm tra với bếp xem có thể đổi suất thường sang món phù hợp không. "
                      "Xác nhận cả nước dùng, nước mắm, mỡ động vật và dụng cụ chế biến riêng nếu cần. "
                      "Hỏi thời gian chờ và phụ phí, báo điều hành và thống nhất với khách trước khi đặt.\n\n"
                      "Nếu bếp không bảo đảm, tìm nguồn suất thay thế đã xác nhận thành phần. Đánh dấu và giao đúng người.")
    if (departure := _departure(q)):
        return _reply("DEPARTURE_TIME", departure)
