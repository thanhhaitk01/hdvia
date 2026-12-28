"""Review-only Vietnamese answer focus: distinguish requests within an intent.
No semantic proof, publication or source acquisition. Rules produce leads for QA.
"""
import re
import unicodedata
from collections import defaultdict, Counter
from hashlib import sha256

FOOD_MENU_CUES = ("ăn gì", "ăn món gì", "món ngon", "món nào nên thử")
TOPIC_EXCLUSION = re.compile(
    r"\b(?:không cần|không đề cập|không so sánh|không hỏi|không tư vấn|đừng nói|đừng tư vấn|bỏ qua)\b(.+)$",
    re.I,
)
_REQUEST_LEAD = (
    r"(?:xin |làm ơn |vui lòng )?(?:(?:tôi |mình |em )?(?:chỉ )?"
    r"(?:hỏi|muốn biết|cần biết)|cho (?:(?:tôi|mình|em|cháu) )?(?:biết|hỏi))\b"
)
_FOOD_CLAUSE_BREAK = re.compile(
    r"[.!?;,\n]+|\s+(?:nhưng|mà|(?:và|rồi)(?=\s+(?:"
    rf"vẫn (?:cần|muốn)|{_REQUEST_LEAD}|"
    r"(?:món (?:này|đó)|trong (?:món|suất|phần ăn))\b)))\s+", re.I,
)
_FOOD_DETAIL = r"(?:mức giá|giá|giờ|thời gian|nguyên liệu|thành phần)"
_FOOD_WAIVER = re.compile(
    r"\b(?:(?:khỏi|đừng|không phải)\s+(?:cần\s+)?(?:báo|nêu|hỏi|nhắc|tư vấn|đề cập|"
    rf"cho (?:biết|(?:tôi|mình|em|cháu)(?: biết|(?=\s+{_FOOD_DETAIL}\b))))|"
    rf"(?:khỏi|trừ)(?: phần)?(?=\s+{_FOOD_DETAIL}\b))\b(.+)$", re.I,
)
_SERVING_UNIT = r"(?:suất|phần(?: ăn)?|đĩa|tô|bát|chén|khẩu phần|món|người)"
_INGREDIENT_CONTEXT = r"(?:món(?: này| đó)?|phần ăn|suất(?: ăn)?|nước (?:chấm|dùng)|nhân bánh|miếng bánh)"
_COMMON_INGREDIENT = r"(?:đậu(?: phộng| nành)?|lạc|mè|vừng|trứng|sữa|tôm|cua|hải sản|cá|hạt|gluten|bột mì|bơ)"
_CULINARY_ADDITION = r"(?:rắc|rải|rưới|thêm|bỏ|cho|phủ|phết|nêm)"
_NON_INGREDIENT_OBJECT = r"(?:thìa|muỗng|đũa|nĩa|dao|bát|chén|đĩa|tô|tay|máy|dụng cụ|đều|kỹ|nhanh|nhẹ|trước|sau)"
_INGREDIENT_PRESENCE = re.compile(
    r"\b(?:có|không) (?:chứa|lẫn|dính)\b|"
    rf"\b(?:có|không) (?:dùng|thêm|trộn) (?!{_NON_INGREDIENT_OBJECT}\b)\w+|"
    rf"\bkhông có {_COMMON_INGREDIENT}\b|"
    rf"\b{_INGREDIENT_CONTEXT} không có\b|"
    r"\b(?:bảo đảm|cam đoan|chắc chắn)(?: \w+){0,3} không có\b|"
    rf"\b{_INGREDIENT_CONTEXT}(?: \w+){{0,3}} có "
    r"(?!(?:còn|đang|cần|nên|nhất thiết|bắt buộc|phải|thể|dùng|trộn|ngon|ngậy|đắt|rẻ|an toàn|phù hợp|hợp|bán|mở|sẵn|ăn|gì|giá|được|nóng|lạnh|vị|mùi|màu|giòn|mềm|giao|mang|gửi|ship|vận chuyển|đặt|mua|nhận)\b)"
    r"\w+(?: \w+){0,5} (?:hay )?không\b|"
    rf"\b(?:có|rắc|rưới|nêm|tẩm|phủ|ướp|trộn|thêm|bỏ|cho|dùng) (?:thêm )?{_COMMON_INGREDIENT}\b"
    r"(?: (?!không\b|hay\b)\w+){0,5} (?:hay )?(?:không|chứ)\b|"
    rf"\b(?:có (?:ai |người ta )?{_CULINARY_ADDITION} (?:\w+ ){{1,5}}(?:vào|lên)|"
    rf"\w+ có được {_CULINARY_ADDITION} (?:lên|vào))\b(?: (?!không\b|hay\b)\w+){{0,6}} (?:hay )?không\b|"
    r"\b(?:rắc|rưới|phủ) (?:\w+ ){1,5}(?:lên|lên trên|vào bát|vào đĩa) (?:hay )?không\b"
)
_CURRENCY_QUESTION = r"(?:bao(?: nhiêu)? tiền|(?:bao nhiêu|mấy) (?:nghìn|ngàn|triệu))"
_NON_PRICE_UNIT = r"(?:giây|phút|giờ|ngày|tuần|tháng|năm|thời gian|người|gam|gram|kí|ký|miếng|lít)"
_FOOD_PRICE = re.compile(
    r"\bgiá(?! (?:vé|phòng|xe)\b)(?: \w+){0,5} (?:bao nhiêu|thế nào)\b|"
    rf"\b{_SERVING_UNIT}(?: \w+){{0,5}} (?:hết|bán|tính|tốn|trả|mất) bao nhiêu\b(?! {_NON_PRICE_UNIT}\b)|"
    rf"\b{_SERVING_UNIT}(?: \w+){{0,5}} {_CURRENCY_QUESTION}\b|"
    rf"\b(?:mỗi|một|từng) {_SERVING_UNIT} (?:là )?bao nhiêu(?: (?:vậy|thế|nhỉ|ạ|nhé))*$|"
    rf"\bgiá(?: bán)? (?:hiện tại|hiện giờ|bây giờ|lúc này|hôm nay)\b|"
    rf"\bgiá bán (?:mỗi|từng|một) {_SERVING_UNIT}\b|"
    r"\bbao nhiêu đồng(?! (?:bào|bằng|nghiệp|đội|hồ)\b)\b"
)
_FOOD_VENUE = r"(?:quán|nhà hàng|cửa hàng|cửa tiệm|tiệm)"
_ADMISSION = r"(?:nhận|đón)(?: thêm)? khách"
_SERVICE = rf"(?:bán|phục vụ|{_ADMISSION})"
_CLOCK_QUESTION = r"(?:mấy giờ|giờ nào|lúc nào|khi nào)"
_STOP_SERVICE_ACTION = (
    rf"(?:(?:thôi|ngừng|ngưng|dừng|hết|không(?: còn)?) {_SERVICE}|{_ADMISSION} cuối(?: cùng)?)"
)
_END_SERVICE = rf"(?:{_STOP_SERVICE_ACTION}|nghỉ(?: bán| phục vụ)?)"
_SELLING_HOURS = re.compile(
    rf"\b{_FOOD_VENUE}(?: \w+){{0,4}} {_SERVICE} (?:đến|tới|từ) {_CLOCK_QUESTION}\b|"
    rf"\b{_FOOD_VENUE}(?: \w+){{0,4}} {_END_SERVICE} (?:(?:vào(?: lúc)?|lúc|sau|từ) )?{_CLOCK_QUESTION}\b|"
    rf"\b{_CLOCK_QUESTION} (?:thì )?(?:{_FOOD_VENUE} )?{_END_SERVICE}\b|"
    rf"\bgiờ {_STOP_SERVICE_ACTION}\b"
)
_SERVING_OPERATION = r"(?:trộn|khuấy|đảo)"
_SERVING_DURATION_QUESTION = re.compile(r"\b(?:bao lâu|(?:bao nhiêu|mấy) (?:giây|phút|giờ|thời gian))\b")
_SERVING_DURATION_VALUE = re.compile(r"\b(?:[1-9]\d*|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười) (?:giây|phút|giờ)\b")
_SERVING_STEP_QUESTION = re.compile(
    rf"\b(?:(?:có )?(?:cần|nên|phải|nhất thiết|bắt buộc)(?: (?:cần|phải))?|có(?: được)?) {_SERVING_OPERATION}\b|"
    rf"\b{_SERVING_OPERATION}(?: \w+){{0,6}} (?:có )?(?:bắt buộc|cần(?: thiết)?|nhất thiết) (?:hay )?không\b"
)
_BEFORE_SERVING = r"trước(?: khi)? (?:ăn|dùng|thưởng thức)"
_SERVING_BEFORE = re.compile(rf"\b(?:{_BEFORE_SERVING}|{_SERVING_OPERATION}(?: đều)? trước(?: hay không| không|$))\b")
_SERVING_UNCERTAIN = re.compile(r"\b(?:chưa rõ|chưa biết|chưa xác nhận|không rõ|không biết|nếu|có thể)\b")
FOOD_ALLERGY_GAP = "thành phần và nguy cơ tiếp xúc chéo với chất gây dị ứng"
FOOD_REQUIREMENTS = {
    "local_produce": ("sản vật riêng của địa phương ngoài các món ăn",
                      "Cần đối chiếu thêm nguồn về sản vật của đúng địa bàn."),
    "food_ingredients": ("thành phần hoặc sự hiện diện của nguyên liệu được hỏi",
                         "Cần hỏi nơi chế biến về nguyên liệu của đúng món và phần ăn cụ thể."),
    "food_allergy": (FOOD_ALLERGY_GAP,
                     "Cần xác nhận với nơi chế biến về nguyên liệu, nước chấm và dụng cụ dùng chung trước khi chọn món."),
    "price": ("giá món ăn hiện tại", "Cần đối chiếu thực đơn hiện tại của nơi bán."),
    "opening_hours": ("giờ mở cửa hiện tại", "Cần xác nhận trực tiếp với quán cho thời điểm dự định tới."),
}

