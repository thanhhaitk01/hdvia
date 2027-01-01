"""Festival edition scope and reviewed post-event activity selection."""
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo
import re
import unicodedata

from knowledge_claims import has_public_evidence
from knowledge_synthesis import collect_facet
from learning_recheck import reviewed_answer
from tourism_temporal_policy import festival_activity_question, festival_request

_STEMS = "giáp ất bính đinh mậu kỷ canh tân nhâm quý".split()
_BRANCHES = "tý sửu dần mão thìn tỵ ngọ mùi thân dậu tuất hợi".split()
_MONTHS = dict(zip("giêng hai ba tư năm sáu bảy tám chín mười".split(), range(1, 11)))
_MONTHS.update({"mười một": 11, "chạp": 12, "mười hai": 12, "bốn": 4})
_YEAR = r"năm (?P<year>[1-9]\d{3}|(?:" + "|".join(_STEMS) + ") (?:" + "|".join(_BRANCHES) + r"))\b"
_LUNAR = (r"\b(?:kỳ tháng (?P<edition_month>[\w ]+?)|tháng (?P<lunar_month>[\w ]+?) âm lịch)"
          r"(?= âm lịch\b| năm\b| nhuận\b|[,.;!?]|$| có\b| rước\b| đua\b| diễn\b)")
_DATE = r"\b(?:[1-9]\d{3}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/[1-9]\d{3})\b"
_EDITION_TERM = re.compile("|".join((r"(?P<edition_day>\bkỳ có ngày )?(?P<day>" + _DATE + ")",
                                     _LUNAR, _YEAR)), re.I)
_NAME = re.compile(
    r"\b(?:lễ hội|lễ) (?P<name>[^,.;!?]{1,85}?)"
    r"(?= (?:ở|tại|của|vào|vừa|sắp|đã|đang|có|kỳ|tháng|năm|ngày|rước|đua|diễn|"
    r"dự kiến|kết thúc|thường|bao giờ)\b|[,.;!?]|$)", re.I)
_REFERENCE = re.compile(r"\b(?:lễ hội|lễ|sự kiện) (?:này|ấy|đó|vừa nêu|ở đó|tại đó)\b", re.I)
_ACTIVITIES = {
    "PERFORMANCE": r"\b(?:diễn trò|màn trình diễn)\b",
    "BOAT_RACE": r"\b(?:đua ghe|đua thuyền)\b",
    "PROCESSION_ON_FOOT": r"\b(?:rước bộ|rước đi bộ|rước bằng đường bộ)\b",
    "PROCESSION_BY_BOAT": r"\b(?:rước (?:bằng |trên )?(?:thuyền|ghe)|rước bằng đường thủy|rước thủy)\b",
}
_ACTIVITY = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern in _ACTIVITIES.items()))
_SEQUENCE_LINK = re.compile(
    r"\b(?:(?P<before>trước|rồi(?: mới)?)|sau)(?: (?:khi|lúc))?"
    r"(?: đã)?(?: (?:màn|cuộc|lễ|nghi lễ))?\s*$")
_SEQUENCE_QUESTION = re.compile(r"\b(?:thứ tự|(?:hoạt động|việc) nào (?:diễn ra )?trước|trước hay sau)\b")
_COVERAGE = re.compile(r"\b(?:toàn bộ|tất cả|đầy đủ|diễn ra đủ)\b")
_FIRST_DAY = re.compile(r"\bngày đầu\b(?! (?:tiên )?(?:tuần|tháng|năm)\b)(?: tiên\b)?")
_LAST_DAY = re.compile(r"\bngày cuối\b(?! (?:cùng )?(?:tuần|tháng|năm)\b)(?: cùng\b)?")
_DAY_ACTIVITY = re.compile(r"\b(?:hoạt động|nghi lễ|diễn ra)\b")
_PLAN = re.compile(r"\b(?:kế hoạch|dự kiến|sắp tới|sắp diễn ra|lịch tổ chức|lịch công bố)\b")
_TRADITION = re.compile(
    r"\b(?:thường|theo lệ|ngày lệ|thông lệ|tập tục|phong tục|nghi lễ truyền thống|nguồn gốc|ý nghĩa|lịch sử)\b")


def _text(value):
    return " ".join(unicodedata.normalize("NFC", value).split()).casefold() if isinstance(value, str) else ""


def _date(value):
    try:
        return date.fromisoformat(value) if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else None
    except ValueError:
        return None


def festival_names(question):
    names = set()
    for match in _NAME.finditer(question):
        name = match["name"].strip()
        lower = _text(name)
        if (len(name.split()) >= 2
                and not re.match(r"(?:ngày|kỳ|ở|tại|có|đã|vừa|sắp|diễn|rước|đua|nghi lễ)\b", lower)
                and not re.search(r"\b(?:nào|này|ấy|đó|gì|địa phương|tiêu biểu|và|hoặc|hay)\b", lower)):
            names.add(name)
    return names


def _activities(text):
    return {match.lastgroup for match in _ACTIVITY.finditer(text)}


def _day_activity(text):
    return (_FIRST_DAY.search(text) or _LAST_DAY.search(text)) and _DAY_ACTIVITY.search(text)


def _sequence_question(text):
    actions = list(_ACTIVITY.finditer(text))
    if len({action.lastgroup for action in actions}) != 2:
        return None
    if _SEQUENCE_QUESTION.search(text):
        return ()
    for left, right in zip(actions, actions[1:]):
        if left.lastgroup == right.lastgroup:
            continue
        between = text[left.end():right.start()]
        if link := _SEQUENCE_LINK.search(between):
            if (re.search(r"\b(?:không|chưa|chẳng)\b", between)
                    or re.search(r"\b(?:không|chưa|chẳng) (?:có |hề )?$", text[:left.start()])):
                return ()
            return (left, right) if link["before"] else (right, left)
    return None


