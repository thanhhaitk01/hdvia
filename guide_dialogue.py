"""Conservative follow-ups over an authorized itinerary, without storing a transcript."""
import re
import unicodedata


def compact(text):
    return " ".join(unicodedata.normalize("NFC", text).lower().split()).strip(" .!?")


_COUNT = re.compile(r"\b([1-9]\d{0,3})\s+(?:khách|người|thành viên|cô chú|cụ)(?:\s+(lớn tuổi|cao tuổi|cao niên|già))?\b")
_COACH = re.compile(r"\b(?:xe(?: du lịch| khách| ô tô)?|ô tô)\s+([1-9]\d?)\s+chỗ\b")
_PACE = re.compile(r"\b(?:đi không xa được|không đi bộ (?:xa|nhiều)|hạn chế đi bộ|ít đi bộ|đi bộ ít|cần nghỉ nhiều|đi chậm)\b")


def party_update(message):
    """Accept a short declarative update only. Keep questions in specialist routes."""
    if len(message) > 220 or "?" in message:
        return None
    q = compact(message)
    if re.search(r"\b(?:nếu|giả sử|hoặc|dự kiến|khoảng|không có|từ|đến|ngoài ra|thêm|bớt|trừ|mỗi xe|ít nhất|tối đa)\b", q):
        return None
    parts = {}
    # Slots and subgroups must not be summed as independent passenger counts.
    for count in _COUNT.finditer(q):
        key = "older" if count[2] else "guests"
        if key in parts:
            return None
        parts[key] = int(count[1])
    coaches = _COACH.findall(q)
    if len(coaches) == 1:
        parts["seats"] = int(coaches[0])
    if _PACE.search(q):
        parts["short_walk"] = True
    if not parts:
        return None
    residue = _PACE.sub(" ", _COACH.sub(" ", _COUNT.sub(" ", q)))
    residue = re.sub(r"\b(?:đoàn(?: mình| tôi| em| này)?|của tôi|mình|tôi|có|đi|gồm|chở|trong đó|tổng cộng|dùng|và|là|nhé|nha|cho đoàn|cả đoàn|đổi sang|sửa lại|tổng số|đi bằng)\b", "", residue)
    return parts if not residue.strip(" ,.;:!–-") else None


def party_answer(profile, journey):
    total, seats, older = (profile.get(k) for k in ("guests", "seats", "older"))
    if older and total and older > total:
        return None, f"Bạn nêu {older} khách lớn tuổi nhưng tổng đoàn là {total} khách. Mình nên dùng số nào cho tổng đoàn?"
    facts = []
    if total:
        facts.append(f"{total} khách")
    if seats:
        facts.append(f"xe {seats} chỗ")
    if older:
        facts.append(f"{older} khách lớn tuổi")
    lines = ["Mình sẽ tính theo đoàn " + ", ".join(facts) + "." if facts else "Mình sẽ ưu tiên quãng đi bộ ngắn."]
    if total and seats:
        spare = seats - total
        if spare < 0:
            lines.append(f"Chỉ tính khách đã thiếu ít nhất {-spare} chỗ. Cần bố trí xe lớn hơn hoặc thêm xe trước khi chốt.")
        else:
            lines.append(f"Số chỗ danh nghĩa chênh {spare} so với số khách. Hỏi nhà xe số ghế thực dùng được sau khi tính cả lái xe, hướng dẫn viên và người đi cùng.")
    days = journey.get("days") or []
    if older or profile.get("short_walk"):
        if profile.get("short_walk"):
            lines.append("Chia quãng đi bộ thành đoạn ngắn, hẹn chỗ nghỉ có ghế và bố trí người hỗ trợ nhóm đi chậm.")
        else:
            lines.append("Hỏi khách về quãng đi bộ phù hợp và nhu cầu nghỉ trước khi chia nhóm. Giữ một điểm hẹn chung cho cả đoàn.")
    for day in days:
        places = [name for name in day.get("places", []) if isinstance(name, str)]
        if len(places) > 1 and (seats or older or profile.get("short_walk")):
            lines.append(f"Ngày {day['day']} ({' → '.join(places[:4])}), xác nhận điểm đón trả hợp lệ và quãng đi bộ từ bãi xe. Nếu xe không vào được, chốt phương án trung chuyển với điều hành.")
            break
    if not total:
        lines.append("Đoàn có tổng cộng bao nhiêu khách?")
    elif not seats:
        lines.append("Đoàn di chuyển bằng phương tiện nào?")
    elif not journey.get("start_date") and (journey.get("operations") or {}).get("kind") == "SUPPLIED_TOUR":
        lines.append("Ngày đầu của chương trình là ngày, tháng, năm nào?")
    return profile, "\n\n".join(lines)


