"""Evidence-neutral structure policy for Vietnamese tourism narration.

These rules arrange already selected facts; they neither discover facts nor
certify a route, an observation, a causal relationship or literary quality.
"""
from answer_focus import request_phrase

VERSION = "1.21-structure"

COACH_ORDER = ("overview", "topic:01", "topic:02", "topic:03", "topic:04",
               "topic:05", "topic:06", "topic:08", "topic:10", "topic:09",
               "topic:15", "topic:17", "topic:18", "topic:19", "topic:20",
               "topic:24", "topic:25", "topic:26", "topic:28", "topic:29",
               "topic:30", "topic:16", "topic:27", "topic:36", "topic:40")
SITE_ORDER = ("overview", "topic:10", "topic:09", "topic:11", "topic:12",
              "topic:16", "topic:27", "topic:21", "topic:22", "topic:15",
              "topic:18", "topic:20", "topic:24", "topic:25", "topic:19",
              "topic:26", "topic:01", "topic:02", "topic:08", "topic:36",
              "topic:40")

COACH_TRANSITIONS = {
    "topic:01": "Trước hết, chúng ta cùng hình dung về không gian địa lý của vùng đất được giới thiệu.",
    "topic:09": "Câu chuyện lịch sử là một phương diện đáng tìm hiểu của vùng đất này.",
    "topic:17": "Một góc nhìn khác là đời sống của con người nơi đây.",
    "topic:18": "Bây giờ, chúng ta cùng tìm hiểu bản sắc văn hóa.",
    "topic:25": "Câu chuyện về nghề truyền thống cũng là một hướng tìm hiểu.",
    "topic:26": "Ẩm thực mở ra một góc nhìn khác về vùng đất được giới thiệu.",
    "topic:28": "Hãy dành ít phút tìm hiểu phương diện kinh tế.",
    "topic:36": "Chúng ta cùng tìm hiểu những điểm tham quan được ghi nhận.",
    "topic:40": "Tiếp theo là những trải nghiệm du lịch được ghi nhận trong tư liệu.",
}
SITE_TRANSITIONS = {
    "topic:09": "Để hiểu chủ đề sâu hơn, chúng ta cùng nhìn lại bối cảnh lịch sử.",
    "topic:16": "Hãy chuyển sự chú ý sang những giá trị di sản đã được ghi nhận.",
    "topic:27": "Một hướng tìm hiểu là chú ý đến các đặc điểm kiến trúc được mô tả.",
    "topic:20": "Tiếp theo, chúng ta cùng tìm hiểu ý nghĩa tín ngưỡng.",
    "topic:22": "Hãy cùng xem xét phương diện nghệ thuật.",
    "topic:36": "Sau đây là những nội dung có thể tìm hiểu thêm khi tham quan.",
}
LEGEND_TRANSITION = "Phần sau thuộc phạm vi truyền thuyết hoặc giai thoại, cần phân biệt với sự kiện lịch sử đã được xác minh."
LEGEND_LABEL = "Đây là truyền thuyết hoặc giai thoại."
ROUTE_SCOPE_PHRASES = ("theo tuyến", "dọc tuyến", "theo hành trình", "cho tuyến", "thuyết minh tuyến")


def guide_mode_request(query):
    if request_phrase(query, "trên xe"):
        return "ON_COACH"
    if request_phrase(query, "tại điểm"):
        return "ON_SITE"
    if request_phrase(query, *ROUTE_SCOPE_PHRASES):
        return "ON_ROUTE"
    return "GENERAL"


def guide_content_class(facet):
    return "FOLKLORE" if facet.split("/", 1)[0] == "topic:24" else "REVIEWED_EVIDENCE"

def guide_output_format(query):
    """Only explicit article-form requests override ordinary spoken scripts."""
    return "ARTICLE" if request_phrase(query,
        "bài viết thuyết minh", "bài thuyết minh dạng bài viết",
        "thuyết minh theo văn phong viết") else "SPOKEN"

def guide_style_cues(query, terms, *, other_terms=()):
    """Separate local explicit inclusion/exclusion, not full grammar analysis.

    Match within punctuation-delimited spans and keep accent-aware matching.
    A nearby negative must be part of a bounded, known directive; "không chỉ"
    is deliberately not interpreted as an exclusion. Contradictory requests
    are flagged by the caller, rather than silently choosing one.
    """
    import re
    from answer_focus import normalized, _fold_word
    negatives=("không", "đừng", "chớ", "tránh", "bỏ", "không cần",
               "không muốn", "không nên", "không thích", "không yêu cầu")
    # A bounded directive grammar rather than an arbitrary token window.
    # Compose verbs, style nouns and degree modifiers in their usual order,
    # including "tránh lối kể ..." and "không viết theo kiểu ...".
    verbs=("", "viết", "kể", "dùng", "sử dụng", "trình bày", "diễn đạt")
    forms=("", "phong cách", "văn phong", "lối kể", "lối viết", "kiểu",
           "theo phong cách", "theo văn phong", "theo lối kể",
           "theo lối viết", "theo kiểu", "theo cách", "giọng văn", "giọng kể",
           "theo giọng văn", "theo giọng kể", "giọng điệu", "theo giọng điệu")
    modifiers=tuple(dict.fromkeys(" ".join(part for part in (verb,form,degree) if part)
                    for verb in verbs for form in forms for degree in ("","quá")))
    def pattern(text):
        return tuple((word,_fold_word(word)) for word in normalized(text).split())
    def matches(actual, expected):
        return len(actual)==len(expected) and all(token in alternatives
                                                  for token,alternatives in zip(actual,expected))
    # Try bounded modifier suffixes, then an explicit negative immediately
    # before that suffix. This avoids a combinatorial product of all prefixes.
    modifier_patterns=[pattern(m) for m in modifiers]
    negative_patterns=[pattern(n) for n in negatives]
    primary={pattern(term) for term in terms}
    patterns=sorted(primary|{pattern(term) for term in other_terms},key=lambda x:(-len(x),x))
    # Negation extends only over a direct coordination of recognized style
    # phrases, never across punctuation, contrast, or a fresh directive.
    # In particular "không chỉ" is still affirmative, and "hãy" resets scope.
    joins=[pattern(word+degree) for word in ("và","hay","hoặc","lẫn","cũng như")
           for degree in (""," quá")]
    positive=negative=False
    for clause in re.split(r"[,;.!?\n:]+", query):
        tokens=normalized(clause).split()
        mentions=[]
        i=0
        while i<len(tokens):
            expected=next((p for p in patterns if matches(tokens[i:i+len(p)],p)),None)
            if expected is None:
                i+=1
                continue
            mentions.append((i,i+len(expected),expected in primary))
            i+=len(expected)
        prior_end=None
        prior_negative=False
        for i,end,is_primary in mentions:
            excluded=False
            for mod in modifier_patterns:
                start=i-len(mod)
                if start<0 or not matches(tokens[start:i],mod):
                    continue
                if any(len(neg)<=start and matches(tokens[start-len(neg):start],neg)
                       for neg in negative_patterns):
                    excluded=True
                    break
            if (not excluded and prior_negative and prior_end is not None
                    and any(matches(tokens[prior_end:i],join) for join in joins)):
                excluded=True
            if is_primary:
                if excluded:
                    negative=True
                else:
                    positive=True
            prior_negative=excluded
            prior_end=end
    return positive,negative