# An edition's opening, venue or dedication needs a post-event report even
# when the question does not include "đã". An explicit plan stays a plan.
_EDITION_DETAIL = re.compile(
    r"(?P<label>lễ hội|lễ|festival) (?P<title>[\w -]{3,85}?)"
    r"(?: (?:ở|tại) (?P<before>[\w -]{2,45}))? "
    r"(?:(?:năm )?(?P<year>[1-9]\d{3})|ngày (?P<date>\d{1,2}/\d{1,2}/[1-9]\d{3}))"
    r"(?: (?:ở|tại) (?P<place>[\w ,.-]{2,60}?))? "
    r"(?:đã )?(?P<action>khai mạc|diễn ra|được tổ chức) "
    r"(?P<ask>(?:(?:khi nào|vào ngày nào)(?:, | và ))?(?:ở|tại) "
    r"(?:đâu|(?:làng|đình|quảng trường|địa điểm) nào)"
    r"(?: và (?:có (?:ý nghĩa|chủ đề) gì|kỷ niệm sự kiện nào|tưởng nhớ ai))?)"
)


def edition_detail(question, *, today):
    if not isinstance(question, str) or len(question) > 220:
        return None
    text = _text(question).rstrip("?.")
    if not text.startswith(("lễ ", "festival ")) or _PLAN.search(text):
        return None
    match = _EDITION_DETAIL.fullmatch(text)
    if (not match or re.search(r"\b(?:lịch|sẽ|đang|thường|năm tới|dự định|âm lịch|không|chưa)\b", text)
            or len(re.findall(r"\b[1-9]\d{3}\b", text)) != 1):
        return None
    if match["date"]:
        day, month, year = map(int, match["date"].split("/"))
        parsed = _date(f"{year:04}-{month:02}-{day:02}")
        if not parsed or parsed >= today:
            return None
    elif int(match["year"]) >= today.year:
        return None
    return match


# Only scope the request. Neither a place name nor a catalogue entry
# authorizes an assertion about a ceremony or creates a venue identity.
_AN_VINH_SITE = r"(?:ở|tại) đình (?:làng )?an vĩnh (?:đảo |đặc khu )?lý sơn(?: (?:tỉnh )?quảng ngãi)?"
_AN_VINH_RITE = r"lễ (?:hội )?khao lề thế lính(?: hoàng sa)?"
_AN_VINH_READING = (
    r"(?:(?:ở|tại) (?:tỉnh )?quảng ngãi )?"
    rf"(?:(?:khi )?(?:thuyết minh|giới thiệu) về {_AN_VINH_RITE} {_AN_VINH_SITE} "
    r"(?:(?:tôi |hướng dẫn viên )?nên )?(?:giới thiệu|giải thích|thuyết minh về) "
    r"(?:nghi thức |nghi lễ )?đọc văn tế (?:như thế nào|ra sao)"
    rf"|ai (?:là người )?đọc văn tế (?:trong|tại) {_AN_VINH_RITE} {_AN_VINH_SITE}"
    rf"|{_AN_VINH_SITE} ai (?:là người )?đọc văn tế (?:trong|tại) {_AN_VINH_RITE})"
    r"(?: (?:xin |và |hãy )?(?:dẫn|nêu|ghi rõ) nguồn(?: cụ thể)?)?"
)


_AN_VINH_PLAIN = "".join(c for c in unicodedata.normalize("NFD", _AN_VINH_READING)
                         if unicodedata.category(c) != "Mn").replace("đ", "d")


def an_vinh_reading_request(question):
    """Require a single, explicit locality, ceremony and reading request."""
    if not isinstance(question, str) or len(question) > 360:
        return False
    from knowledge_recognition import normalize
    text = normalize(question)
    # Never turn an explicitly different name, e.g. An Vịnh, into An Vĩnh.
    if "an vĩnh" not in text and "an vinh" not in text:
        return False
    return re.fullmatch(_AN_VINH_PLAIN if text.isascii() else _AN_VINH_READING, text) is not None


def an_vinh_context(recognition):
    if (recognition.get("ambiguities") or recognition.get("unresolved_geographic_mentions")
            or any(word not in ("đình", "dinh", "làng", "lang")
                   for word in recognition.get("unresolved_specific", ()))):
        return False
    entities = recognition.get("entities", ())
    names = {_text(e.get("name")) for e in entities}
    if ("lý sơn" not in names or len(entities) > 2 or len(names) != len(entities)
            or len({e.get("entity_id") for e in entities}) != len(entities)):
        return False
    for entity in entities:
        if not entity.get("is_geographic") or not entity.get("entity_id"):
            return False
        if entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
            return False
        if (entity.get("entity_id") == "adm:51" and entity.get("entity_type") == "PROVINCE"
                and _text(entity.get("name")) == "tỉnh quảng ngãi"):
            continue
        if (entity.get("entity_type") != "DESTINATION" or entity.get("admin_code") != "51"
                or _text(entity.get("name")) not in {"lý sơn", "quảng ngãi"}):
            return False
    return True


def _reviewed_reading_profile(row, text, today):
    """A cited description of a custom cannot establish a festival edition."""
    from urllib.parse import urlsplit
    from knowledge_claims import claim_citations

    origins = row.get("origin_candidate_ids")
    if (not an_vinh_reading_request(row.get("question"))
            or any(k in row for k in ("event_date", "event_year", "festival_evidence_kind", "festival_outcome"))
            or not isinstance(origins, list) or len(origins) != 1
            or type(origins[0]) is not int or origins[0] <= 0
            or type(row.get("revision")) is not int or row["revision"] < 1):
        return False
    citations = claim_citations(row)
    if len(citations) != 1 or row.get("provenance") != citations:
        return False
    ref, = citations
    accessed = _date(ref.get("accessed_at"))
    if (ref.get("status") != "VERIFIED" or ref.get("review_method") != "PUBLISHER_PAGE_TEXT"
            or accessed is None or accessed > today or not _text(ref.get("locator"))
            or type(ref.get("revision")) is not int
            or any(row[k] != ref.get(k) for k in ("revision", "topic_id", "entity_id"))
            or not ref.get("url") or row.get("sources") != [ref["url"]]):
        return False
    url = urlsplit(ref["url"])
    publisher = _text(ref.get("source"))
    if (url.hostname not in {"quangngai.gov.vn", "www.quangngai.gov.vn"}
            or not url.path.strip("/") or not re.fullmatch(r"[\w ]{3,80}", publisher)):
        return False
    # Reject an unrelated statement, edition, negation or additional sentence.
    content = text.removeprefix(f"theo {publisher}, ")
    site = r"(?:tại|ở) đình (?:làng )?an vĩnh (?:trên |ở |tại )?(?:đảo )?lý sơn"
    reading = (r"(?:các )?bô lão (?:thực hiện nghi thức )?đọc văn tế "
               r"(?:trong|tại) lễ (?:hội )?khao lề thế lính hoàng sa")
    purpose = (r"(?:tưởng nhớ|tưởng niệm) (?:những |các )?hùng binh "
               r"(?:từng ra khơi làm nhiệm vụ trong đội )?hoàng sa")
    link = r"(?: (?:để|nhằm) |[.] (?:qua nghi thức này, )?người dân )"
    return re.fullmatch(rf"{site}, {reading}{link}{purpose}[.]?", content) is not None