def contextual_weather(day, party):
    """Conditional actions only, never forecast or imply a route is safe."""
    places = [p for p in day.get("places", []) if isinstance(p, str)]
    action = []
    if places:
        action.append("Với chặng " + " → ".join(places[:4]) + ", rà lại điểm đón và điểm trú trước khi cho khách xuống xe.")
    if any("INLAND_WATER" in ev.get("modes", []) or "SEA" in ev.get("modes", []) for ev in day.get("events", [])):
        action.append("Liên hệ đơn vị vận hành tàu, thuyền. Tạm hoãn chặng đường thủy nếu chưa xác nhận đủ điều kiện.")
    if party.get("short_walk") or party.get("older"):
        action.append("Ưu tiên nơi có chỗ ngồi, lối vào ít bậc và quãng đi bộ ngắn cho nhóm cần nghỉ.")
    if party.get("guests"):
        action.append(f"Điểm danh đủ {party['guests']} khách trước khi đổi điểm tập trung.")
    return action


def spoken_reference(message, scope=None):
    """Remove conversational wrappers only when the entire request matches."""
    q = compact(message)
    if len(q) > 250:
        return message
    q = re.sub(r"^(?:hdvia|trợ lý)(?: ơi)?[, ]+", "", q)
    q = re.sub(r"[, ]+(?:nhé|nha|với|nhỉ|giúp mình|giúp tôi)$", "", q)
    if re.fullmatch(r"(?:bạn|hdvia|em|trợ lý) (?:có thể )?(?:giúp|làm|hỗ trợ)(?: được)? gì(?: cho (?:một )?(?:hướng dẫn viên|hdv|tôi|mình)(?: mới(?: vào nghề)?)?)?", q):
        return "Bạn có thể làm gì?"
    if scope:
        if re.fullmatch(r"(?:chuyển|viết|soạn)(?: lại)?(?: đoạn (?:đó|trên)| bài này| phần này| nội dung (?:này|đó))?(?: thành)? (?:bài|lời) (?:dẫn|thuyết minh)(?: (trên xe|tại điểm))?", q):
            return "Viết thành bài thuyết minh " + ("tại điểm" if q.endswith("tại điểm") else "trên xe")
        shorten = re.fullmatch(r"(?:ngắn hơn|rút gọn|tóm tắt|viết ngắn lại)(?: lại| một chút)?(?:,? (?:vẫn )?giữ (?:ý |phần )?(lịch sử|văn hóa|ẩm thực))?", q)
        if shorten:
            if shorten[1]:
                from guide_reference import TOPICS
                if any(TOPICS.get(t) == shorten[1] for t in scope.get("topics", [])):
                    return f"Tóm tắt về {shorten[1]} của {scope['name']}"
                return message
            return "Rút gọn lại"
        if re.fullmatch(r"(?:(?:ở|tại) (?:đó|đây) )?(?:ăn (?:món )?(?:đặc sản )?(?:gì|nào)|có (?:món )?đặc sản (?:gì|nào))", q):
            return "Còn ẩm thực thì sao?"
    q = re.sub(r"^(?:(?:tôi|mình|anh) (?:muốn|cần) |hãy )?(?:kể|nói|giới thiệu)(?: cho (?:khách|đoàn|tôi|mình))?(?: câu chuyện)? về ", "giới thiệu ", q)
    q = re.sub(r"\bxứ thanh\b", "thanh hóa", q)
    trip = re.fullmatch(r"(?:(?:tôi |mình )?sắp )?(?:dẫn đoàn |đưa đoàn )?(?:đi |đến )?([\w ]{2,45}),? (?:giới thiệu|gợi ý)(?: cho tôi| cho mình)? (?:vài|một số|các) điểm (?:nổi bật|tham quan|nên ghé)", q)
    return trip[1] if trip else q