def normalized(text):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFC', str(text or '')).casefold()))


def _fold_word(value):
    return "".join(c for c in unicodedata.normalize("NFD",value)
                   if unicodedata.category(c)!="Mn").replace("đ","d")


_ROUTE_DISTANCE_ASK = re.compile(
    r"\b(?:bao xa|khoang cach|quang duong|cu ly|chieu dai (?:ca |toan )?tuyen|"
    r"(?:bao nhieu|may|bao|bn) (?:km|ki ?lo ?met|kilometers?|kilometres?|cay so|met)"
    r"(?! (?:moi |tren )?(?:gio|h|phut|min)\b))\b"
)
_ROUTE_DURATION_ASK = re.compile(
    r"\b(?:bao lau|thoi gian (?:di chuyen|di duong|hanh trinh)|thoi luong (?:di chuyen|hanh trinh)|"
    r"(?:bao nhieu|may|bn) (?:phut|tieng|thoi gian)|(?:bao nhieu|bn) gio|"
    r"(?:mat|het|ton|can) (?:khoang |tam )?may gio|may gio dong ho)\b"
)


def route_measurement_fields(question):
    """Keep distance and elapsed time independent. Clock questions need other evidence."""
    text = _fold_word(normalized(question))
    fields = set()
    if _ROUTE_DISTANCE_ASK.search(text):
        fields.add("distance")
    if _ROUTE_DURATION_ASK.search(text):
        fields.add("duration")
    return fields


