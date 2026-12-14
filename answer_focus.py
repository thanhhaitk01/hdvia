"""Review-only Vietnamese answer focus: distinguish requests within an intent.
No semantic proof, publication or source acquisition. Rules produce leads for QA.
"""
import re
import unicodedata
from collections import defaultdict, Counter
from hashlib import sha256

def normalized(text):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFC', str(text or '')).casefold()))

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

def question_focus(question, intent):
    q=normalized(question)
    for focus, pattern, requirements in RULES.get(intent, ()):
        if re.search(r'\b(?:'+pattern+r')\b', q):
            return {'focus':focus,'requirements':list(requirements),'policy':'REVIEW_ONLY'}
    return {'focus':'OVERVIEW','requirements':[],'policy':'REVIEW_ONLY'}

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


def explicit_focus_gap(question, intent):
    """A narrow request requires its own reviewed explanatory evidence.

    This is a conservative gap policy for the general lookup/fallback path,
    not a lexical proof that a paragraph answers the specific question.
    Existing specialist explanation, FAQ and operational routes are separate.
    """
    q = normalized(question)
    if intent == "ARCHITECTURE" and re.search(
            r"\b(?:dễ bị hiểu sai|dễ hiểu sai|hay nhầm|dễ nhầm lẫn)\b", q):
        return "chi tiết kiến trúc dễ bị hiểu sai và cách giải thích chính xác"
    return None


def focus_gap_notice(gap):
    return ("Những dữ kiện về chủ đề này chỉ cung cấp thông tin nền; "
            "chưa đủ căn cứ để giải thích cụ thể " + gap + ".")