def guide_request_profile(query):
    """Shared bounded delivery cues, separate from entity or language identity.

    No translation, semantic interpretation, or assertion about the audience.
    Multiple explicit durations or output languages remain unresolved.
    """
    import re
    import unicodedata
    q=unicodedata.normalize("NFC",str(query or "")[:8192]).casefold()
    minute_units = {"phút", "phut", "minute", "minutes", "p"}
    unit = r"(phút|phut|minutes?|giây|giay|seconds?|p)(?!\w)"
    matches = re.findall(rf"(?<![\w.,])([+-]?[0-9]{{1,6}})\s*{unit}", q.replace("−", "-"))
    minutes = {int(value) for value, kind in matches if kind in minute_units}
    seconds = {int(value) for value, kind in matches if kind not in minute_units}
    # A range is not a single duration even if the unit appears only once.
    ranged = bool(re.search(rf"(?<!\w)\d+\s*(?:[-–—]|đến|den|to)\s*\d+\s*{unit}", q))
    fractional = bool(re.search(rf"(?<!\w)\d+[.,]\d+\s*{unit}", q))
    invalid = any(not 1 <= v <= 180 for v in minutes) or any(not 1 <= v <= 10800 for v in seconds)
    duration_state = ("REVIEW_REQUIRED" if fractional or ranged or invalid or len(minutes) + len(seconds) > 1
                      else "EXPLICIT" if minutes or seconds else "NOT_SPECIFIED")
    languages=[]
    for code,terms in (
        ("vi",("bằng tiếng việt","in vietnamese")),
        ("en",("bằng tiếng anh","in english")),
        ("fr",("bằng tiếng pháp","in french")),
        ("de",("bằng tiếng đức","in german")),
        ("ja",("bằng tiếng nhật","in japanese")),
        ("ko",("bằng tiếng hàn","in korean")),
        ("zh",("bằng tiếng trung","bằng tiếng hoa","in chinese"))):
        if request_phrase(q,*terms):
            languages.append(code)
    # Explicit listener cues and presentation style are separate from the
    # language of the user's message. Multiple cues require a review rather
    # than choosing whichever is first in a list.
    # Scope this listener phrase before matching style: "cho khách chuyên
    # đề" is a listener target, not a conflicting request for academic prose.
    specialist_listener = bool(re.search(r"\bcho\s+khách\s+chuyên\s+đề\b",q))
    style_query=re.sub(r"\bcho\s+khách\s+chuyên\s+đề\b","cho khách",q) if specialist_listener else q
    audiences=[key for key,terms in (
        ("STUDENTS",("học sinh","sinh viên")),
        ("FAMILY",("gia đình","trẻ em")),
        ("SPECIALIST",("chuyên gia",)),
        ("INTERNATIONAL",("khách quốc tế","khách nước ngoài")),
        ("SENIOR",("người cao tuổi","khách lớn tuổi")))
        if request_phrase(q,*terms) or (key=="SPECIALIST" and specialist_listener)]
    style_groups=(
        ("ACADEMIC",("học thuật","chuyên đề")),
        ("DISCOVERY",("khám phá","tương tác")),
        ("HUMOR",("hài hước",)),
        ("INSPIRATION",("truyền cảm hứng",)),
        ("VIVID",("sinh động","giàu cảm xúc","kể chuyện tự nhiên","bớt máy móc")))
    all_style_terms=tuple(term for _,terms in style_groups for term in terms)
    cues={key:guide_style_cues(style_query,terms,other_terms=all_style_terms) for key,terms in style_groups}
    styles=[key for key,(positive,negative) in cues.items() if positive]
    excluded=[key for key,(positive,negative) in cues.items() if negative]
    conflict=bool(set(styles)&set(excluded)) or len(styles)>1
    return {"audience_candidates":audiences,
            "audience_state":"REVIEW_REQUIRED" if len(audiences)>1 else
                "EXPLICIT" if audiences else "NOT_SPECIFIED",
            "guide_audience":audiences[0] if len(audiences)==1 else "GENERAL",
            "style_candidates":styles,"style_exclusions":excluded,
            "style_state":"REVIEW_REQUIRED" if conflict else
                "EXPLICIT" if styles or excluded else "NOT_SPECIFIED",
            "guide_style":styles[0] if len(styles)==1 and not conflict else "STORY",
            "duration_state":duration_state,
            "duration_minutes":next(iter(minutes), None) if duration_state=="EXPLICIT" else None,
            "duration_seconds":next(iter(seconds), None) if duration_state=="EXPLICIT" else None,
            "output_languages":languages,
            "language_state":"REVIEW_REQUIRED" if len(languages)>1 else
                "EXPLICIT" if languages else "NOT_SPECIFIED",
            "translation_executed":False,"semantic_quality_verified":False}


GUIDE_DEFAULT_MINUTES = 30
GUIDE_ESTIMATED_UNITS_PER_MINUTE = 180

def guide_delivery_profile(query):
    """Apply the 30-minute target only to full spoken scripts.

    Explicit durations, articles, brief requests and ambiguous requests are
    preserved. No claim about actual reading speed is made.
    """
    profile = guide_request_profile(query)
    if guide_output_format(query) != "SPOKEN":
        return profile
    brief = request_phrase(query, "ngắn gọn", "thật ngắn", "tóm tắt", "vài câu", "súc tích", "ngắn thôi")
    if profile["duration_state"] == "NOT_SPECIFIED" and not brief:
        profile.update(duration_state="DEFAULT", duration_minutes=GUIDE_DEFAULT_MINUTES)
    duration=profile.get("duration_seconds") or (profile.get("duration_minutes") or 0)*60
    if 1800<=duration<=3600 and profile["style_state"]=="NOT_SPECIFIED" and (profile["duration_state"]=="EXPLICIT" or request_phrase(query,"chuyên sâu","toàn diện")):
        profile.update(style_state="DEFAULT",guide_style="VIVID")
    return profile

def guide_duration_target(seconds, units):
    """Five-minute and 30–60 minute scripts must reach 90% of budget."""
    if type(seconds) is not int or seconds <= 0 or type(units) is not int or units < 0:
        return None
    budget = seconds * GUIDE_ESTIMATED_UNITS_PER_MINUTE // 60
    minimum = (budget * (90 if seconds == 300 or 1800 <= seconds <= 3600 else 80) + 99) // 100
    return {"target_seconds":seconds, "min_units":minimum, "max_units":budget,
            "estimated_units":units, "missing_units":max(0,minimum-units),
            "state":"BELOW_TARGET" if units < minimum else "OVER_BUDGET" if units > budget else "FIT_ESTIMATE",
            "actual_speaking_time_verified":False}


def guide_topic_order(mode, default_order):
    if mode == "ON_COACH":
        return COACH_ORDER
    if mode == "ON_SITE":
        return SITE_ORDER
    return tuple(default_order)

def guide_default_facets(mode):
    """Only for explicitly broad geographic narration; never replace named facets."""
    if mode == "ON_COACH":
        return ("overview", "topic:01", "topic:09", "topic:17", "topic:18",
                "topic:25", "topic:26", "topic:28", "topic:36")
    if mode == "ON_SITE":
        return ("overview", "topic:10", "topic:09", "topic:16", "topic:27",
                "topic:18", "topic:20", "topic:36")
    return ("overview", "topic:09", "topic:18")

def guide_topic_rank(facet, order):
    # Keep deep facets with their own parent; never use this for retrieval.
    if facet in order:
        return order.index(facet)
    base = facet.split("/", 1)[0]
    return order.index(base) if base in order else len(order)

def guide_transition(facet, label, mode, output_format, default_transitions, *, audience="GENERAL", style="STORY"):
    base = facet.split("/", 1)[0]
    if output_format == "ARTICLE":
        return label + ": " + LEGEND_TRANSITION if base == "topic:24" else label + ":"
    if base == "topic:24":
        return LEGEND_TRANSITION
    # Vary only the connective wording, not the verified facts. These
    # prompts do not assert a causal link, current view or visitor location.
    subject = label.lower()
    if audience == "STUDENTS":
        return ("Các em thử tìm một chi tiết đáng nhớ về " + subject + "."
                if style == "DISCOVERY" else "Các em cùng tìm hiểu về " + subject + ".")
    if audience == "FAMILY":
        if style=="VIVID":
            return {
                "topic:09":"Chúng ta cùng trở lại câu chuyện lịch sử nhé.",
                "topic:18":"Còn về văn hóa, cả nhà có thể tìm hiểu thêm những nét sau.",
                "topic:20":"Một góc nhìn khác là ý nghĩa tín ngưỡng được ghi lại.",
                "topic:27":"Hãy thử chú ý đến những nét kiến trúc trong tư liệu.",
                "topic:25":"Cùng tìm hiểu thêm câu chuyện nghề truyền thống nhé.",
                "topic:26":"Đến phần ẩm thực, cả nhà thử ghi nhớ một nét thú vị.",
                "topic:16":"Một chủ đề đáng khám phá nữa là di sản."
            }.get(base,"Cùng tìm hiểu thêm về "+subject+" nhé.")
        return "Cả gia đình cùng tìm hiểu một góc nhìn về " + subject + " nhé."
    if audience == "SENIOR":
        return "Chúng ta cùng tìm hiểu từng nét về " + subject + "."
    if audience == "SPECIALIST" or style == "ACADEMIC":
        return "Xét về " + subject + ", tư liệu hiện có ghi nhận:"
    if audience == "INTERNATIONAL":
        return "Để hiểu thêm bối cảnh, xin mời quý khách tìm hiểu về " + subject + "."
    if style == "DISCOVERY":
        return "Quý khách thử chú ý xem tư liệu cho biết điều gì về " + subject + "."
    table = COACH_TRANSITIONS if mode == "ON_COACH" else SITE_TRANSITIONS if mode == "ON_SITE" else {}
    return table.get(base, default_transitions.get(base, "Tiếp theo, chúng ta tìm hiểu về " + label.lower() + "."))