_ROUTE_CLOCK_QUESTION = r"(?:may gio|gio nao|khi nao|luc nao|bao gio)"
_ROUTE_VEHICLE = r"(?:chuyen )?(?:xe|tau|doan) (?:se |du kien )?"
_ROUTE_DEPARTURE = (rf"(?:{_ROUTE_VEHICLE})?(?:khoi hanh|xuat phat|khoi chay|lan banh|"
                    rf"roi ben|xuat ben|bat dau (?:di|chay))|{_ROUTE_VEHICLE}chay")
_ROUTE_ARRIVAL = rf"(?:{_ROUTE_VEHICLE})?(?:den|toi)(?: (?:noi|ben|dich|tram)|(?! (?:noi|ben|dich|tram)\b))"
_ROUTE_OTHER = re.compile(
    r"\b(?:tuyen(?: duong)?|lo trinh|duong(?: di)?|cach di) (?:nao )?"
    r"(?:thay the|khac|du phong|tranh|vong)\b"
)


def _route_clock_text(question, text):
    """Keep the two local mention spans as bounded slots inside clock questions."""
    if not (re.search(rf"\b{_ROUTE_CLOCK_QUESTION}\b", text)
            and re.search(r"\b(?:den|toi)\b", text)):
        return text
    from knowledge_recognition import recognize

    result = recognize(question)
    places = result.get("entities", ())
    spans = result.get("mention_spans", ())
    if (result.get("ambiguities") or result.get("unresolved_specific")
            or len(places) != 2 or len(spans) != 2
            or not all(p.get("is_geographic") for p in places)
            or [s["entity_id"] for s in spans] != [p["entity_id"] for p in places]):
        return text
    words = text.split()
    for span in reversed(spans):
        words[span["start"]:span["end"]] = ["@place"]
    text = " ".join(words)
    # Suppress only the place within an actual timing clause. In a lead-in
    # such as "từ A đến B mấy giờ xe xuất phát", B is not an arrival ask.
    text = re.sub(r"\b(?:tu|o|tai) @place (?=(?:vao |luc |la |khi |may gio|bao gio|gio nao))", "", text)
    return re.sub(r"\b(den|toi) @place (?=(?:(?:vao )?luc |vao |la )?"
                  rf"{_ROUTE_CLOCK_QUESTION}\b(?! (?:thi |se )?(?:{_ROUTE_DEPARTURE}|{_ROUTE_ARRIVAL})\b))",
                  r"\1 noi ", text)


def route_request_fields(question):
    """Collect each requested route fact, independently of its answer or source."""
    fields = route_measurement_fields(question)
    text = _route_clock_text(question, _fold_word(normalized(question)))
    # An elapsed-time request or a supplied clock value is context, not
    # another request for the departure or arrival clock.
    # Keep the number in place until we have distinguished a statement
    # ("giờ xe xuất bến là 7 giờ") from a request ("giờ xe xuất bến?").
    text = re.sub(r"\b(?:mat|het|ton|can) (?:khoang |tam )?may gio\b", " ", text)
    text = re.sub(r"\b(\d{1,2}) gio\b", r"\1h", text)
    for role, event in (("departure", _ROUTE_DEPARTURE), ("arrival", _ROUTE_ARRIVAL)):
        if re.search(rf"\b(?:{event}) (?:du kien )?(?:(?:vao )?luc |vao |la |tu )?{_ROUTE_CLOCK_QUESTION}\b"
                     rf"|\b{_ROUTE_CLOCK_QUESTION} (?:thi |se |du kien )?(?:{event})\b"
                     rf"|\b(?:gio|thoi diem|thoi gian) (?:du kien )?(?:{event})\b"
                     rf"(?! (?:la )?(?:vao )?(?:luc |khoang |tu )?\d)", text):
            fields.add(role)
    if _ROUTE_OTHER.search(text):
        fields.add("alternative")
    return fields


def route_request_cue(question):
    """Only offer the additional signal in the context of a route."""
    text = _fold_word(normalized(question))
    return bool(re.search(r"\b(?:den|toi|cach)\b", text)
                and not re.search(r"\b(?:tham quan|thuyet minh|che bien|cho xe|cho pha|lam thu tuc)\b", text)
                and route_request_fields(question))


def _food_terms(*terms):
    """Accept plain tokens alongside exact Vietnamese tokens, as in request_phrase."""
    return "(?:" + "|".join(
        " ".join(f"(?:{word}|{_fold_word(word)})" if word != _fold_word(word) else word
                 for word in term.split())
        for term in terms
    ) + ")"


_DISH = _food_terms("món ăn", "đặc sản", "món ngon")
_PRODUCE = _food_terms("nông sản", "sản vật")
_COORDINATION = (
    rf"(?: {_food_terms('đặc trưng', 'tiêu biểu', 'nổi tiếng')})?"
    rf" {_food_terms('và', 'cùng với')} "
    rf"(?:{_food_terms('những', 'các')} )?(?:{_food_terms('loại')} )?"
)
_PRODUCE_AND_DISH = re.compile(
    rf"\b(?:{_DISH}{_COORDINATION}{_PRODUCE}|{_PRODUCE}{_COORDINATION}{_DISH})\b"
)
_PLAIN_FOOD_WAIVER = re.compile(_fold_word(TOPIC_EXCLUSION.pattern) + "|" + _fold_word(_FOOD_WAIVER.pattern))