def reviewed_an_vinh_reading(recognition, rows, *, today):
    """Expose one reviewed excerpt only. A locality record is not a venue identity."""
    if not an_vinh_context(recognition):
        return None
    localities = {e["entity_id"]: _text(e["name"]) for e in recognition["entities"]}
    candidates = []
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("entity_id"), str)
                or row["entity_id"] not in localities or _text(row.get("entity")) != localities[row["entity_id"]]
                or row.get("topic_id") != "topic:19" or row.get("domain") not in ("FESTIVAL", "CULTURE")):
            continue
        text = _text(row.get("value"))
        if not all(part in text for part in ("khao lề thế lính", "an vĩnh", "lý sơn", "văn tế")):
            continue
        if answer := _approved_answer(row):
            candidates.append((row, text, answer))
    # Count related assertions before filtering positive wording. A negative
    # report or a different attribution must not disappear from the decision.
    if len(candidates) != 1:
        return None
    row, text, answer = candidates[0]
    if row.get("related_entity_id") or row.get("conflicts") or row.get("conflict_count"):
        return None
    if row.get("domain") == "CULTURE":
        if not _reviewed_reading_profile(row, text, today):
            return None
        return _reading_excerpt(answer)
    if row.get("festival_evidence_kind") != "CULTURAL_PROFILE" or "festival_outcome" in row:
        return None
    year = row.get("event_year")
    if type(year) is not int or not 1000 <= year <= today.year:
        return None
    if "event_date" in row or year == today.year:
        day = _date(row.get("event_date"))
        if day is None or day.year != year or day >= today:
            return None
    reading = (rf"(?:tại|trong) lễ (?:hội )?khao lề thế lính hoàng sa năm {year} (?:ở|tại) "
               r"đình (?:làng )?an vĩnh, (?:đảo |đặc khu )?lý sơn, (?:tỉnh )?quảng ngãi, "
               r"(?:các )?bô lão (?:đã )?(?:thực hiện nghi thức )?đọc văn tế "
               r"(?:(?:để|nhằm) )?tưởng (?:nhớ|niệm) (?:những |các )?hùng binh hoàng sa[.]?")
    if not re.fullmatch(reading, text):
        return None
    return _reading_excerpt(answer)


def _reading_excerpt(answer):
    return {**answer, "data_status": "PARTIAL", "answer_scope_gaps": ["định danh đình làng An Vĩnh"],
            "answer": answer["answer"] + " HDVIA chưa đối chiếu được hồ sơ riêng của đình An Vĩnh."}


_LY_SON = r"(?:o|tai) (?:dao )?ly son"
_RITUAL_TITLE = r"le (?:hoi )?khao le the linh hoang sa"
_COMMEMORATION = re.compile(
    rf"(?:(?:khi dan doan )?{_LY_SON} (?:(?:toi nen |hay )?(?:giai thich|thuyet minh ve) )?"
    rf"{_RITUAL_TITLE}|{_RITUAL_TITLE} {_LY_SON}) "
    r"(?:(?:nham|de) )?tuong (?:nho|niem) (?:nhung )?ai"
    r"(?: (?:hay |va )?neu (?:mot|1) (?:nghi thuc|nghi le))?"
    r"(?: (?:va |kem )?(?:dan |ghi ro )?nguon(?: cu the)?)?"
)


def commemoration_request(question):
    """Only the full title may mention the archipelago. Reject extra clauses."""
    if not isinstance(question, str) or len(question) > 220:
        return False
    from knowledge_recognition import normalize
    return bool(_COMMEMORATION.fullmatch(normalize(question, fold=True)))


def ritual_profile_fields(question):
    """Closed title + requested facets; no implicit locality or extra clauses.

    The name contains Hoàng Sa, but the actual action asks for cultural
    interpretation. Keep entity resolution and publication gates separate.
    """
    if not isinstance(question, str) or len(question) > 220:
        return ()
    from knowledge_recognition import normalize

    text = normalize(question)
    title = (r"lễ (?:hội )?khao lề thế lính hoàng sa"
             r"(?: (?:ở|tại) (?:tỉnh quảng ngãi|quảng ngãi|"
             r"(?:đảo |đặc khu )?lý sơn(?: (?:tỉnh )?quảng ngãi)?))?")
    meaning = r"ý nghĩa"
    rites = r"(?:những |các )?nghi (?:thức|lễ)"
    question_end = r"(?:gì|nào|những gì|như thế nào)"
    prefix = (
        (("ý nghĩa", "nghi thức"), rf"{meaning} và {rites}|{rites} và {meaning}"),
        (("ý nghĩa",), meaning),
        (("nghi thức",), rites),
    )
    patterns = [
        (fields, rf"(?:{facet}) của {title}(?: (?:là|gồm|bao gồm) {question_end})?")
        for fields, facet in prefix
    ] + [
        (("ý nghĩa", "nghi thức"), rf"{title} (?:có )?{meaning}(?: gì)? và {rites} (?:gồm |bao gồm )?{question_end}"),
        (("ý nghĩa", "nghi thức"), rf"{title} (?:có )?{rites} {question_end} và {meaning}(?: gì)?"),
        (("ý nghĩa",), rf"{title} (?:có )?{meaning} (?:là )?{question_end}"),
        (("nghi thức",), rf"{title} (?:có )?{rites} (?:gồm |bao gồm |là )?{question_end}"),
    ]
    if question.isascii():
        # Fold literals without removing regex metacharacters.
        patterns = [(fields, "".join(c for c in unicodedata.normalize("NFD", pattern)
                                    if unicodedata.category(c) != "Mn").replace("đ", "d"))
                    for fields, pattern in patterns]
    return next((fields for fields, pattern in patterns if re.fullmatch(pattern, text)), ())


def ritual_profile_request(question):
    """Do not intercept a genuine sovereignty or dated-edition question."""
    return bool(ritual_profile_fields(question))