def guide_context_bridge(previous_facet, facet, *, audience="GENERAL", style="STORY", output_format="SPOKEN"):
    """Connect two actually rendered topics without asserting a causal link.

    These are rhetorical transitions, not source-backed relationships.
    Keep specialist/legend/audience-specific wording on the existing path.
    """
    if (not previous_facet or output_format!="SPOKEN"
            or audience!="GENERAL" or style not in {"STORY","DISCOVERY","VIVID","INSPIRATION"}):
        return None
    pair=(previous_facet.split("/",1)[0],facet.split("/",1)[0])
    bridges={
        ("topic:09","topic:16"):"Từ bối cảnh lịch sử, hãy chuyển sang chủ đề di sản.",
        ("topic:09","topic:27"):"Sau bối cảnh lịch sử, hãy cùng tìm hiểu những nét kiến trúc.",
        ("topic:09","topic:18"):"Từ câu chuyện lịch sử, chúng ta chuyển sang góc nhìn văn hóa.",
        ("topic:27","topic:18"):"Bên cạnh kiến trúc, văn hóa là một phương diện đáng tìm hiểu.",
        ("topic:18","topic:25"):"Tiếp nối phần văn hóa, xin mời quý khách tìm hiểu về nghề truyền thống.",
        ("topic:18","topic:26"):"Một góc nhìn khác về đời sống văn hóa là câu chuyện ẩm thực.",
        ("topic:25","topic:26"):"Sau câu chuyện nghề truyền thống, chúng ta cùng tìm hiểu ẩm thực.",
        ("topic:16","topic:27"):"Từ phần giới thiệu di sản, hãy chuyển sang các đặc điểm kiến trúc.",
        ("topic:27","topic:20"):"Sau phần kiến trúc, chúng ta cùng tìm hiểu phương diện tín ngưỡng.",
    }
    return bridges.get(pair)


def guide_theme_opening(labels, *, audience="GENERAL", output_format="SPOKEN"):
    """Preview the actual selected topics, not a guessed significance claim."""
    labels=list(dict.fromkeys(label.strip().lower() for label in labels
                            if isinstance(label,str) and label.strip()))
    if not 2<=len(labels)<=5:
        return ""
    if " và " in labels[-1]:
        sequence = ", ".join(labels)
    else:
        sequence = ", ".join(labels[:-1]) + " và " + labels[-1]
    if output_format=="ARTICLE":
        return "Bài viết tập trung vào "+sequence+"."
    if audience=="STUDENTS":
        return "Các em hãy theo dõi lần lượt "+sequence+"."
    if audience=="SPECIALIST":
        return "Nội dung tập trung vào "+sequence+"."
    return "Chúng ta sẽ lần lượt tìm hiểu "+sequence+"."


# A short, evidence-neutral editorial lens for each selected theme. These
# sentences are invitations, not statements about the site or its history.
_STORY_LENSES = {
    "topic:01": "Hãy bắt đầu bằng cách hình dung vùng đất này trên bản đồ.",
    "topic:09": "Thay vì chỉ nhớ từng sự kiện, hãy thử đặt chúng trong bối cảnh lịch sử.",
    "topic:15": "Hãy chú ý cách câu chuyện về con người được ghi lại trong tư liệu.",
    "topic:16": "Hãy nhìn di sản qua những giá trị được tư liệu ghi nhận.",
    "topic:17": "Hãy dành sự chú ý cho câu chuyện của con người và cộng đồng.",
    "topic:18": "Hãy tìm hiểu văn hóa qua những nét đời sống được ghi nhận.",
    "topic:19": "Hãy phân biệt ý nghĩa lễ hội với lịch tổ chức cụ thể.",
    "topic:20": "Hãy tìm hiểu ý nghĩa tín ngưỡng với sự tôn trọng các tập quán.",
    "topic:24": "Hãy lắng nghe chuyện kể dân gian như một phần văn hóa, không phải bằng chứng lịch sử.",
    "topic:25": "Hãy tìm hiểu nghề truyền thống qua câu chuyện của người làm nghề.",
    "topic:26": "Hãy tìm hiểu câu chuyện ẩm thực, không chỉ qua tên món.",
    "topic:27": "Hãy chú ý đến những nét kiến trúc mà tư liệu mô tả.",
    "topic:36": "Hãy tìm hiểu nét riêng của từng điểm được nhắc tới.",
}

def guide_focused_opening(name, sequence, *, mode="GENERAL", audience="GENERAL",
                          style="STORY", output_format="SPOKEN"):
    """A thematic hook only where actual selected facets support its angle.

    This is a rhetorical reading invitation, not a new causal relationship,
    route, current scene, or observation. Keep all other modes unchanged.
    """
    if (style!="VIVID" or audience!="GENERAL" or output_format!="SPOKEN"
            or mode not in {"ON_SITE","ON_COACH","GENERAL"} or not name):
        return ""
    bases=[item["facet"].split("/",1)[0] for item in sequence]
    if bases[:3]==["topic:09","topic:16","topic:27"]:
        # Introduce a short concrete thematic route only if each topic was
        # actually selected. Do not enumerate every label twice.
        return f"Thưa quý khách, hãy bắt đầu câu chuyện về {name} từ lịch sử, rồi tìm hiểu di sản qua những nét kiến trúc trong tư liệu."
    if bases[:2]!=["topic:09","topic:27"]:
        return ""
    labels=list(dict.fromkeys(item["label"].strip().lower() for item in sequence[2:]
                              if isinstance(item.get("label"),str) and item["label"].strip()))
    if len(labels)>3:
        return ""
    extra=(", "+", ".join(labels)) if labels else ""
    return (f"Thưa quý khách, lịch sử không chỉ nằm trong những mốc thời gian. "
            f"Với {name}, ta hãy thử tìm hiểu lịch sử qua kiến trúc{extra}, "
            "dựa trên những tư liệu hiện có.")


def guide_story_opening(name, sequence, *, mode="GENERAL", audience="GENERAL",
                        style="STORY", output_format="SPOKEN"):
    """A voice- and theme-aware opening, based only on actually selected topics.

    No new detail, imagined scene, sensory observation, quote or historical
    attribution is added. The caller checks available duration before using it.
    """
    if (not isinstance(name,str) or not name.strip() or not sequence
            or style not in {"STORY","VIVID","INSPIRATION","DISCOVERY"}
            or audience=="SPECIALIST"):
        return ""
    labels=list(dict.fromkeys(item["label"].strip().lower() for item in sequence
                             if isinstance(item.get("label"),str) and item["label"].strip()))
    if not 1<=len(labels)<=5:
        return ""
    themes=labels[0] if len(labels)==1 else (
        ", ".join(labels) if " và " in labels[-1]
        else ", ".join(labels[:-1])+" và "+labels[-1])
    if output_format=="ARTICLE":
        return f"{name}. Bài viết tìm hiểu {themes} qua các tư liệu hiện có."
    if audience=="FAMILY":
        return f"Cả gia đình mình cùng nghe câu chuyện về {name}, qua {themes} nhé."
    if audience=="STUDENTS":
        return f"Các em thân mến, hãy cùng khám phá {name} qua {themes}. Thử chọn một chi tiết để tìm hiểu thêm."
    if audience=="SENIOR":
        return f"Thưa quý khách, câu chuyện về {name} sẽ lần lượt đi qua {themes}, theo nhịp dễ theo dõi."
    if audience=="INTERNATIONAL":
        return f"Thưa quý khách, chúng ta sẽ tìm hiểu {name} qua {themes}, với cách giải thích dễ theo dõi."
    if mode=="ON_COACH":
        return f"Thưa quý khách, trong hành trình này, xin dành ít phút cho câu chuyện về {name}, qua {themes}."
    if mode=="ON_SITE":
        return f"Thưa quý khách, để hiểu thêm về {name}, ta có thể bắt đầu từ {themes}."
    return f"Thưa quý khách, câu chuyện hôm nay là {name}. Chúng ta sẽ tìm hiểu {themes}."