def request_phrase(question, *phrases):
    """Literal request cues; accented tokens must match exactly.

    Plain input tokens may match the accent-folded cue. This is not
    entity recognition, grammatical analysis or semantic verification.
    """
    return prepared_phrase_matcher(question)(*phrases)


def visitor_detail(question, recognition=None):
    """Recognize a payment policy or a visitor seating question."""
    matches = prepared_phrase_matcher(question)
    if matches("mua vé", "mua vé vào cửa", "trả tiền vé") and matches("mã qr", "quét qr"):
        return "PAYMENT"
    payment_cues = ("thanh toán", "trả bằng thẻ", "trả tiền", "chấp nhận thẻ",
                    "quẹt thẻ", "chuyển khoản")
    if matches(*payment_cues):
        # Preserve named subjects before interpreting unaccented verbs.
        if recognition is None:
            from knowledge_recognition import recognize

            recognition = recognize(question)
        words = normalized(question).split()
        for span in recognition["mention_spans"]:
            start, end = span["start"], span["end"]
            words[start:end] = ["_"] * (end - start)
        has_payment_action = has_payment_method = False
        for clause in " ".join(words).split("_"):
            pay = prepared_phrase_matcher(clause)
            if ("thanh toán" in clause or pay("trả bằng thẻ", "chấp nhận thẻ", "quẹt thẻ", "chuyển khoản",
                                              "thanh toán vé", "thanh toán hóa đơn")):
                return "PAYMENT"
            has_payment_action |= pay("trả tiền", "thanh toán")
            has_payment_method |= pay("bằng thẻ", "bằng tiền mặt", "bằng mã QR")
        if has_payment_action and has_payment_method:
            return "PAYMENT"
    if matches("chỗ ngồi", "ghế ngồi", "ghế nghỉ", "ngồi nghỉ", "ngồi nghỉ chân"):
        return "SEATING"
    return None


def local_topic_waived(question, *, food):
    """Bind a waiver to its own topic, not to an unrelated clause."""
    topic = "đặc sản" if food else "(?:nhân vật|cộng đồng|nghi lễ)"
    pattern = (r"\b(?:ngoài|trừ|bỏ qua|khỏi|đừng|không(?: cần| muốn| hỏi| phải| nhắc| thích)?) "
               r"(?:(?:kể|nói|nêu|giới thiệu|đề cập|nhắc|tính|xét|hỏi) )?"
               r"(?:(?:về|đến|phần|những|các|món|câu chuyện) ){0,3}" + topic + r"\b")
    text = normalized(question)
    return bool(re.search(pattern if text != _fold_word(text) else _fold_word(pattern), text))


def split_food_request(question):
    """A waived clause must not consume a following independent question."""
    requested, excluded = [], []
    # A fronted time constraint belongs to the instruction after the comma.
    text = re.sub(rf"\b({_BEFORE_SERVING})\s*,\s*(?=(?:có|cần|phải|nên|{_SERVING_OPERATION})\b)",
                  r"\1 ", str(question or ""), flags=re.I)
    for clause in _FOOD_CLAUSE_BREAK.split(text):
        opt_out = TOPIC_EXCLUSION.search(clause) or _FOOD_WAIVER.search(clause)
        if opt_out:
            requested.append(clause[:opt_out.start()])
            excluded.append(opt_out[1])
        else:
            requested.append(clause)
    return "; ".join(part.strip() for part in requested if part.strip()), " ".join(excluded)


def food_serving_request(text, *, culinary_context=False):
    explicit_food = culinary_context or request_phrase(text, "món", "đặc sản", "ẩm thực")
    # A bare "an nhu the nao" may be part of a place name. Require an
    # accented eating cue or independent culinary context for short forms.
    without_folding = " " + normalized(text) + " "
    short_forms = ("cách ăn", "ăn thế nào", "ăn như thế nào", "nên ăn thế nào", "dùng món thế nào")
    if (any(f" {term} " in without_folding for term in short_forms)
            or explicit_food and request_phrase(text, *short_forms)):
        return True
    if request_phrase(text, "cách thưởng thức"):
        return explicit_food or " ăn " in without_folding
    if explicit_food and request_phrase(text, "cách dùng"):
        return True
    return bool(re.search(r"\b(?:dùng|ăn) (?:món|các món|đặc sản)(?: \w+){0,12} (?:thế nào|ra sao)\b",
                          normalized(text)))


def required_food_checks(text):
    """Recognize checks that a stable culinary fact cannot establish."""
    serving = food_serving_request(text)
    required = set()
    for part in _FOOD_CLAUSE_BREAK.split(text):
        clause = normalized(part)
        if not clause:
            continue
        asks = prepared_phrase_matcher(clause)
        # Only independent coordinated nouns. A dish example is not
        # evidence of local production. Alternatives keep their original scope.
        pair = _PRODUCE_AND_DISH.search(clause)
        if pair and not _PLAIN_FOOD_WAIVER.search(_fold_word(clause[:pair.start()])):
            required.add("local_produce")
        composition = serving and asks("nguyên liệu gồm", "thành phần gồm", "thành phần chính là",
                                      "thành phần món gồm", "làm từ những gì")
        if _INGREDIENT_PRESENCE.search(clause) or composition or asks(
                "có trong món", "trong món có", "không có thành phần"):
            required.add("food_ingredients")
        allergy = re.sub(r"\bkhông (?:bị |có )?(?:dị ứng|mẫn cảm)\b", " ", clause)
        if request_phrase(allergy, "dị ứng", "mẫn cảm với", "chất gây dị ứng", "tiếp xúc chéo", "nhiễm chéo"):
            required.add("food_allergy")
        if _FOOD_PRICE.search(clause) or asks("bao nhiêu tiền", "giá hiện tại", "giá bây giờ", "giá hôm nay", "giá của món"):
            required.add("price")
        if (_SELLING_HOURS.search(clause) or asks("giờ mở cửa", "mở cửa lúc nào", "mở đến mấy giờ",
                                                "mấy giờ đóng cửa", "giờ đóng cửa")
                or not asks("địa chỉ") and asks("còn mở", "đang mở")):
            required.add("opening_hours")
    return tuple(key for key in FOOD_REQUIREMENTS if key in required)