def grouping(q, party=None):
    from guide_capacity import capacity_reply
    return capacity_reply(q, party)


def day_message(q, day):
    if not re.search(r"\b(?:tin nhắn|nhắn|lời nhắc)\b", q) or not re.search(r"\b(?:mang|đem|chuẩn bị|hành lý)\b", q):
        return
    if re.search(r"\b(?:thuốc|y tế|hộ chiếu|visa|thị thực|giấy tờ|trẻ em|dị ứng|tiếng anh)\b",q):
        return
    places = [s for s in day.get("places",[]) if isinstance(s, str)]
    if not places:
        return
    destination = " – ".join(places[:4])
    return (f"Cả đoàn mình ơi, ngày {day['day']} chúng ta đi {destination}. "
            "Mọi người nhớ mang nước uống, giày dễ đi và áo mưa gọn nhẹ nhé. "
            "Mình sẽ báo lại giờ và điểm tập trung sau khi xác nhận với nhà xe.")


def dispatch(message):
    """Small, explicit field procedures. Offer advice only, never assert a booking or execution."""
    if len(message) > 380:
        return
    q = compact(message)
    if re.search(r"\b(?:ngất|cấp cứu|chìm|đuối nước|bất tỉnh|chảy máu|mất tích trên biển|đang bị thương|rơi xuống)\b", q):
        return
    from guide_mixed import mixed_check
    if mixed := mixed_check(message):
        return mixed
    from guide_operations import field_answer
    if (advice := field_answer(message)):
        return advice
    code, answer = None, None
    if re.search(r"\b(?:khách|thành viên|một người|trẻ em|bé) (?:đang |đã |bị )?(?:đi )?lạc\b|\blạc đoàn\b",q) and not re.search(r"\blạc (?:quan|đà|hậu|giọng|đề|mất hành lý)\b", q):
        code = "MISSING_GUEST"
        answer = ("Dừng đoàn ở điểm an toàn, điểm danh và nhờ một người phụ trách ở lại cùng đoàn. Báo ngay cho bảo vệ hoặc ban quản lý tại chỗ, nêu vị trí và thời điểm cuối cùng nhìn thấy khách.\n\n"
                  "Nhờ họ kiểm tra các lối ra và hướng dẫn về điểm hẹn qua loa, đồng thời báo điều hành. Tránh phát tán thông tin cá nhân công khai. Nếu người lạc là trẻ em, người cần hỗ trợ hoặc có dấu hiệu nguy hiểm, liên hệ ngay công an địa phương.")
    elif "áo phao" in q and re.search(r"\b(?:không (?:chịu |muốn )?(?:mặc|đeo)|từ chối|tháo|cởi)\b",q):
        code = "LIFE_JACKET"
        answer = ("Bạn có thể nói “Để cả đoàn an toàn, mời anh chị mặc áo phao và cài đủ khóa. Nếu áo chưa vừa, tôi sẽ nhờ thuyền viên đổi giúp.”\n\n"
                  "Báo người phụ trách phương tiện. Nếu khách vẫn từ chối, chưa cho khách tham gia chuyến đi. Nếu đã rời bến, báo ngay thuyền trưởng và làm theo hướng dẫn an toàn của thuyền viên.")
    elif re.search(r"\b(?:chuyến bay|máy bay|tàu hỏa|tàu hoả)\b", q) and re.search(r"\b(?:trễ|muộn|chậm|delay|lùi giờ)\b",q) and re.search(r"\b(?:gọi ai|liên hệ|xử lý|xe đón|nhà hàng|bữa)\b", q):
        code = "DELAY"
        steps = ["Báo điều hành và tài xế trước để giữ liên lạc, điều chỉnh giờ đón và tránh để xe chờ sai vị trí. Dùng giờ đến mới do đơn vị vận chuyển xác nhận, cộng thời gian lấy hành lý."]
        if re.search(r"\b(?:bữa|nhà hàng|ăn|trưa|tối)\b", q):
            steps.append("Gọi nhà hàng ngay sau đó để hỏi giờ giữ bàn, khả năng lùi bữa và chi phí thay đổi. Nếu sắp quá giờ giữ bàn, nhờ điều hành gọi nhà hàng song song.")
        steps.append("Khi đã có xác nhận, báo giờ hẹn mới cho khách và rà lại các điểm có giờ vé cố định.")
        answer = "\n\n".join(steps)
    elif re.fullmatch(r"(?:viết|soạn|gợi ý)(?: cho (?:tôi|mình))? (?:một )?lời (?:chào|đón) (?:đoàn )?khách(?: lần đầu)? (?:đến|tới) việt nam,?(?: khoảng (?:hai|2) câu)? bằng tiếng anh", q):
        code = "WELCOME"
        answer = "Welcome to Vietnam! I’m your guide, and I’m looking forward to exploring the places, stories and flavours of Vietnam with you."
    else:
        from guide_reminder import timed_reminder
        from guide_events import protocol
        answer = grouping(q)
        if answer:
            code = "GROUPS"
        elif (procedure := protocol(q)):
            code, answer = procedure
        elif (draft := timed_reminder(message)):
            code, answer = "MEETING_DRAFT", draft
    if answer:
        return {"ok":True, "intent":"SERVICE", "data_status":"REFERENCE", "field_task":code,
                "answer":answer,"subjects":[],"places":[],"days":[],"predicted_questions":[]}

    from guide_field_checks import field_check
    if check := field_check(message):
        return check
    from guide_travel import travel_reference
    if brief := travel_reference(message):
        return {**brief, "ok":True, "data_status":"REFERENCE", "places":[], "days":[],
                "sources":brief["guide_sources"], "predicted_questions":[]}