def guide_story_lens(facet, *, audience="GENERAL", style="STORY", output_format="SPOKEN"):
    """Optional reflective lead; never asserts facts beyond the selected facet."""
    if output_format!="SPOKEN" or style not in {"VIVID","INSPIRATION"} or audience=="SPECIALIST":
        return ""
    return _STORY_LENSES.get(facet.split("/",1)[0],"")


def guide_chronology_prefix(facet, previous_year, year, *, output_format="SPOKEN"):
    """Connect successive selected historical dates without inferring cause."""
    if (output_format!="SPOKEN" or not isinstance(facet,str)
            or facet.split("/",1)[0] not in {"topic:09","topic:11","topic:12"}
            or type(previous_year) is not int or type(year) is not int
            or not 1<=previous_year<year<=9999):
        return ""
    return f"Đến năm {year}:"


def guide_interpretive_cue(facet, roles, *, audience="GENERAL", style="STORY", output_format="SPOKEN"):
    """A rhetorical cue for a single reviewed role, never a new factual claim."""
    if (not isinstance(facet,str) or facet.split("/",1)[0]=="topic:24"
            or not isinstance(roles,list) or len(roles)!=1):
        return ""
    role=roles[0]
    labels={"CAUSE":"nguyên nhân", "PROCESS":"quá trình phát triển",
            "SIGNIFICANCE":"ý nghĩa và giá trị"}
    if not isinstance(role,str) or role not in labels:
        return ""
    label=labels[role]
    if output_format=="ARTICLE":
        return label.capitalize()+":"
    if audience=="STUDENTS" and style=="DISCOVERY":
        return "Các em thử chú ý đến "+label+":"
    if audience=="SPECIALIST" or style=="ACADEMIC":
        return "Về "+label+", tư liệu ghi nhận:"
    return "Cùng tìm hiểu thêm về "+label+":"


def guide_reflection_prompt(label, *, audience="GENERAL", style="STORY", output_format="SPOKEN"):
    """An optional listener prompt, not a newly inferred fact or highlight."""
    if output_format!="SPOKEN" or style not in {"DISCOVERY","VIVID"}:
        return None
    address={"STUDENTS":"các em","FAMILY":"cả gia đình"}.get(audience,"quý khách")
    if style=="VIVID":
        return f"Trong câu chuyện về {label.lower()}, có chi tiết nào {address} muốn tìm hiểu kỹ hơn?"
    return f"Trong phần {label.lower()} vừa chia sẻ, chi tiết nào khiến {address} muốn tìm hiểu thêm?"


def guide_structure_instructions(mode, output_format):
    common = ("Mở bằng một chi tiết hoặc câu hỏi gợi mở đúng tư liệu; nối các ý theo bối cảnh, "
              "con người và giá trị đã được ghi nhận. Không giả trải nghiệm, cảm xúc cá nhân hoặc lời thoại. "
              "Ưu tiên ngôn ngữ cụ thể, dễ hình dung; không viết theo mẫu lặp. "
              "Chỉ sáng tạo cách kể, không sáng tạo dữ kiện; không tự thêm giai thoại, lời trích, "
              "quan hệ nguyên nhân, thứ tự tuyến, hiện vật đang trưng bày hoặc vị trí hiện tại. "
              "Đặt câu đúng ngữ pháp, mỗi đoạn có một ý chính, chuyển ý theo nội dung, tránh lặp, "
              "không thổi phồng và không kéo dài khi thiếu tư liệu. ")
    if output_format == "ARTICLE":
        medium = "Viết theo văn phong bài viết: tiêu đề, mở bài, các đoạn theo chủ đề, kết luận; không dùng lời chào của HDV. "
    else:
        medium = "Viết theo văn phong nói, có mở đầu, chuyển ý, điểm nhấn và lời kết; câu dài ngắn linh hoạt, dễ đọc thành tiếng. "
    if mode == "ON_COACH":
        scope = "Giới thiệu khái quát: địa lý, lịch sử, con người, văn hóa, làng nghề, ẩm thực, kinh tế, du lịch; chỉ dẫn tới điểm tiếp theo nếu tuyến đã được xác minh. "
    elif mode == "ON_SITE":
        scope = "Thuyết minh tại điểm: bối cảnh, diễn biến, kiến trúc, di sản, nghệ thuật, biểu tượng và giá trị; chỉ hướng khách quan sát chi tiết đã có dữ kiện xác nhận. "
    elif mode == "ON_ROUTE":
        scope = "Sắp xếp phần thuyết minh theo các địa danh đã nêu. Chỉ mô tả chặng đường, điểm dừng, vị trí và cảnh quan dọc tuyến khi tư liệu xác minh đúng chặng. "
    else:
        scope = "Chọn bố cục theo chủ đề thực tế được yêu cầu. "
    return common + medium + scope