def _serving_detail_requests(text):
    # Do not interpret "mấy giờ" in a separate clock question as a duration.
    for raw in re.split(rf"[.!?;,\n]+|\s+và\s+(?=(?:{_SERVING_OPERATION}|{_CLOCK_QUESTION}|{_FOOD_VENUE})\b)",
                        text, flags=re.I):
        clause = normalized(raw)
        operations = re.findall(rf"\b{_SERVING_OPERATION}\b", clause)
        if len(set(operations)) != 1:
            continue
        method = operations[0]
        if _SERVING_DURATION_QUESTION.search(clause):
            yield method, "duration", bool(_SERVING_BEFORE.search(clause))
        elif _SERVING_STEP_QUESTION.search(clause) and re.search(r"\bkhông(?: ạ| nhỉ| nhé)?$", clause):
            yield method, "step", bool(_SERVING_BEFORE.search(clause))


def _supports_serving_detail(fact, method, kind, before):
    for raw in re.findall(r"[^.!?;\n]+[.!?;]?", fact):
        clause = normalized(raw)
        if (raw.endswith("?") or _SERVING_UNCERTAIN.search(clause)
                or (before and not re.search(rf"\b{_BEFORE_SERVING}\b", clause))):
            continue
        name = re.escape(method)
        operation = re.search(rf"\b{name}\b", clause)
        if not operation:
            continue
        if kind == "step":
            prefix = clause[:operation.start()].strip()
            if not prefix or re.search(r"\b(?:(?:cần|phải|nên|hãy|đừng|bắt buộc)(?: được)?|và)\s*$", prefix):
                return True
            continue
        tail = re.split(rf"\b(?:{_SERVING_OPERATION}|sau đó|rồi|chờ|đợi|để yên)\b",
                        clause[operation.end():], maxsplit=1)[0]
        if (not re.search(r"\b(?:không|chẳng|chưa)(?: cần| phải| được)?\s*$", clause[:operation.start()])
                and _SERVING_DURATION_VALUE.search(tail)):
            return True
    return False


def mark_food_serving_details(result, food_request, entities=()):
    """Keep a review-bound serving fact while identifying less supported details."""
    endings = dict.fromkeys(end for raw in _FOOD_CLAUSE_BREAK.split(food_request)
                            if _SELLING_HOURS.search(clause := normalized(raw))
                            for end in re.findall(rf"\b{_STOP_SERVICE_ACTION}\b", clause))
    if endings:
        labels = ", ".join("giờ " + ending for ending in endings)
        result["answer"] += "\nChưa đủ căn cứ xác nhận " + labels + "."
    evidence = {}
    for row in result.get("knowledge_evidence") or ():
        if (row.get("claim_key") == "topic:26/serving" and row.get("status") == "VERIFIED"
                and row.get("entity_id") and row.get("claim_revisions") and row.get("source_urls")
                and isinstance(row.get("fact"), str)):
            evidence.setdefault(row["entity_id"], []).append(row["fact"])
    if not evidence:
        return result
    missing = {}
    for method, kind, before in _serving_detail_requests(food_request):
        if all(any(_supports_serving_detail(fact, method, kind, before) for fact in facts)
               for facts in evidence.values()):
            continue
        label = f"thời lượng {method}" if kind == "duration" else f"cách {method} khi thưởng thức"
        missing[f"food_serving_{kind}:{method}"] = (label, "Cần đối chiếu hướng dẫn cho đúng món được hỏi.")
    return mark_food_requirements(result, missing, entities, extra_labels=missing) if missing else result


_GEOGRAPHIC_FOLLOWUPS = (
    ("name_attestation", "văn bản ghi tên địa danh lần đầu", r"\b(?:văn bản|tư liệu|sử liệu)\b",
     r"(?=.*\b(?:tên|địa danh)\b)(?=.*\b(?:lần đầu|sớm nhất|đầu tiên)\b)"),
    ("area", "diện tích theo địa giới hiện hành", r"\bdiện tích\b", None),
    ("accessibility", "lối đi cho xe lăn", r"\bxe lăn\b", r"\b(?:lối|đường|chỗ|tiếp cận)\b"),
    ("sunset", "giờ mặt trời lặn", r"\b(?:mặt trời lặn|hoàng hôn)\b", None),
    ("clothing", "trang phục phù hợp", r"\b(?:trang phục|quần áo)\b", r"\b(?:cần|nên|mang|chuẩn bị|gợi ý|tư vấn)\b"),
    ("contact_phone", "số điện thoại liên hệ", r"\b(?:số điện thoại|điện thoại liên hệ)\b", None),
    ("ticket_price", "giá vé", r"\bvé\b", r"\b(?:mua|giá|bao nhiêu)\b"),
    ("operating_address", "địa chỉ đang mở cửa", r"\bđịa chỉ\b", r"\b(?:còn mở|đang mở)\b"),
)
_LOCAL_CLAUSE_BREAK = re.compile(r"[!?;\n]+|\.(?=\s|$)")
_LOCAL_CONJUNCTION = re.compile(r"(?:,\s*|\s+(?:và|nhưng|rồi)\s+)", re.I)