def reviewed_commemoration(entity, rows):
    """Use one stable, directly cited profile, never an edition or a merged narrative."""
    if (entity.get("entity_type") != "DESTINATION" or _text(entity.get("name")) != "lý sơn"
            or entity.get("admin_code") != "51" or not entity.get("entity_id")
            or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    matches = []
    for row in rows:
        if (row.get("entity_id") != entity["entity_id"] or _text(row.get("entity")) != "lý sơn"
                or row.get("domain") != "FESTIVAL" or row.get("topic_id") != "topic:19"
                or row.get("festival_outcome") or row.get("related_entity_id")
                or row.get("festival_evidence_kind") != "CULTURAL_PROFILE"):
            continue
        text = _text(row.get("value"))
        if not re.search(r"\blễ (?:hội )?khao lề thế lính hoàng sa\b", text):
            continue
        if answer := _approved_answer(row):
            matches.append((text, answer))
    if len(matches) != 1:
        return None
    text, answer = matches[0]
    # Tie the actors and the custom to the named ceremony. Separate keyword
    # hits can describe a different locality, a cancelled rite or a rumour.
    ceremony = (r"lễ (?:hội )?khao lề thế lính hoàng sa (?:ở|tại) (?:đảo )?lý sơn"
                r"(?:, (?:tỉnh )?quảng ngãi)? (?:nhằm |để )?tưởng (?:nhớ|niệm) "
                r"(?:các |những )?(?:hùng binh|người lính|binh phu) hoàng sa")
    boat = r"thả thuyền(?: thế mạng)?"
    custom = rf"(?:đọc văn tế(?: (?:rồi|và) {boat})?|{boat})"
    if not re.fullmatch(ceremony + r"(?:\. |, | với )"
                        r"(?:(?:một |các )?nghi (?:thức|lễ)(?: tiêu biểu)? (?:là |gồm |bao gồm )?"
                        r"|(?:người dân|các bô lão) )" + custom + r"\.?", text):
        return None
    return answer


def ritual_title_only(question, *, today):
    """Only a closed edition and a venue/commemoration request qualify."""
    match = edition_detail(question, today=today)
    return bool(match and match["label"] in {"lễ", "lễ hội"}
                and match["title"] == "khao lề thế lính hoàng sa"
                and re.fullmatch(r"(?:đảo )?lý sơn(?:, (?:tỉnh )?quảng ngãi)?", match["place"] or "")
                and not match["before"])


def detail_locality(match, places):
    """Keep an embedded landmark in the title or a written province qualifier."""
    if not all(place.get("is_geographic") and place.get("recognition_status")
               != "PENDING_OFFICIAL_RECONCILIATION" for place in places):
        return None
    if len(places) == 1:
        return places[0]
    if len(places) != 2:
        return None
    first, second = places
    if (first.get("entity_type") == "LANDMARK" and first.get("parent_destination") == second["name"]
            and _text(first["name"]) in match["title"] and match["place"] == _text(second["name"])):
        return second
    if (first.get("entity_type") == "DESTINATION" and first.get("admin_code")
            and first["admin_code"] == second.get("admin_code")
            and _text(second["name"]) in {_text(first.get("province")),
                                        re.sub(r"^(?:tỉnh|thành phố) ", "", _text(first.get("province")))}
            and match["place"] == _text(first["name"] + ", " + second["name"])):
        return first
    return None


_THEME_LABEL = re.compile(r"\bchủ đề\b(?: là\b)? ?[:：–—-]? ?", re.I)
_QUOTES = {"“": "”", "‘": "’", '"': '"', "'": "'", "«": "»"}
_THEME_PLACEHOLDER = re.compile(
    r"(?:t\.?b\.?[acd]|n/?a|to be (?:announced|confirmed|determined)|gì|nào|là|"
    r"(?:(?:hiện tại|hiện) )?(?:(?:tên )?chủ đề )?(?:"
    r"(?:chưa|không) có(?: (?:thông tin|tên(?: chủ đề)?|chủ đề|dữ liệu))?(?: chính thức)?|"
    r"(?:(?:đang|chưa|sẽ) )?(?:trong quá trình )?(?:chờ )?(?:được )?"
    r"(?:cập nhật|xác nhận|xác định|công bố|thông báo|bổ sung|quyết định|phê duyệt)"
    r"(?: sau| chính thức)?))",
    re.I,
)


def _named_theme(value):
    """Extract the reported name and keep unsupported claims out of the title."""
    text = " ".join(unicodedata.normalize("NFC", value).split())
    label = _THEME_LABEL.search(text)
    if not label or label.end() == len(text):
        return None
    rest = text[label.end():]
    quote = _QUOTES.get(rest[0])
    if quote:
        title, closed, tail = rest[1:].partition(quote)
        if not closed:
            return None
    else:
        # Unquoted names need the initial capital of a proper title.
        match = re.match(r"[^.,;:!?“”«»\"']+", rest)
        if not match or not rest[0].isupper() or re.match(r"t\.?b\.?[acd]\b", rest, re.I):
            return None
        title, tail = match[0], rest[match.end():]
    if (not any(c.isalpha() for c in title) or _THEME_PLACEHOLDER.fullmatch(title.strip(" .…"))
            or _THEME_LABEL.search(tail)):
        return None
    # Only paired quotes delimit a title reliably. Keep unquoted wording
    # visible to the date, negation and uncertainty checks below.
    statement = text[:label.start()] + " " + tail if quote else text
    return _text(title), _text(statement)


def _reconfirms_theme(statement, opening):
    """A second theme assertion must explicitly confirm the same complete name."""
    parts = _named_theme(opening)
    if not parts:
        return False
    name = re.escape(parts[0])
    choices = [name] + [re.escape(left) + name + re.escape(right) for left, right in _QUOTES.items()]
    return bool(re.fullmatch(
        r"(?:đại diện )?ban tổ chức (?:sau đó )?(?:đã )?(?:xác nhận|khẳng định) (?:lại )?"
        r"chủ đề(?: chính thức)?(?: của lễ hội)?(?: là|:)? (?:" + "|".join(choices) + r")[.!]?",
        statement))


def _opening_statement(value, title):
    """Keep one opening assertion. A denial elsewhere needs an explicit, distinct object."""
    statements = re.split(r"(?<=[.!?;])\s+", " ".join(unicodedata.normalize("NFC", value).split()))
    candidates = [s for s in statements if "khai mạc" in _text(s) and title in _text(s)]
    if len(candidates) != 1:
        return None
    opening = candidates[0]
    for statement in statements:
        if statement == opening:
            continue
        part = _text(statement)
        if _THEME_LABEL.search(part):
            if not _reconfirms_theme(part, opening):
                return None
            continue
        if re.fullmatch(
                r"(?:ban tổ chức|đại diện ban tổ chức) (?:đã )?(?:bác bỏ|phủ nhận) "
                r"(?:tin đồn|thông tin|tin) (?:về )?(?:giá vé|(?:việc )?lễ hội (?:bị )?hủy)[.!]?", part):
            continue
        if re.search(r"\b(?:khai mạc|bác bỏ|phủ nhận|bác tin|cải chính|đính chính|sai sự thật|"
                     r"hủy|hoãn|chưa|không|tin đồn|rút lại|thu hồi|thay đổi|thay thế|"
                     r"chỉ dành cho|chỉ áp dụng|đổi tên|đổi địa điểm|dời sang|chuyển sang)\b", part):
            return None
    return opening


def _asserts_opening(text, title, year, locality):
    """Bind a reported opening to this edition, outside any quoted theme."""
    if re.search(
            r"\b(?:bác bỏ|phủ nhận|bác tin|bác thông tin|đính chính|cải chính|sai sự thật|"
            r"thất thiệt|tin giả|tin đồn|đồn đoán|đồn đại|nghe nói|rộ tin|được cho là|"
            r"nếu|giả sử|giả định|với điều kiện|miễn là|phụ thuộc vào)\b", text):
        return False
    event = rf"(?:lễ hội |lễ |festival )?{re.escape(title)}(?: (?:năm )?{year})?"
    ceremony = rf"lễ khai mạc (?:của )?{event}"
    occurred = r"(?:đã )?(?:chính thức |long trọng )?diễn ra"
    opening = re.search(
        rf"\b(?:{event} (?:đã )?(?:chính thức |long trọng )?(?:được )?khai mạc"
        rf"|{occurred} {ceremony}|{ceremony} {occurred})\b", text)
    if not opening:
        return False
    if not locality:
        return True
    # A place in the delegation, a second event or its title is not a venue.
    # After the event and date are consumed, require a single locative phrase.
    frame = text[:opening.start()] + " " + text[opening.end():]
    frame = re.sub(r"(?:\bvào )?(?:\b(?:buổi )?(?:sáng|trưa|chiều|tối) )?(?:\bngày )?" + _DATE, " ", frame)
    # A comma-delimited visiting delegation is incidental, never a venue.
    frame = re.sub(r", với sự tham dự của đoàn [\w –-]{1,55}, (?=với |có |mang )", " ", frame)
    frame = re.sub(r"\s+", " ", frame).strip(" ,.")
    frame = re.sub(r"(?:,? (?:với|có|mang))?(?: chủ đề\b.*)?$", "", frame).strip(" ,.")
    return bool(re.fullmatch(
        r"(?:ở|tại) (?:[\w –-]{1,65}(?:, | ở | tại ))?(?:thành phố |tỉnh )?"
        + re.escape(locality), frame))


def _detail_supported(row, match, locality, activity_date):
    """Only an exact reviewed question and its own dated evidence may answer."""
    raw = row.get("value")
    if match["action"] == "khai mạc" and isinstance(raw, str):
        raw = _opening_statement(raw, match["title"])
    text = _text(raw)
    ask = match["ask"]
    if "chủ đề" in ask and text:
        theme = _named_theme(raw)
        text = theme[1] if theme else None
    name = _text(locality.get("name")) if locality else ""
    title = match["title"]
    if (not text or _PLAN.search(text) or not name or _text(row.get("entity")) != name or row.get("related_entity_id")
            or re.search(r"[?？]|\b(?:khi nào|chủ đề gì|ở đâu|tại đâu|tưởng nhớ ai|ý nghĩa gì)\b", text)
            or not all(re.search(r"\b" + re.escape(term) + r"\b", text) for term in (title, name))
            or re.search(r"\b(?:chưa|không|hoãn|hủy|dự định|dự tính|dự trù|đề xuất|sẽ|theo lịch)\b", text)
            or re.search(r"\b(?:có khả năng|có lẽ|có thể|sắp)\b", text)
            or row.get("event_year") not in (None, activity_date.year)
            or row["festival_outcome"]["year"] != activity_date.year):
        return False
    if any(place and place not in text for place in (match["before"], match["place"])):
        return False
    if match["action"] == "khai mạc" and not _asserts_opening(
            text, title, activity_date.year, match["place"] or match["before"]):
        return False
    details = ("làng", "đình", "quảng trường")
    if any(word in ask and not re.search(r"\b" + word + r"\b", text) for word in details):
        return False
    if re.search(r"\b(?:ý nghĩa|kỷ niệm|tưởng nhớ)\b", ask) and not re.search(
            r"\b(?:tưởng nhớ|kỷ niệm|tri ân|tưởng niệm|nhằm|cầu mùa)\b", text):
        return False
    dates = _period(text)[0]
    return dates == {activity_date} and bool(re.search(r"\b(?:ở|tại|làng)\b", text))


def festival_outcome_request(question):
    text = festival_activity_question(question)
    festival_cue = re.search(r"\b(?:lễ hội|kỳ tháng|âm lịch)\b", text)
    activities = _activities(text)
    stage = festival_request(text, explicit_programme_only=True)
    if stage == "ACTUAL_OUTCOME" and (festival_cue or activities):
        return True
    return (not _PLAN.search(text) and not _TRADITION.search(text) and stage != "IN_PROGRESS"
            and bool((activities and (festival_cue or festival_names(question)))
                     or (festival_cue and (_day_activity(text) or (_COVERAGE.search(text) and _LAST_DAY.search(text))))))


def festival_dialogue_scope(question, *, place=""):
    names = festival_names(question)
    if len(names) != 1 or len(question) > 280:
        return None
    # Store only a supplied title and recognized locality, plus bounded period terms.
    period = [match[0] for match in _EDITION_TERM.finditer(festival_activity_question(question))]
    return {"name": next(iter(names)), "place": place, "period": " ".join(period)}


def festival_followup(question, prior, *, explicit_subject=False, explicit_places=()):
    if not isinstance(prior, dict) or not prior.get("name"):
        return question
    text = festival_activity_question(question)
    if not (festival_outcome_request(question) or (not _PLAN.search(text) and not _TRADITION.search(text)
            and (_activities(text) or _day_activity(text) or (_COVERAGE.search(text) and _LAST_DAY.search(text))))):
        return question
    if re.match(r"(?:hãy )?(?:chuyển|đổi) sang\b", _text(question)):
        return question
    place = prior.get("place")
    if explicit_subject and (not explicit_places or set(map(_text, explicit_places)) != {_text(place)}):
        return question
    names = festival_names(question)
    if names and {_text(name) for name in names} != {_text(prior["name"])}:
        return question
    prior_period = prior.get("period") or ""
    days, edition_days, years, months = _period(text)
    _, _, prior_years, prior_months = _period(prior_period)
    # A different explicit period takes precedence. An explicit restatement of
    # the same lunar month can keep its already established year.
    inherited_period = ""
    if not (days or edition_days or years or months):
        inherited_period = prior_period
        if _FIRST_DAY.search(text) or _LAST_DAY.search(text):
            # A preceding activity date can identify the edition without
            # restricting the activity on the newly asked-for first or last day.
            inherited_period = _EDITION_TERM.sub(
                lambda term: "kỳ có ngày " + term[0] if term["day"] and not term["edition_day"] else term[0],
                inherited_period)
    elif months and months == prior_months and not days and not edition_days and not years:
        inherited_period = " ".join(f"năm {year}" for year in sorted(prior_years))
    if names and not inherited_period:
        return question
    subject = "Lễ hội " + prior["name"]
    scope = " ".join(filter(None, (subject, "ở " + place if place else "", inherited_period)))
    return scope + ". " + _REFERENCE.sub("lễ hội", text if text != _text(question) else question)


def _period(text):
    days, edition_days, years, months = set(), set(), set(), set()
    for term in _EDITION_TERM.finditer(text):
        if term["year"]:
            years.add(term["year"])
        elif raw_month := term["edition_month"] or term["lunar_month"]:
            months.add(int(raw_month) if raw_month.isdecimal() else _MONTHS.get(raw_month))
        else:
            raw = term["day"]
            if "/" in raw:
                day, month, year = raw.split("/")
                raw = f"{year}-{int(month):02}-{int(day):02}"
            (edition_days if term["edition_day"] else days).add(_date(raw))
    return days, edition_days, years, months


def _same_period(meta, period, *, start, end):
    days, edition_days, years, months = period
    year = meta.get("year")
    if type(year) is not int or not 1 <= year <= 9999:
        return False
    recorded_month = meta.get("lunar_month")
    lunar_year = _STEMS[(year - 4) % 10] + " " + _BRANCHES[(year - 4) % 12]
    return (years <= {str(year), lunar_year}
            and (not months or type(recorded_month) is int and months == {recorded_month})
            and all(start <= day <= end for day in days | edition_days)
            and (days or edition_days or months or meta.get("one_edition_per_year") is True))


def _approved_answer(row):
    # Resolve the current scope here, even when the module was first
    # imported under an isolated, stopped review.
    from qa.frozen_answer_scope import stopped_reference_answer, stopped_review_enabled

    if (row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or not isinstance(row.get("value"), str) or not row["value"].strip()
            or not isinstance(row.get("entity"), str) or not row["entity"].strip()
            or not has_public_evidence(row)):
        return None
    answer = reviewed_answer(row)
    return stopped_reference_answer(answer) if stopped_review_enabled() else answer


def _combine(answers):
    return {"answer": "\n".join(dict.fromkeys(answer["answer"] for answer in answers)),
            "data_status": "VERIFIED", "confidence": "MEDIUM",
            "sources": list(dict.fromkeys(url for answer in answers for url in answer["sources"])),
            "knowledge_evidence": [row for answer in answers for row in answer["knowledge_evidence"]]}


def _answer_sequence(result, sequence, reports, text):
    gap = "Chưa đủ dữ kiện để xác định thứ tự của hai hoạt động."
    if len(reports) != 2:
        result["answer"] += "\n" + gap
        return
    if any(outcome != "OCCURRED" for items in reports.values() for outcome, _, _ in items):
        # Give the documented outcome, which may only apply at suspension.
        # There is no order of two confirmed occurrences to report here.
        return
    first, second = sequence or {match.lastgroup: match for match in _ACTIVITY.finditer(text)}.values()
    first_dates = {day for _, day, _ in reports[first.lastgroup]}
    second_dates = {day for _, day, _ in reports[second.lastgroup]}
    if max(first_dates) < min(second_dates):
        verdict = "Có. " if sequence else ""
    elif max(second_dates) < min(first_dates):
        first, second = second, first
        verdict = "Không. " if sequence else ""
    else:
        result["answer"] += "\n" + gap
        result["data_status"] = "PARTIAL"
        return
    result["answer"] += (f"\n{verdict}Ngày hoạt động ghi trong các báo cáo cho thấy "
                         f"{first[0]} diễn ra trước {second[0]}.")


_PROFILE_MARKER = re.compile(r"\b(?:lễ hội|ngày hội|festival)\b")
_FESTIVAL_NOTICE = re.compile(
    r"[?？]|\b(?:hủy|huỷ|hoãn|tạm (?:dừng|ngưng)|đình chỉ|dời lịch|lùi lịch|"
    r"(?:dừng|ngừng|ngưng|thôi) (?:việc )?tổ chức|"
    r"đề xuất|dự định|dự thảo|dự trù|sắp(?! (?:xếp|đặt)\b)|sẽ|"
    r"chưa rõ|tin đồn|bác bỏ|phủ nhận|chờ (?:xác nhận|xác minh)|"
    r"(?:thiếu|không đủ|chưa đủ) (?:bằng chứng|căn cứ))\b")
# Match a negated relationship or assertion, not an isolated "không" in
# affirmative expressions such as "không chỉ" or "không gian lễ hội".
_FESTIVAL_DENIAL = re.compile(
    r"\b(?:không|chưa|chẳng) (?:(?:hề|từng|còn|bao giờ|thể|được|thực sự) )*"
    r"(?:phải|là|có|gắn|liên quan|thuộc|ở|tại|diễn ra|tổ chức|khai mạc|"
    r"thu hút|đón|quy tụ|tập hợp|xác nhận|xác minh|kiểm chứng|ghi nhận|khẳng định|nêu|đề cập)\b")


_RECURRING_SEASON = re.compile(
    r"\bthường (?:được )?(?:tổ chức|diễn ra) (?:vào )?cuối (?:tuần|tháng|năm)\b")
_ORIGIN_YEAR = re.compile(r"\btừ năm ([1-9]\d{3})\b")
_ANNUAL_ORIGIN = re.compile(
    r"\btừ năm [1-9]\d{3}(?=, [^.;!?]{1,75}\b(?:hằng|hàng) năm\b)")
# This is an exclusion test, never a calendar parser. Treat ambiguous
# separators and impossible calendar dates as edition data too.
_DATE_SEPARATOR = r"\s*[/.\-\u2010-\u2015\u2212]\s*"
_CALENDAR_STAMP = re.compile(
    rf"\b(?:\d{{1,2}}{_DATE_SEPARATOR}\d{{1,2}}{_DATE_SEPARATOR}[1-9]\d{{3}}"
    rf"|[1-9]\d{{3}}{_DATE_SEPARATOR}\d{{1,2}}{_DATE_SEPARATOR}\d{{1,2}}"
    rf"|\d{{1,2}}\s+tháng\s+\d{{1,2}}(?:\s+năm\s+|\s*,\s*|{_DATE_SEPARATOR}|\s+)[1-9]\d{{3}})\b")
_PROGRAMME_YEAR = re.compile(r"\bnăm [1-9]\d{3}\b")
# A year may occur in a title, an edition label or a partial date. Do
# not require a particular separator or an occurrence verb to spot it.
_PROFILE_YEAR = re.compile(r"(?<!\d)[1-9]\d{3}(?!\d)")
_PUBLICATION_LEAD = re.compile(
    r"^theo (?:tài liệu|ấn phẩm|báo cáo|sách) (?:được )?(?:xuất bản|phát hành|công bố) "
    r"năm (?P<year>[1-9]\d{3})[,;] ")
# Require both a quantity cue and a human unit. A bare “đến 2031”
# or the year in a festival title may precede the word “người”.
_ATTENDANCE_COUNT = re.compile(
    r"\b(?:thu hút|đón(?: tiếp)?|quy tụ|tập hợp|có|với|ghi nhận) "
    r"(?:(?:hơn|gần|khoảng|trên|dưới|(?:lên )?(?:tới|đến)|xấp xỉ) )?"
    r"(?P<count>[1-9]\d{3}) (?:lượt )?"
    r"(?:du khách|khách|khán giả|người|nghệ nhân|nghệ sĩ|diễn viên|vận động viên|đại biểu|tình nguyện viên)\b")
_OCCURRENCE = re.compile(r"\b(?:diễn ra|tổ chức|khai mạc|bế mạc)\b")


def _profile_candidate(text):
    return (_PROFILE_MARKER.search(text) is not None and not _PLAN.search(text)
            and festival_request(_RECURRING_SEASON.sub("", text), explicit_programme_only=True)
            not in {"ANNOUNCED_PROGRAMME", "ACTUAL_OUTCOME", "IN_PROGRESS"})


_LIMITED_NEGATION = re.compile(
    r"\b(?:không diễn ra vào mùa (?:xuân|hạ|hè|thu|đông)|"
    r"không (?:được )?tổ chức (?:ở|tại) (?:cung điện|sân đình|quảng trường|bờ sông) "
    r"mà (?:ở|tại) (?:cung điện|sân đình|quảng trường|bờ sông)|"
    r"không phải là lễ hội (?:cung đình|dân gian) mà là lễ hội (?:cung đình|dân gian))\b")


def _affirmative_example(text, today):
    if _FESTIVAL_NOTICE.search(text) or _CALENDAR_STAMP.search(text):
        return False
    origins = _ORIGIN_YEAR.findall(text)
    if origins:
        # A bare start year cannot establish an occurrence this year.
        if len(origins) != 1 or int(origins[0]) >= today.year:
            return False
        text = _ANNUAL_ORIGIN.sub("", text)
    if _PROGRAMME_YEAR.search(text) and _OCCURRENCE.search(text):
        return False
    # An undated profile cannot establish that this year's edition has
    # happened. Earlier years (such as publication years) prove nothing
    # about occurrence and are never used to assign an event date.
    publication = _PUBLICATION_LEAD.match(text)
    if publication and int(publication["year"]) <= today.year:
        text = text[publication.end():]
    # Compare positions, since the same number can be both a count and a year.
    counts = {match.span("count") for match in _ATTENDANCE_COUNT.finditer(text)}
    if any(match.span() not in counts and int(match[0]) >= today.year
           for match in _PROFILE_YEAR.finditer(text)):
        return False
    # Only an already stated local festival may qualify its season or genre.
    if re.search(r"\b(?:lễ hội|ngày hội|festival)\b[^.;!?]+\b(?:ở|tại|của|gắn với) \w+", text):
        text = _LIMITED_NEGATION.sub("", text)
    return not _FESTIVAL_DENIAL.search(text)


def festival_example_supported(value, *, today=None):
    """Screen local example text only. Source, identity and rights checks remain separate."""
    text = _text(value)
    today = today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    return _profile_candidate(text) and _affirmative_example(text, today)


def cultural_festival_profile(entity, rows, *, today=None):
    today = today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    approved = []
    answers = {}
    for row in rows:
        kind = row.get("festival_evidence_kind")
        value = _text(row.get("value"))
        if (row.get("entity_id") == entity["entity_id"] and _text(row.get("entity")) == _text(entity["name"])
                and row.get("topic_id") == "topic:19" and row.get("domain") == "FESTIVAL"
                and not row.get("festival_outcome") and not row.get("related_entity_id")
                and (kind == "CULTURAL_PROFILE" or kind is None
                     and row.get("verification_scope") == "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY")
                and _profile_candidate(value)
                and (answer := _approved_answer(row))):
            approved.append(row)
            answers[row["knowledge_id"], row["revision"]] = answer
    approved.sort(key=lambda row: (row["knowledge_id"], row["revision"], row["value"]))
    facts, conflicts = collect_facet(approved, lambda row: row["value"], "topic:19")
    # A direct denial must still conflict with an assertion in the same slot.
    # Once reconciled, exclude unsuitable facts together with their citations.
    facts = [fact for fact in facts if _affirmative_example(_text(fact["value"]), today)]
    if not facts:
        return None
    result = _combine([answers[ref["knowledge_id"], ref["revision"]]
                       for fact in facts for ref in fact["claim_revisions"]])
    if conflicts:
        gap = "Các nguồn còn khác nhau về một phần thông tin lễ hội."
        result.update(answer=result["answer"] + "\n" + gap, data_status="PARTIAL",
                      answer_scope_gaps=["thông tin lễ hội còn mâu thuẫn"])
    return result


def festival_outcome(question, *, locality=None, rows=(), today):
    text = festival_activity_question(question)
    names = {_text(name) for name in festival_names(question)}
    detail = edition_detail(question, today=today)
    period = _period(text)
    if detail:
        names = {detail["title"]}
        if detail["year"]:
            period = (set(), set(), {detail["year"]}, set())
    days, edition_days, years, months = period
    first_day, last_day = bool(_FIRST_DAY.search(text)), bool(_LAST_DAY.search(text))
    full_day = bool(_COVERAGE.search(text) and last_day)
    need_period = ((not days and not edition_days and not years) or len(days) > 1
                   or len(edition_days) > 1 or len(months) > 1
                   or len([year for year in years if year.isdecimal()]) > 1
                   or None in days | edition_days or None in months
                   or any(day > today for day in days | edition_days if day)
                   or (not days and not edition_days and re.search(r"\btháng [\w ]{1,15} nhuận\b", text)))
    help_text = ("HDVIA cần báo cáo hoặc thông tin xác nhận sau sự kiện cho từng hoạt động bạn hỏi. "
                 "Lịch dự kiến không xác nhận kết quả thực tế.")
    if len(names) != 1 or need_period:
        missing = [label for label, needed in (("tên lễ hội", len(names) != 1),
                   ("ngày tổ chức hoặc kỳ âm lịch và năm", need_period)) if needed]
        return None, "Bạn có thể cho biết " + " và ".join(missing) + "? " + help_text
    # Keep facts within one identified edition and one locality. Dates identify
    # an edition but by themselves do not establish an activity's occurrence.
    by_edition = defaultdict(lambda: defaultdict(list))
    has_recurring_edition = False
    contradictory_editions = set()
    for row in rows:
        meta = row.get("festival_outcome")
        if (not isinstance(meta, dict) or row.get("domain") != "FESTIVAL_OUTCOME"
                or row.get("topic_id") != "topic:19" or _text(meta.get("name")) not in names
                or meta.get("evidence_kind") != "POST_EVENT_REPORT" or not _text(meta.get("festival_id"))
                or (locality and row.get("entity_id") != locality["entity_id"])):
            continue
        # Remember that this name has more than one edition per year only
        # when a reviewed row explicitly says so.
        if meta.get("one_edition_per_year") is False and _approved_answer(row):
            has_recurring_edition = True
        start, end, activity_date = (_date(meta.get(key)) for key in ("edition_start", "edition_end", "activity_date"))
        reported = _date(meta.get("report_date"))
        if (not start or not end or not activity_date or not start <= activity_date <= end
                or not reported or not activity_date <= reported <= today
                or (not detail and _PLAN.search(_text(row.get("value"))))
                or not _same_period(meta, period, start=start, end=end) or (days and activity_date not in days)
                or (first_day and activity_date != start) or (last_day and activity_date != end)):
            continue
        kind, outcome = meta.get("activity"), meta.get("outcome")
        if (not isinstance(kind, str) or kind not in {*_ACTIVITIES, "OTHER", "LAST_DAY_PROGRAMME"}
                or outcome not in ("OCCURRED", "NOT_STARTED_AT_SUSPENSION", "CANCELED")):
            continue
        if kind == "LAST_DAY_PROGRAMME" and (activity_date != end or meta.get("all_activities_reviewed") is not True):
            continue
        if detail:
            if kind != "OTHER":
                continue
            # An approved cancellation of this activity remains relevant
            # even if the publisher used a different question as the title.
            if outcome != "OCCURRED" and _approved_answer(row):
                contradictory_editions.add((row["entity_id"], meta["festival_id"], start, end, meta["year"]))
            if _text(row.get("question")).rstrip("?.") != detail[0]:
                continue
        if answer := _approved_answer(row):
            if detail and (end > today or not _detail_supported(row, detail, locality, activity_date)):
                return None, help_text
            edition = (row["entity_id"], meta["festival_id"], start, end, meta["year"])
            by_edition[edition][kind].append((outcome, activity_date, answer))
    if contradictory_editions.intersection(by_edition):
        return None, help_text
    if len(by_edition) > 1 or (detail and years and has_recurring_edition):
        return None, "Bạn có thể nêu địa phương và ngày tổ chức cụ thể của kỳ lễ hội cần kiểm tra? " + help_text
    by_activity = next(iter(by_edition.values()), {})
    wanted = {"OTHER"} if detail else {"LAST_DAY_PROGRAMME"} if full_day else _activities(text)
    if not wanted:
        wanted = set(by_activity) - {"LAST_DAY_PROGRAMME"}
    verified = {kind: reports for kind, reports in by_activity.items()
                if kind in wanted and len({outcome for outcome, _, _ in reports}) == 1}
    if detail and verified:
        candidates = verified["OTHER"]
        if (any(outcome != "OCCURRED" for outcome, _, _ in candidates)
                or len({(day, _text(answer["answer"])) for _, day, answer in candidates}) != 1):
            return None, "Chưa đủ chứng cứ thống nhất về chi tiết của kỳ lễ hội bạn hỏi."
    if not verified:
        if years and not months and not days and not edition_days and (has_recurring_edition or not by_edition):
            help_text = "Bạn có thể cho biết ngày tổ chức hoặc kỳ âm lịch của lễ hội? " + help_text
        day_labels = [label for label, asked in (("ngày đầu", first_day), ("ngày cuối", last_day)) if asked]
        day_scope = " vào " + " và ".join(day_labels) if day_labels else ""
        return None, f"Chưa đủ dữ kiện về các hoạt động thực tế{day_scope} của kỳ lễ hội bạn hỏi. " + help_text
    result = _combine([answer for kind in sorted(verified) for _, _, answer in verified[kind]])
    if not full_day and (sequence := _sequence_question(text)) is not None:
        _answer_sequence(result, sequence, verified, text)
    if wanted - verified.keys():
        result["answer"] += "\n" + help_text
        result["data_status"] = "PARTIAL"
    return result, ""