def guide_render_review(answer, report, evidence):
    """Check rendered paragraphs against selected evidence metadata.

    This detects local composition/trace drift, not factual correctness or
    semantic equivalence. Evidence hashes are observations of selected input,
    not cryptographic signatures or independent verification.
    """
    import re
    from hashlib import sha256
    traces=report.get("rendered_claims")
    gaps=[]
    if not isinstance(answer,str) or not isinstance(traces,list):
        return ["INVALID_RENDER_TRACE"]
    from guide_paragraph_layout import unpack_layout
    try:
        answer, report, layout_valid = unpack_layout(answer, report)
        if not layout_valid:
            gaps.append("PARAGRAPH_LAYOUT_MISMATCH")
    except (ValueError, KeyError, IndexError, TypeError):
        return ["PARAGRAPH_LAYOUT_MISMATCH"]
    traces=report["rendered_claims"]
    def key(row, *, evidence_row=False):
        if not isinstance(row,dict):
            return None
        ids=row.get("claim_ids")
        entity=row.get("entity_id")
        facet=row.get("claim_key" if evidence_row else "facet")
        digest=row.get("value_sha256")
        year=row.get("event_year")
        if (not isinstance(entity,str) or not entity or not isinstance(facet,str) or not facet
                or not isinstance(ids,list) or not ids
                or any(not isinstance(cid,str) or not cid for cid in ids)
                or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest)
                or (year is not None and type(year) is not int)):
            return None
        return entity,facet,tuple(sorted(set(ids))),digest,year
    available=set()
    source_text={}
    source_roles={}
    source_records={}
    if isinstance(evidence,list):
        for row in evidence:
            if isinstance(row,dict) and row.get("status")=="VERIFIED" and row.get("source_urls"):
                k=key(row,evidence_row=True)
                if k is not None:
                    available.add(k)
                    source_records.setdefault(k, []).append(row)
                    roles=row.get("reviewed_aspects",[])
                    source_roles.setdefault(k,[]).append(roles)
                    raw=row.get("fact")
                    if isinstance(raw,str) and raw.strip():
                        source_text.setdefault(k,[]).append(raw)
    if report.get("fact_count")!=len(traces):
        gaps.append("RENDER_COUNT_MISMATCH")
    lines=answer.splitlines()
    from guide_editorial_notes import reading_matches
    if not reading_matches(lines, report):
        gaps.append("EDITORIAL_READING_MISMATCH")
    previous=-1
    rendered=set()
    vivid_bridge_count=0
    for trace_index,trace in enumerate(traces):
        k=key(trace)
        if k is None or k not in available:
            if "RENDER_EVIDENCE_MISMATCH" not in gaps:
                gaps.append("RENDER_EVIDENCE_MISMATCH")
        elif k in rendered:
            if "DUPLICATE_RENDER_TRACE" not in gaps:
                gaps.append("DUPLICATE_RENDER_TRACE")
        else:
            rendered.add(k)
        index=trace.get("answer_line_index") if isinstance(trace,dict) else None
        digest=trace.get("paragraph_sha256") if isinstance(trace,dict) else None
        if (type(index) is not int or not previous<index<len(lines)
                or not isinstance(digest,str)
                or sha256(lines[index].encode("utf-8")).hexdigest()!=digest):
            if "RENDER_PARAGRAPH_MISMATCH" not in gaps:
                gaps.append("RENDER_PARAGRAPH_MISMATCH")
        else:
            previous=index
            # The digest alone cannot detect mutually altered paragraph
            # metadata. Compare the actual source excerpt as well. Long
            # evidence is a bounded prefix, not a full semantic proof.
            if k in available:
                excerpts=source_text.get(k,[])
                operation = trace.get("composition_operation")
                if operation is not None:
                    from guide_composition import render_guide_clause
                    from guide_discourse import render_vivid_clause, render_linked_cause
                    prior=traces[trace_index-1] if trace_index else None
                    pk=key(prior)
                    def trusted_chain_trace(ek):
                        if (ek not in available or not source_roles.get(ek)
                                or not all(roles==source_roles[ek][0] for roles in source_roles[ek])
                                or any(row.get("valid_from") for row in source_records[ek])):
                            return None
                        return {"entity_id":ek[0],"facet":ek[1],"claim_ids":list(ek[2]),
                                "value_sha256":ek[3],"event_year":ek[4],"reviewed_aspects":source_roles[ek][0]}
                    def reconstruct(raw):
                        if operation=="VIVID_REVIEWED_CAUSE_CHAIN":
                            earlier=source_text.get(pk,[])
                            if (report.get("style")!="VIVID" or pk is None or not earlier
                                    or trace.get("causal_chain_from")!=pk[3] or trace.get("vivid_context_bridge") is not None
                                    or not all(sha256(" ".join(item.split()).encode("utf-8")).hexdigest()==pk[3] for item in earlier)):
                                return None
                            return render_linked_cause(earlier[0],raw,
                                previous_trace=trusted_chain_trace(pk),current_trace=trusted_chain_trace(k),
                                output_format=report.get("format"))
                        if trace.get("causal_chain_from") is not None:
                            return None
                        from guide_story_arc import OPERATION as ARC_OPERATION, render_arc_pair
                        if operation==ARC_OPERATION:
                            trusted=trusted_chain_trace(k)
                            pair=render_arc_pair(raw,trusted,report.get("audience"))
                            if (not pair or report.get("format")!="SPOKEN" or report.get("style")!="VIVID"
                                    or not isinstance(report.get("duration_target"),dict)
                                    or report["duration_target"].get("target_seconds")!=300
                                    or not isinstance(report.get("story_arc"),dict)
                                    or trace.get("vivid_context_bridge") is not None
                                    or len(lines)<3 or lines[2]!=pair[0]):
                                return None
                            return ARC_OPERATION,pair[1]
                        if isinstance(operation,str) and operation.startswith("VIVID_"):
                            baseline=(render_vivid_clause(raw,k[1],k[4],output_format=report.get("format"),
                                                       reviewed_aspects=source_roles[k][0],audience=report.get("audience"))
                                    if report.get("style")=="VIVID" and source_roles.get(k)
                                    and all(roles==source_roles[k][0] for roles in source_roles[k]) else None)
                            variant=trace.get("voice_editorial_variant")
                            if variant is not None:
                                from guide_voice_editor import refine_scene, VARIANT
                                from guide_longform import longform_enabled
                                target=report.get("duration_target")
                                delivery=report.get("delivery_request")
                                foreign=bool(isinstance(delivery,dict) and any(code!="vi" for code in delivery.get("output_languages",[])))
                                recent=[]
                                for t in traces[max(0,trace_index-2):trace_index]:
                                    j=t.get("answer_line_index") if isinstance(t,dict) else None
                                    if type(j) is not int or not 0<=j<index: return None
                                    recent.append(lines[j])
                                if variant!=VARIANT or any(row.get("valid_from") for row in source_records[k]): return None
                                eligible=longform_enabled(target.get("target_seconds") if isinstance(target,dict) else None,
                                    report.get("mode"),report.get("format"),report.get("style"),
                                    len({t.get("entity_id") for t in traces if isinstance(t,dict)}),foreign)
                                return refine_scene(raw,k[1],report.get("audience"),baseline,recent,longform=eligible,output_format=report.get("format"))
                            return baseline
                        return render_guide_clause(raw,k[1],k[4])
                    historical=trace.get("historical_object_bridge")
                    historical_valid=historical is None
                    if historical is not None:
                        from guide_narrative_scene import historical_object_bridge
                        matches=[]
                        if (isinstance(historical,dict) and operation=="VIVID_TANGIBLE_HERITAGE_STORY"
                                and report.get("style")=="VIVID" and not trace.get("vivid_context_bridge")
                                and trusted_chain_trace(k) and excerpts):
                            for previous_trace in traces[:trace_index]:
                                previous_key=key(previous_trace)
                                if (previous_key not in available or previous_trace.get("composition_operation")!="VIVID_HISTORICAL_NAME_STORY"
                                        or not trusted_chain_trace(previous_key)):
                                    continue
                                previous_raw=source_text.get(previous_key,[])
                                if not previous_raw or not all(sha256(" ".join(item.split()).encode("utf-8")).hexdigest()==previous_key[3] for item in previous_raw):
                                    continue
                                expected=historical_object_bridge(" ".join(previous_raw[0].split())," ".join(excerpts[0].split()),
                                    earlier_trace=trusted_chain_trace(previous_key),current_trace=trusted_chain_trace(k),output_format=report.get("format"))
                                if expected:
                                    matches.append({"from":previous_key[3],"text":expected})
                        historical_valid=(len(matches)==1 and matches[0]==historical and lines[index].startswith(matches[0]["text"]+" "))
                    bridge=trace.get("vivid_context_bridge")
                    expected_bridge=None
                    if bridge is not None and trace_index>0 and isinstance(traces[trace_index-1],dict):
                        prior=traces[trace_index-1]
                        if (prior.get("entity_id")==k[0] and isinstance(prior.get("facet"),str)
                                and isinstance(operation,str) and operation.startswith("VIVID_")
                                and report.get("style")=="VIVID"):
                            expected_bridge=guide_context_bridge(prior.get("facet"),k[1],
                                audience=report.get("audience"),style=report.get("style"),output_format=report.get("format"))
                    valid_bridge=(bridge is None or (isinstance(bridge,str) and bridge==expected_bridge
                                  and lines[index].startswith(bridge+" ")))
                    if bridge is not None and valid_bridge:
                        vivid_bridge_count+=1
                    display=lines[index][len(bridge)+1:] if bridge is not None and valid_bridge else lines[index]
                    if historical is not None and historical_valid:
                        display=display[len(historical["text"])+1:]
                    valid = historical_valid and valid_bridge and bool(excerpts) and all(
                        sha256(" ".join(raw.split()).encode("utf-8")).hexdigest() == k[3]
                        and reconstruct(raw) == (operation, display) for raw in excerpts)
                    if trace.get("voice_editorial_variant") is not None:
                        from guide_voice_editor import OPERATIONS
                        valid=valid and operation in OPERATIONS
                    if not valid and "SYNTHESIS_RECONSTRUCTION_MISMATCH" not in gaps:
                        gaps.append("SYNTHESIS_RECONSTRUCTION_MISMATCH")
                else:
                    if (trace.get("vivid_context_bridge") is not None or trace.get("causal_chain_from") is not None or trace.get("historical_object_bridge") is not None or trace.get("voice_editorial_variant") is not None) and "SYNTHESIS_RECONSTRUCTION_MISMATCH" not in gaps:
                        gaps.append("SYNTHESIS_RECONSTRUCTION_MISMATCH")
                    valid=bool(excerpts) and all(
                        " ".join(raw.split()) in " ".join(lines[index].split())
                        and (len(raw)>=1200 or sha256(" ".join(raw.split()).encode("utf-8")).hexdigest()==k[3])
                        for raw in excerpts)
                    if not valid and "RENDER_SOURCE_TEXT_MISMATCH" not in gaps:
                        gaps.append("RENDER_SOURCE_TEXT_MISMATCH")
            if k in available and report.get("content_label_policy") == "FOLKLORE_PER_PARAGRAPH_V1":
                content_class = guide_content_class(k[1])
                if trace.get("content_class") != content_class and "CONTENT_CLASS_MISMATCH" not in gaps:
                    gaps.append("CONTENT_CLASS_MISMATCH")
                if content_class == "FOLKLORE":
                    label = "truyền thuyết hoặc giai thoại"
                    at = lines[index].casefold().find(label)
                    if (at < 0 or not excerpts or not all(at < lines[index].find(" ".join(raw.split()))
                                                          for raw in excerpts)):
                        if "FOLKLORE_LABEL_MISMATCH" not in gaps:
                            gaps.append("FOLKLORE_LABEL_MISMATCH")
    if ("vivid_compiled_bridge_count" in report or any(isinstance(t,dict) and "vivid_context_bridge" in t for t in traces)):
        if report.get("vivid_compiled_bridge_count")!=vivid_bridge_count:
            gaps.append("VIVID_BRIDGE_COUNT_MISMATCH")
    from guide_story_arc import OPERATION as ARC_OPERATION, arc_profile
    arc_marker=(len(lines)>2 and (lines[2].startswith(("Thưa quý khách, vì sao ","Cả gia đình thử nghĩ xem, vì sao ",
                         "Các em thử nghĩ xem, vì sao ","Xin bắt đầu bằng một câu hỏi: Vì sao "))))
    if ("story_arc" in report or arc_marker or any(isinstance(t,dict) and t.get("composition_operation")==ARC_OPERATION for t in traces)):
        editorial=report.get("body_editorial")
        n=editorial.get("paragraph_count") if isinstance(editorial,dict) else None
        if (type(n) is not int or n<1 or 2*n>=len(lines)
                or any(not isinstance(t,dict) for t in traces)):
            gaps.append("STORY_ARC_MISMATCH")
        else:
            try:
                rebuilt=arc_profile([lines[2+2*i] for i in range(n)],traces)
                if not rebuilt or rebuilt!=report.get("story_arc"):
                    gaps.append("STORY_ARC_MISMATCH")
            except (TypeError,KeyError,ValueError):
                gaps.append("STORY_ARC_MISMATCH")
    if "discourse_profile" in report:
        from guide_discourse import discourse_profile
        if (any(not isinstance(t,dict) for t in traces)
                or report["discourse_profile"]!=discourse_profile(traces)):
            gaps.append("DISCOURSE_PROFILE_MISMATCH")
    if report.get("synthesis_policy") == "VERIFIED_CLAUSE_RECONSTRUCTION_V1":
        state = report.get("synthesis_state")
        synthesized = sum(bool(r.get("composition_operation")) for r in traces if isinstance(r, dict))
        if (report.get("synthesized_claim_count") != synthesized
                or (state == "CONTROLLED_NARRATIVE" and synthesized != len(traces))
                or (state in {"NO_EVIDENCE", "SOURCE_EXCERPT"} and synthesized)
                or (state == "MIXED_EVIDENCE_DRAFT" and (report.get("style")!="VIVID" or not 0<synthesized<len(traces)))
                or state not in {"NO_EVIDENCE", "SOURCE_EXCERPT", "CONTROLLED_NARRATIVE", "MIXED_EVIDENCE_DRAFT"}):
            gaps.append("SYNTHESIS_STATE_MISMATCH")
        references = report.get("source_reference_trace")
        if not isinstance(references, list):
            gaps.append("SOURCE_REFERENCE_MISMATCH")
        else:
            editorial = report.get("body_editorial")
            body_count = editorial.get("paragraph_count", 0) if isinstance(editorial, dict) else 0
            reference_index = 2 + 2 * body_count if type(body_count) is int else len(lines)
            for ref in references:
                k = key(ref)
                index = ref.get("answer_line_index") if isinstance(ref, dict) else None
                receipts = source_records.get(k, [])
                expected = []
                for receipt in receipts:
                    subject = receipt.get("subject")
                    label = ("Truyền thuyết hoặc giai thoại" if guide_content_class(k[1]) == "FOLKLORE"
                             else receipt.get("guide_facet_label"))
                    raw = receipt.get("fact")
                    if all(isinstance(v, str) and v.strip() for v in (subject, label, raw)):
                        expected.append(f"{subject}. {label}. {' '.join(raw.split())}")
                if (k in rendered or not receipts or type(index) is not int or not reference_index <= index < len(lines)
                        or sha256(lines[index].encode("utf-8")).hexdigest() != ref.get("paragraph_sha256")
                        or len(expected) != len(receipts) or any(text != lines[index] for text in expected)
                        or any(row.get("source_urls") != ref.get("source_urls") for row in receipts)):
                    gaps.append("SOURCE_REFERENCE_MISMATCH")
                    break
                reference_index = index + 1
    if report.get("interpretive_policy")=="REVIEWED_ASPECT_DETAIL_FIRST_V1":
        count=0
        valid=True
        for trace in traces:
            k=key(trace)
            roles=trace.get("reviewed_aspects",[]) if isinstance(trace,dict) else None
            if (not isinstance(roles,list)
                    or roles!=[role for role in ("CAUSE","PROCESS","SIGNIFICANCE") if role in roles]
                    or k not in source_roles or any(expected!=roles for expected in source_roles[k])):
                valid=False
            elif roles:
                count+=1
        if not valid or report.get("rendered_interpretive_fact_count")!=count:
            gaps.append("INTERPRETIVE_TRACE_MISMATCH")
    if report.get("interpretive_cue_policy")=="REVIEWED_ROLE_CUE_V1":
        count=0
        used_cues=set()
        valid=True
        for trace in traces:
            if not isinstance(trace,dict):
                valid=False
                continue
            cue=trace.get("interpretive_cue")
            if cue is None:
                continue
            roles=trace.get("reviewed_aspects",[])
            facet=trace.get("facet")
            idx=trace.get("answer_line_index")
            expected=guide_interpretive_cue(facet,roles,
                audience=report.get("audience"),style=report.get("style"),
                output_format=report.get("format"))
            identity=(trace.get("entity_id"),facet,tuple(roles)) if isinstance(roles,list) and all(isinstance(role,str) for role in roles) and isinstance(facet,str) and isinstance(trace.get("entity_id"),str) else None
            excerpts=source_text.get(key(trace),[])
            if (not identity or identity in used_cues or not expected or cue!=expected
                    or type(idx) is not int or not 0<=idx<len(lines) or not excerpts
                    or not all(expected+" " in lines[idx] and
                               lines[idx].find(expected+" ")<lines[idx].find(" ".join(raw.split()))
                               for raw in excerpts)):
                valid=False
                continue
            used_cues.add(identity)
            count+=1
        if not valid or report.get("interpretive_cue_count")!=count:
            gaps.append("INTERPRETIVE_CUE_MISMATCH")
    if report.get("chronology_link_policy")=="SELECTED_CHRONOLOGY_V1":
        last=None
        count=0
        valid=True
        for trace in traces:
            if not isinstance(trace,dict):
                valid=False
                last=None
                continue
            if "chronology_link_from" in trace:
                idx=trace.get("answer_line_index")
                year=trace.get("event_year")
                prior=trace.get("chronology_link_from")
                prefix=guide_chronology_prefix(trace.get("facet"),prior,year,
                                               output_format=report.get("format"))
                if (not last or last.get("entity_id")!=trace.get("entity_id")
                        or last.get("facet")!=trace.get("facet")
                        or last.get("event_year")!=prior or not prefix
                        or type(idx) is not int or not 0<=idx<len(lines)
                        or not lines[idx].startswith(prefix+" ")):
                    valid=False
                else:
                    count+=1
            last=trace
        if not valid or report.get("chronology_link_count")!=count:
            gaps.append("CHRONOLOGY_LINK_MISMATCH")
    if report.get("body_editorial_policy")=="GUIDE_BODY_EDITORIAL_V1" and report.get("fact_count",0)>0:
        from language_core import guide_editorial_profile
        profile=report.get("body_editorial")
        n=profile.get("paragraph_count") if isinstance(profile,dict) else None
        if (type(n) is not int or n<1 or 2*n+1>=len(lines)
                or any(not lines[2+2*i].strip() or lines[3+2*i] for i in range(n))
                or any(type(r.get("answer_line_index")) is not int
                       or not 2<=r["answer_line_index"]<=2*n or r["answer_line_index"]%2
                       for r in traces if isinstance(r,dict))):
            gaps.append("BODY_EDITORIAL_TRACE_MISMATCH")
        else:
            body=[lines[2+2*i] for i in range(n)]
            actual=guide_editorial_profile(body)
            if (actual!=profile or actual["spoken_units"]!=report.get("spoken_units")
                    or any(not isinstance(r,dict) for r in traces)):
                gaps.append("BODY_EDITORIAL_TRACE_MISMATCH")
    from guide_longform import longform_enabled, chapter_profile
    target=report.get("duration_target")
    target_seconds=target.get("target_seconds") if isinstance(target,dict) else None
    delivery=report.get("delivery_request")
    foreign=bool(isinstance(delivery,dict) and any(code!="vi" for code in delivery.get("output_languages",[])))
    # Only require the profile where the generator could actually use it:
    # multi-subject scripts (including unresolved/unsupported subjects) are
    # deliberately not reordered across destinations.
    facet_gaps=report.get("facet_gaps")
    gap_rows=facet_gaps if isinstance(facet_gaps,list) else []
    scope={t.get("entity_id") for t in [*traces,*gap_rows] if isinstance(t,dict) and isinstance(t.get("entity_id"),str)}
    enabled=bool(traces) and longform_enabled(target_seconds,report.get("mode"),report.get("format"),report.get("style"),len(scope),foreign)
    if enabled or "historical_chapters" in report:
        editorial=report.get("body_editorial")
        n=editorial.get("paragraph_count") if isinstance(editorial,dict) else None
        rebuilt=None
        if enabled and type(n) is int and 1<=n and 2*n+1<len(lines):
            requested_facets=[t.get("facet") for t in [*traces,*gap_rows] if isinstance(t,dict) and isinstance(t.get("facet"),str)]
            rebuilt=chapter_profile([lines[2+2*i] for i in range(n)],traces,
                                    requested_facets=requested_facets,target_seconds=target_seconds)
        if not rebuilt or rebuilt!=report.get("historical_chapters"):
            gaps.append("HISTORICAL_CHAPTER_TRACE_MISMATCH")
    if enabled or "voice_editorial_review" in report:
        from guide_voice_editor import voice_plan
        editorial=report.get("body_editorial")
        n=editorial.get("paragraph_count") if isinstance(editorial,dict) else None
        expected=None
        if enabled and type(n) is int and 1<=n and 2*n+1<len(lines):
            try:
                expected=voice_plan([lines[2+2*i] for i in range(n)],audience=report.get("audience"),include_segments=True)
                expected["segment_count"]=len(expected.pop("segments"))
                expected["refined_claim_count"]=sum(bool(t.get("voice_editorial_variant")) for t in traces if isinstance(t,dict))
            except ValueError:
                expected={"state":"EDITORIAL_REVIEW_REQUIRED","audio_generated":False,"playback_authorized":False}
        if expected is None or expected!=report.get("voice_editorial_review"):
            gaps.append("VOICE_EDITORIAL_TRACE_MISMATCH")
    if report.get("theme_policy")=="SELECTED_TOPIC_SEQUENCE_V1":
        expected=list(dict.fromkeys((r.get("entity_id"),r.get("facet"))
                     for r in traces if isinstance(r,dict)
                     and isinstance(r.get("entity_id"),str) and isinstance(r.get("facet"),str)))
        theme=report.get("theme_sequence")
        actual=[(r.get("entity_id"),r.get("facet")) for r in theme if isinstance(r,dict)] if isinstance(theme,list) else []
        if actual!=expected or not isinstance(theme,list) or len(theme)!=len(expected):
            gaps.append("THEME_SEQUENCE_MISMATCH")
    if report.get("facet_gap_policy")=="GUIDE_FACET_GAPS_V1":
        counts=[report.get(k) for k in ("requested_facets","supported_facets","spoken_facets")]
        rows=report.get("facet_gaps")
        rendered_facets={(r["entity_id"],r["facet"]) for r in traces
                         if isinstance(r,dict) and isinstance(r.get("entity_id"),str)
                         and isinstance(r.get("facet"),str)}
        seen_gaps=set()
        missing=unrendered=0
        valid=isinstance(rows,list)
        if valid:
            for row in rows:
                if not isinstance(row,dict):
                    valid=False
                    break
                entity,facet,reason=(row.get(k) for k in ("entity_id","facet","reason"))
                if (not isinstance(entity,str) or not entity or not isinstance(facet,str)
                        or not facet or (entity,facet) in seen_gaps
                        or (entity,facet) in rendered_facets):
                    valid=False
                    break
                seen_gaps.add((entity,facet))
                if reason=="MISSING_VERIFIED_FACT":
                    missing+=1
                elif reason=="SUPPORTED_NOT_RENDERED":
                    unrendered+=1
                else:
                    valid=False
                    break
        if (not valid or not all(type(v) is int for v in counts)
                or counts[2]!=len(rendered_facets)
                or counts[0]-counts[1]!=missing or counts[1]-counts[2]!=unrendered
                or report.get("unrendered_facets")!=missing+unrendered):
            gaps.append("FACET_GAP_TRACE_MISMATCH")
    return gaps