def local_requirement_clauses(question, core_facet):
    """Split only conjunctions which introduce a recognizable requirement."""
    def supplemental(clause):
        return (requirement_waiver(clause) or tuple(geographic_followups(clause))
                or required_food_checks(clause) or request_phrase(clause, "dân số"))

    for sentence in _LOCAL_CLAUSE_BREAK.split(question):
        end = len(sentence)
        parts = []
        for separator in reversed(list(_LOCAL_CONJUNCTION.finditer(sentence))):
            clause = sentence[separator.end():end].strip()
            if clause and (supplemental(clause) or (core_facet(clause) and supplemental(sentence[:separator.start()]))):
                parts.append(clause)
                end = separator.start()
        if leading := sentence[:end].strip():
            yield leading
        yield from reversed(parts)


def requirement_waiver(clause):
    return TOPIC_EXCLUSION.search(clause) or _FOOD_WAIVER.search(clause)


def geographic_followups(clause):
    """Specialized requests that cannot be established by a tourism overview."""
    text = normalized(clause)
    for key, label, cue, modifier in _GEOGRAPHIC_FOLLOWUPS:
        if not re.search(cue, text) or (modifier and not re.search(modifier, text)):
            continue
        if key == "area" and not request_phrase(text, "hiện nay", "hiện hành", "hiện tại", "bây giờ"):
            label = "diện tích theo mốc và địa giới được hỏi"
        if key == "sunset" and (date := re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b", clause)):
            label += " ngày " + date[0]
        yield key, label


def direct_food_pair_request(masked):
    """A reviewed pair covers only a list of foods and produce in one place."""
    request = re.sub(r"zzsubjectboundaryzz(?: zzsubjectboundaryzz)*", "@", masked)
    request, pairs = _PRODUCE_AND_DISH.subn("PAIR", request)
    if pairs != 1 or request.count("@") != 1:
        return False
    items = r"(?:(?:những|các) )?(?:đặc sản )?PAIR(?: (?:nào|gì|tiêu biểu|đặc trưng))?"
    return bool(re.fullmatch(
        rf"(?:{items} (?:ở|tại|của|gắn (?:liền |trực tiếp )?với) @|"
        rf"(?:(?:ở|tại) )?@ có {items})", request))


def _has_reviewed_food_pair(result):
    cognition = result.get("cognition") or {}
    roles = cognition.get("food_roles")
    if (not isinstance(roles, dict) or set(roles) != {"LOCAL_DISH", "LOCAL_PRODUCE"}
            or not all(isinstance(group, list) and group for group in roles.values())
            or cognition.get("complete") is not True or result.get("data_status") != "VERIFIED"):
        return False
    ids = [k for group in roles.values() for k in group]
    evidence = result.get("knowledge_evidence") or ()
    if (not all(isinstance(k, str) and k for k in ids) or len(set(ids)) != len(ids)
            or len(evidence) < 2 or not all(isinstance(e, dict) and e.get("entity_id")
                and e.get("claim_key") == "topic:26" and e.get("status") == "VERIFIED"
                and e.get("source_urls") and e.get("fact") and e["fact"] in result["answer"]
                and e.get("claim_ids") for e in evidence)):
        return False
    return (len({e["entity_id"] for e in evidence}) == 1
            and Counter(ids) == Counter(k for e in evidence for k in e["claim_ids"]))


def mark_food_requirements(result, required, entities=(), *, extra_labels=None):
    """Expose each unverified requirement while retaining source-bound facts."""
    gaps = list(result.get("answer_scope_gaps") or [])
    added = []
    for key in required:
        if key == "local_produce" and _has_reviewed_food_pair(result):
            continue
        label, advice = (extra_labels or FOOD_REQUIREMENTS)[key]
        if label in gaps:
            continue
        gaps.append(label)
        added.append((key, label))
        if key == "food_allergy":
            result["answer"] += f"\nChưa đủ căn cứ xác nhận món nào phù hợp với yêu cầu dị ứng. {advice}"
        else:
            result["answer"] += f"\nChưa đủ căn cứ xác nhận {label}. {advice}"
    if not added:
        return result
    result["answer_scope_gaps"] = gaps
    if result["data_status"] == "VERIFIED":
        result["data_status"] = "PARTIAL"
    if cognition := result.get("cognition"):
        coverage = cognition.setdefault("coverage", [])
        total = cognition.get("total", len(coverage))
        cognition["complete"] = False
        cognition["required_scopes"] = list(dict.fromkeys([*cognition.get("required_scopes", []), *required]))
        for key, label in added:
            coverage.extend(
                {"entity_id":entity["entity_id"], "subject":entity["name"], "topic_id":key,
                 "label":label, "status":"MISSING", "fact_count":0, "conflict_count":0}
                for entity in entities
            )
        cognition["total"] = total + len(added) * len(entities)
    return result


def prepared_phrase_matcher(question):
    """Prepare one transient token index per request. Never retain user text."""
    actual = normalized(question).split()
    positions = defaultdict(list)
    for i, word in enumerate(actual):
        positions[word].append(i)

    def matches(*phrases):
        return _matches_tokens(actual, positions, phrases)
    return matches


def _matches_tokens(actual, positions, phrases):
    for phrase in phrases:
        expected=normalized(phrase).split()
        if not expected:
            continue
        plain=[_fold_word(token) for token in expected]
        starts = positions.get(expected[0], [])
        if plain[0] != expected[0]:
            starts = starts + positions.get(plain[0], [])
        for i in starts:
            if i + len(expected) > len(actual):
                continue
            if all(actual[i+j]==word or
                   actual[i+j]==plain[j]
                   for j,word in enumerate(expected)):
                return True
    return False


RULES = {
    'ARCHITECTURE': [('MISCONCEPTION', r'dễ bị hiểu sai|cần giải thích thêm|hay nhầm', ('reviewed distinction or misconception',))],
    'HISTORY': [('PEOPLE_EVENTS',r'nhân vật hoặc sự kiện lịch sử|nhân vật lịch sử',('named person or event','historical connection')), ('CHRONOLOGY',r'các mốc|lịch sử hình thành|quá trình hình thành',('reviewed chronological milestones',))],
    'CULTURE': [('GUIDE_EXPLANATION',r'hdv nên giải thích|thuyết minh|giải thích cho du khách',('specific cultural meaning','guide-oriented explanation')), ('CUSTOMS_CRAFTS',r'phong tục|nghề truyền thống|tập quán|tín ngưỡng',('specific tradition, custom or craft',))],
    'FOOD': [('ORIGIN_TASTING',r'nguồn gốc|cách thưởng thức|ăn như thế nào',('reviewed origin','practical tasting guidance'))],
    'TOURISM': [('SEASON',r'thời điểm nào|mùa nào|tháng nào',('seasonal suitability','limitations')), ('VISIT_PLAN',r'cách tham quan|nên trải nghiệm|đáng ưu tiên',('specific experience','visit guidance'))],
    'GEOGRAPHY': [('NEARBY_POI',r'lân cận|gần đó',('named nearby places','location relationship')), ('LOCATION',r'nằm chính xác ở đâu|thuộc đơn vị hành chính',('location','administrative scope'))],
    'ROUTE': [('ALTERNATIVE',r'tuyến thay thế|lộ trình thay thế|ùn tắc',('verified alternatives','operational limitations')), ('DISTANCE_TIME',r'bao xa|bao lâu|mất bao',('road distance','travel time','estimate scope'))],
    'WEATHER': [('HAZARDS',r'rủi ro|điều kiện bất lợi|cần lưu ý',('current hazard or uncertainty','practical precautions')), ('FORECAST',r'dự báo|thời tiết hiện tại',('time-specific conditions','forecast freshness'))],
    'MEDIA': [('MISIDENTIFICATION',r'gắn sai|thiếu bằng chứng|cần loại bỏ',('image identity and rights review','specific evidence')), ('REPRESENTATIVE',r'ảnh đại diện|ảnh video đại diện',('verified image identity','provenance'))],
    'SERVICE': [('RECOMMENDATIONS',r'nhà hàng|lưu trú|mua sắm',('specific service','fresh operating information')), ('ESSENTIALS',r'dịch vụ thiết yếu|còn hoạt động',('service category','fresh operating information'))],
}

def requested_focuses(question, intent):
    """Keep all explicit focus cues; no identity, evidence or permission inference."""
    return [focus for focus, pattern, _ in RULES.get(intent, ())
            if request_phrase(question, *pattern.split('|'))]


def question_focus(question, intent):
    matches = requested_focuses(question, intent)
    for focus, _, requirements in RULES.get(intent, ()):
        if focus in matches:
            return {'focus':focus,'requirements':list(requirements),'policy':'REVIEW_ONLY'}
    return {'focus':'OVERVIEW','requirements':[],'policy':'REVIEW_ONLY'}


# The primary service router and the verification checklist must agree on
# categories. Aliases within one group do not count as separate requests.
_SERVICE_CHECKS = (
    (("nhà hàng", "ăn uống"), "nhà hàng: khả năng phục vụ đoàn và thực đơn"),
    (("lưu trú", "khách sạn", "homestay"), "lưu trú: tình trạng phòng và điều kiện nhận khách"),
    (("mua sắm", "quà lưu niệm"), "mua sắm: địa chỉ và thời gian hoạt động"),
)
SERVICE_GROUPS = tuple(terms for terms, _ in _SERVICE_CHECKS) + (("dịch vụ hỗ trợ", "dịch vụ thiết yếu"),)


def operational_focus(question, intent, *, places=()):
    """Existing focus cues for the bounded specialist answer paths only.

    Mixed requests retain all matches; the focus does not certify coverage.
    """
    if intent not in {"GEOGRAPHY", "WEATHER", "SERVICE"}:
        return []
    focuses = requested_focuses(question, intent)
    if (intent == "GEOGRAPHY" and not focuses and isinstance(places, (list, tuple))
            and len(places) == 1 and isinstance(places[0], dict)):
        # Entire request must be the resolved name plus a location cue.
        # A bus stop or another subject near the named province is not the province.
        name = normalized(places[0].get("name"))
        if name:
            size = len(normalized(question).split())
            for suffix in ("ở đâu", "nằm ở đâu"):
                phrase = name + " " + suffix
                if len(phrase.split()) == size and request_phrase(question, phrase):
                    return ["LOCATION"]
    if intent == "SERVICE" and any(request_phrase(question, *terms) for terms, _ in _SERVICE_CHECKS):
        # "Khách sạn nào còn hoạt động?" asks for lodging, not pharmacies.
        focuses = ["RECOMMENDATIONS"]
        if request_phrase(question, "dịch vụ thiết yếu"):
            focuses.append("ESSENTIALS")
    return focuses


def service_focus_guidance(question):
    """General verification checklist, never an actual local service listing."""
    focuses = operational_focus(question, "SERVICE")
    lines = []
    if "ESSENTIALS" in focuses:
        lines.append("Dịch vụ thiết yếu cần kiểm tra theo nhu cầu đoàn: cơ sở y tế, nhà thuốc, điểm vệ sinh và phương tiện hỗ trợ. Đây là nhóm dịch vụ cần tìm, không phải danh sách cơ sở đang hoạt động.")
    if "RECOMMENDATIONS" in focuses:
        categories = [label for terms, label in _SERVICE_CHECKS if request_phrase(question, *terms)]
        if categories:
            lines.append("Tiêu chí xác minh trước khi giới thiệu: " + "; ".join(categories) + ".")
    if lines:
        lines.append("Xác nhận trực tiếp địa chỉ, giờ hoạt động và khả năng tiếp nhận trước khi chốt dịch vụ.")
    return lines

def review_focus_collisions(rows):
    groups=defaultdict(list); counts=Counter()
    for i,row in enumerate(rows):
        if not isinstance(row,dict): continue
        intent=row.get('intent'); plan=question_focus(row.get('question'),intent)
        counts[plan['focus']]+=1
        subjects=row.get('subjects') or []
        # Compare only identified same-subject requests; never guess identity from text.
        if not isinstance(subjects,list) or not subjects or any(not isinstance(x,dict) or not isinstance(x.get('entity_id'),str) or not x['entity_id'] for x in subjects): continue
        ids=tuple(sorted(set(x['entity_id'] for x in subjects)))
        answer=' '.join(str(row.get('answer') or '').casefold().split())
        if not answer: continue
        key=(intent,ids,sha256(answer.encode()).hexdigest())
        groups[key].append({'index':i,'question':row.get('question'),'focus':plan['focus'],'data_status':row.get('data_status'),'requirements':plan['requirements']})
    flags=[]
    for (intent,ids,digest), items in groups.items():
        if len({x['focus'] for x in items})>1:
            flags.append({'intent':intent,'entity_ids':list(ids),'answer_sha256':digest,'questions':items})
    return {'policy':'HUMAN_REVIEW_ONLY','answers':len(rows),'focus_counts':dict(counts),'collision_groups':flags,'score_delta':0,'publication_authorized':False}



def explicit_causal_request(question, intent):
    """Narrow causal gate for topical answers, not operational or guide tasks."""
    if intent not in {"HISTORY","CULTURE","ARCHITECTURE","FOOD","DESTINATION"}:
        return False
    tokens=normalized(question).split()
    for cue in ("vì sao","tại sao","nguyên nhân nào khiến","phân tích nguyên nhân"):
        size=len(cue.split())
        if request_phrase(" ".join(tokens[:size]),cue) and len(tokens)>size:
            return True
    return False


CAUSAL_GAP = "nguyên nhân trực tiếp"
CAUSAL_BACKGROUND_NOTICE = ("Có thể cung cấp các thông tin liên quan dưới đây, "
    "nhưng chưa đủ căn cứ để giải thích trực tiếp nguyên nhân được hỏi.")


def explicit_focus_gap(question, intent):
    """A narrow request requires its own reviewed explanatory evidence.

    This is a conservative gap policy for the general lookup/fallback path,
    not a lexical proof that a paragraph answers the specific question.
    Existing specialist explanation, FAQ and operational routes are separate.
    """
    if intent == "ARCHITECTURE" and request_phrase(question,
            "dễ bị hiểu sai", "dễ hiểu sai", "hay nhầm", "dễ nhầm lẫn", "cần giải thích thêm"):
        return "chi tiết kiến trúc dễ bị hiểu sai và cách giải thích chính xác"
    return None


def focus_gap_notice(gap):
    return ("Những dữ kiện về chủ đề này chỉ cung cấp thông tin nền; "
            "chưa đủ căn cứ để giải thích cụ thể " + gap + ".")


def _focus_receipt_path():
    from pathlib import Path
    return Path(__file__).resolve().parent / "data" / "response_focus_examples_v1.json"


def reviewed_focus_examples(question, intent, places, used_facts):
    """Recognise already rendered, source-supported distinctions, not all misconceptions.

    The receipt pins exact text, entity and original source. No new assertion,
    evidence status, completeness upgrade, or external call is authorised.
    """
    if not explicit_focus_gap(question, intent) or len(places) != 1:
        return []
    entity = places[0].get("entity_id")
    if not isinstance(entity, str) or not entity:
        return []
    import json
    try:
        receipt = json.loads(_focus_receipt_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if (not isinstance(receipt,dict) or not isinstance(receipt.get("records"),list)
            or receipt.get("policy") != "EXAMPLES_ONLY_NO_PUBLICATION_OR_COMPLETENESS_UPGRADE"):
        return []
    examples = []
    for item in used_facts:
        if (not isinstance(item, dict) or item.get("status") != "VERIFIED"
                or item.get("domain") != "ARCHITECTURE"
                or item.get("source_type") != "curated_official_reference"
                or item.get("verification_scope") != "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY"
                or item.get("entity_id") not in (None, entity)
                or item.get("catalog")):
            continue
        urls = item.get("source_urls") or []
        if not isinstance(urls, list):
            continue
        for row in receipt.get("records", []):
            if (not isinstance(row,dict) or row.get("review_status") != "SOURCE_SUPPORTED_FOCUS_EXAMPLE_ONLY"
                    or row.get("focus") != "ARCHITECTURE_DISTINCTION"
                    or row.get("entity_id") != entity
                    or row.get("record_id") != item.get("id")
                    or row.get("destination") != item.get("destination")
                    or row.get("source_url") not in urls
                    or row.get("reviewed_text") != str(item.get("summary") or item.get("content") or "").strip()):
                continue
            if row["record_id"] not in examples:
                examples.append(row["record_id"])
    return examples
