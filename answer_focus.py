"""Review-only Vietnamese answer focus: distinguish requests within an intent.
No semantic proof, publication or source acquisition. Rules produce leads for QA.
"""
import re
import unicodedata
from collections import defaultdict, Counter
from hashlib import sha256

def normalized(text):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFC', str(text or '')).casefold()))


def _fold_word(value):
    return "".join(c for c in unicodedata.normalize("NFD",value)
                   if unicodedata.category(c)!="Mn").replace("đ","d")


def request_phrase(question, *phrases):
    """Literal request cues; accented tokens must match exactly.

    Plain input tokens may match the accent-folded cue. This is not
    entity recognition, grammatical analysis or semantic verification.
    """
    return prepared_phrase_matcher(question)(*phrases)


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