def guide_source_coverage(report, evidence, render_gaps):
    """Count distinct ledger claim IDs represented in checked paragraphs.

    This is an audit of trace coverage, not FActScore. A record may contain
    several atomic assertions and source quality still needs independent
    verification. Never assign factual precision from these counters.
    """
    def ids(rows, evidence_only=False):
        result=set()
        if not isinstance(rows,list):
            return result
        for row in rows:
            if not isinstance(row,dict) or (evidence_only and
                    (row.get("status")!="VERIFIED" or not row.get("source_urls"))):
                continue
            values=row.get("claim_ids")
            if isinstance(values,list):
                result.update(value for value in values if isinstance(value,str) and value)
        return result
    available=ids(evidence,True)
    rendered=ids(report.get("rendered_claims"))
    matched=available & rendered
    return {"policy":"GUIDE_LEDGER_COVERAGE_NOT_ATOMIC_PRECISION_V1",
            "available_claim_ids":len(available),"rendered_claim_ids":len(rendered),
            "matched_claim_ids":len(matched),"unmatched_claim_ids":len(rendered-available),
            "unrendered_claim_ids":len(available-rendered),
            "selected_trace_review_pass":bool(rendered and matched==rendered and render_gaps==[]),
            "atomic_factual_precision":None,"truth_verified":False,"human_source_review_required":True}