def destination_fallback(message):
    """Exact editorial scope for established monuments and routes only."""
    q = compact(message)
    if len(q) > 230:
        return
    if re.fullmatch(r"(?:(?:hãy )?(?:giới thiệu|kể|tìm hiểu|thuyết minh)(?: về)? )?thành nhà hồ(?: ở thanh h[oó][aá])?",q):
        site, source = "Thành Nhà Hồ", "https://whc.unesco.org/en/list/1358"
        text = ("Thành Nhà Hồ ở Thanh Hóa được xây dựng năm 1397. Khi đứng ở cổng, hãy mời khách quan sát những khối đá lớn ghép thành vòm. Từ đó, bạn có thể gợi câu hỏi về cách người xưa vận chuyển và lắp ghép đá.\n\n"
                "Ngoài thành nội, khu di sản còn có La Thành và đàn Nam Giao.")
    elif (re.search(r"\bhội an\b",q) and re.search(r"\b(?:thương nhân|giao thương|thương cảng|thương thuyền|buôn bán)\b",q)
          and re.fullmatch(r"(?:vì sao|tại sao|lý do gì|giải thích vì sao) (?:phố cổ )?hội an (?:từng |đã )?(?:thu hút|trở thành|là|phát triển)[\w ]+", q)
          and not re.search(r"\b(?:hiện nay|ngày nay|giá|vé|mới|năm|đường đi|thời tiết|ẩm thực|và)\b|\d",q)):
        site, source = "Phố cổ Hội An", "https://whc.unesco.org/en/list/948/"
        text = ("Hội An nằm gần cửa sông Thu Bồn. Vị trí ấy giúp thương nhân đi biển tiếp cận nơi trao đổi hàng hóa với vùng nội địa qua đường sông. Từ thế kỷ XV đến thế kỷ XIX, Hội An phát triển thành một thương cảng quốc tế.\n\n"
                "Khi dẫn khách, hãy bắt đầu từ bờ sông rồi đi vào dãy nhà buôn để khách hình dung đường đi của hàng hóa từ thuyền lên phố.")
    elif ("đi bộ" in q and "sông hàn" in q and "đà nẵng" in q and ("điểm đầu" in q or "bắt đầu" in q)
          and not re.search(r"\b(?:xe lăn|cấm|đóng|mưa|bão|giờ mở|giá|hôm nay|ngày mai|trẻ em|cao tuổi)\b",q)):
        site, source = "Sông Hàn", "https://danangfantasticity.com/tin-tuc/da-nang-sap-co-tuyen-pho-di-bo-cho-dem-bach-dang.html"
        text = ("Điểm đầu gợi ý là phía đường Bạch Đằng của cầu Rồng. Đi dọc bờ sông Hàn về phía nam, lấy khu vực cầu Trần Thị Lý cùng bờ làm điểm cuối. "
                "Đoàn có thể nghỉ giữa chặng, không cần qua cầu. Trước khi đi hãy kiểm tra lối đi thực tế, rào chắn và điểm đón cuối chặng.")
    elif "bà nà" in q and "cáp treo" in q and re.search(r"\b(?:bảo trì|bảo dưỡng|ngừng chạy|vận hành|tạm dừng)\b", q):
        site, source = "Bà Nà", "https://sunworld.vn/banahills"
        text = ("Mình chưa xác minh được lịch vận hành cáp treo đúng ngày bạn hỏi. Kiểm tra thông báo của Sun World Ba Na Hills hoặc hỏi trực tiếp đơn vị vận hành về tuyến cáp, thời gian bảo trì và tuyến thay thế trước khi đưa đoàn đến.")
    else:
        from guide_reference import site_note
        return site_note(message)
    return {"intent":"DESTINATION" if site!="Bà Nà" else "CURRENT_STATUS",
            "subjects":[{"entity_type":"PLACE","name":site}], "answer": text,
            "guide_sources":[source], "guide_choices":[], "field_task":"SITE_REFERENCE"}