def guide_delivery_review(query, requested, result):
    """Check the delivery contract of a guide script, not its factual truth.

    A proposed script can be useful as a draft without being accepted for
    delivery. Distinguish spoken/article output and coach/site scope; never
    infer quality, actual speaking time, location, or operational readiness.
    """
    if "script" not in requested:
        return None
    import re
    import unicodedata
    q=unicodedata.normalize("NFC",str(query or "")).casefold()
    coach=request_phrase(q,"trên xe")
    site=request_phrase(q,"tại điểm")
    mode = guide_mode_request(q)
    expected_mode = "BOTH_REVIEW_REQUIRED" if coach and site else mode if mode != "GENERAL" else None
    expected_format=guide_output_format(q)
    delivery=guide_delivery_profile(q)
    cognition=result.get("cognition") if isinstance(result,dict) else None
    cognition=cognition if isinstance(cognition,dict) else {}
    report=cognition.get("guide_quality")
    report=report if isinstance(report,dict) else {}
    gaps=[]
    source_coverage=None
    render_gaps=None
    target=None
    if not report:
        gaps.append("GUIDE_TRACE_MISSING")
    else:
        if expected_mode=="BOTH_REVIEW_REQUIRED":
            gaps.append("SEPARATE_COACH_AND_SITE_REQUIRED")
        elif expected_mode and report.get("mode")!=expected_mode:
            gaps.append("DELIVERY_MODE_MISMATCH")
        if report.get("format")!=expected_format:
            gaps.append("DELIVERY_FORMAT_MISMATCH")
        counts=[report.get(k) for k in ("requested_facets","supported_facets","spoken_facets")]
        if not (all(type(v) is int for v in counts) and 0<counts[0] and 0<=counts[2]<=counts[1]<=counts[0]):
            gaps.append("INVALID_FACET_TRACE")
        elif counts[2]<counts[0]:
            gaps.append("REQUESTED_FACETS_NOT_ALL_RENDERED")
        if type(report.get("fact_count")) is not int or report["fact_count"]<=0:
            gaps.append("NO_RENDERED_FACTS")
        if report.get("trace_policy")=="RENDER_EVIDENCE_AND_PARAGRAPH_V1":
            render_gaps=guide_render_review(result.get("answer"),report,result.get("knowledge_evidence"))
            gaps.extend(render_gaps)
            source_coverage=guide_source_coverage(report,result.get("knowledge_evidence"),render_gaps)
    if delivery["audience_state"]=="REVIEW_REQUIRED":
        gaps.append("AUDIENCE_SCOPE_REVIEW")
    elif delivery["audience_state"]=="EXPLICIT" and report.get("audience")!=delivery["guide_audience"]:
        gaps.append("AUDIENCE_MISMATCH")
    if delivery["style_state"]=="REVIEW_REQUIRED":
        gaps.append("STYLE_SCOPE_REVIEW")
    elif delivery["style_state"] in {"EXPLICIT","DEFAULT"} and report.get("style")!=delivery["guide_style"]:
        gaps.append("STYLE_MISMATCH")
    if delivery["duration_state"]=="REVIEW_REQUIRED":
        gaps.append("DURATION_SCOPE_REVIEW")
    elif delivery["duration_state"] in {"EXPLICIT","DEFAULT"}:
        duration_field = "duration_seconds" if delivery["duration_seconds"] is not None else "duration_minutes"
        rendered_delivery = report.get("delivery_request")
        observed = cognition.get(duration_field)
        if duration_field == "duration_seconds" and isinstance(rendered_delivery, dict):
            observed = rendered_delivery.get(duration_field)
        expected_seconds = delivery[duration_field] * (60 if duration_field == "duration_minutes" else 1)
        target = guide_duration_target(expected_seconds, report.get("spoken_units"))
        if expected_format == "SPOKEN" and target != report.get("duration_target"):
            gaps.append("DURATION_TARGET_MISMATCH")
        if observed != delivery[duration_field] or report.get("duration_fit") is not True:
            gaps.append("DURATION_NOT_CONFIRMED")
    if delivery["language_state"]=="REVIEW_REQUIRED":
        gaps.append("OUTPUT_LANGUAGE_SCOPE_REVIEW")
    elif any(code!="vi" for code in delivery["output_languages"]):
        # The local extractive renderer cannot certify foreign-language output.
        gaps.append("OUTPUT_LANGUAGE_NOT_VERIFIED")
    synthesis_state = report.get("synthesis_state")
    from guide_depth_plan import depth_worklist
    # Only checked, matching, long-form evidence traces produce recovery advice.
    # No change to grading or publication authority. QA already retains this
    # delivery review, so the worklist travels with its original answer.
    depth = depth_worklist(report, result.get("subjects") if isinstance(result,dict) else None,
                           target=target, requested_topics=cognition.get("topics") or [], coverage=cognition.get("coverage"), trace_valid=render_gaps == []
                           and expected_format=="SPOKEN" and target==report.get("duration_target")
                           and set(gaps) <= {"DURATION_NOT_CONFIRMED","REQUESTED_FACETS_NOT_ALL_RENDERED","NO_RENDERED_FACTS"})
    return {"state":"DELIVERY_REVIEW_REQUIRED" if gaps else "DRAFT_STRUCTURE_PRESENT",
            "expected_mode":expected_mode,"expected_format":expected_format,
            "synthesis_state": synthesis_state,
            "estimated_composed_duration_fit": report.get("duration_fit") if synthesis_state == "CONTROLLED_NARRATIVE" else None,
            "gaps":gaps,"source_coverage":source_coverage,
            **({"depth_worklist":depth} if depth is not None else {}),
            "independent_editorial_review_required":True,
            "actual_speaking_time_verified":False,"truth_verified":False,
            "execution_authorized":False,"publication_authorized":False}