_SHRIMP_DISHES = ("bánh bèo", "bánh nậm", "bánh lọc", "bánh bột lọc", "bánh khoái")


def food_scope(result):
    if result.get("intent") != "FOOD" or result.get("data_status") not in {"REFERENCE", "VERIFIED"}:
        return []
    answer = compact(result.get("answer", ""))
    return [name for name in _SHRIMP_DISHES if name in answer] if "huế" in answer else []


def food_followup(message, context):
    dishes = context.get("food_scope")
    if not dishes or not re.fullmatch(
        r"(?:món|bánh) nào(?: trong số đó| ở trên| trong các món trên)? (?:có (?:thể (?:có )?)?tôm|(?:nên |cần )?(?:hỏi|lưu ý|kiểm tra|tránh)(?: khách)?(?: trước)?(?: về| nếu khách| khi khách)? dị ứng tôm)",
        compact(message)
    ):
        return
    return {"intent":"FOOD", "field_task":"ALLERGEN_CHECK", "data_status":"REFERENCE",
            "subjects":[{"name":"Huế", "entity_type":"PLACE"}],
            "guide_sources":["https://vietnam.travel/things-to-do/how-eat-local-hue", "https://www.food.gov.uk/print/pdf/node/5906"],
            "answer":"Hỏi khách về dị ứng trước khi đặt bất cứ món nào. Trong danh sách món Huế vừa nêu, cần đặc biệt kiểm tra "
                     + ", ".join(dishes) + " vì tôm có thể nằm trong nhân hoặc phần rắc bên trên.\n\n"
                     "Báo rõ dị ứng với nhà hàng và hỏi bếp về nguyên liệu, nước chấm và dụng cụ dùng chung. Nếu chưa xác nhận được, đừng phục vụ món đó cho khách dị ứng. Các món khác cũng cần được kiểm tra riêng."}