def speech_markup_draft(paragraphs, *, language="vi-VN"):
    """Pure, bounded SSML interoperability draft; not audio or permission.

    Input must be selected plain-text paragraphs. Do not infer pronunciation,
    emotions, facts or location. User text is escaped by the XML serializer.
    Only a later independent editorial/provider review may approve playback.
    """
    from xml.etree.ElementTree import Element, SubElement, tostring
    from hashlib import sha256
    import re
    if language not in {"vi-VN","en-US","en-GB","fr-FR","ja-JP","ko-KR","zh-CN","de-DE"}:
        raise ValueError("Unsupported speech draft language")
    if (not isinstance(paragraphs,(tuple,list)) or not 1<=len(paragraphs)<=120
            or any(not isinstance(p,str) or not p.strip() for p in paragraphs)
            or sum(len(p) for p in paragraphs)>20000
            or any(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",p) for p in paragraphs)):
        raise ValueError("Invalid speech draft paragraphs")
    root=Element("speak",{"version":"1.0","xmlns":"http://www.w3.org/2001/10/synthesis",
                          "{http://www.w3.org/XML/1998/namespace}lang":language})
    for paragraph in paragraphs:
        SubElement(root,"p").text=paragraph
    markup=tostring(root,encoding="unicode")
    return {"state":"SSML_DRAFT_REVIEW_REQUIRED","language":language,
            "ssml":markup,"sha256":sha256(markup.encode("utf8")).hexdigest(),
            "paragraph_count":len(paragraphs),"audio_generated":False,
            "truth_verified":False,"editorial_review_required":True,
            "provider_activation_authorized":False,"playback_authorized":False,
            "publication_authorized":False}


def speech_segment_drafts(paragraphs, *, language="vi-VN", max_units=120):
    """Prepare ordered SSML chunks for offline delivery trials, not audio.

    Preserve every paragraph and its exact text. Refuse an oversized
    paragraph rather than silently splitting or altering its meaning.
    """
    if type(max_units) is not int or not 20 <= max_units <= 400:
        raise ValueError("Invalid speech chunk limit")
    if (not isinstance(paragraphs,(tuple,list)) or not 1<=len(paragraphs)<=600
            or any(not isinstance(p,str) or not p.strip() for p in paragraphs)
            or sum(len(p) for p in paragraphs)>120000):
        raise ValueError("Invalid speech segmentation input")
    large=len(paragraphs)>120 or sum(len(p) for p in paragraphs)>20000
    if large:
        from hashlib import sha256
        import json
        # Every paragraph is subsequently validated by the existing XML
        # serializer; the ordered source aggregate is a distinct hash scheme.
        digest=sha256(json.dumps([language,list(paragraphs)],ensure_ascii=False,separators=(",",":")).encode("utf8")).hexdigest()
    else:
        digest=speech_markup_draft(paragraphs, language=language)["sha256"]
    chunks, batch, units = [], [], 0
    for paragraph in paragraphs:
        count = len(paragraph.split())
        if count > max_units:
            raise ValueError("Paragraph requires editorial segmentation")
        if batch and (units + count > max_units or len(batch)>=120 or sum(len(p) for p in batch)+len(paragraph)>20000):
            chunks.append(speech_markup_draft(batch, language=language))
            batch, units = [], 0
        batch.append(paragraph)
        units += count
    if batch:
        chunks.append(speech_markup_draft(batch, language=language))
    return {"state": "ORDERED_SPEECH_DRAFT_REVIEW_REQUIRED",
            "source_sha256": digest,
            **({"source_hash_policy":"ORDERED_PARAGRAPHS_JSON_V1"} if large else {}),
            "segments": [{"index": i, **chunk} for i, chunk in enumerate(chunks)],
            "audio_generated": False, "streaming_verified": False,
            "provider_activation_authorized": False, "playback_authorized": False,
            "publication_authorized": False}
