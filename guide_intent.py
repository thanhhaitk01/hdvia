"""Small supervised Vietnamese intent classifier, run locally without user text retention.

The training samples are editorial paraphrases, not chat logs. Nearest-neighbour
classification is allowed to choose a reading from the existing catalogue only.
No generated prices, itineraries, alerts or claims about service availability.
"""
from collections import Counter
from functools import lru_cache
from math import log, sqrt
import re

from guide_reference import fold

_EXAMPLES = {
    "speech": ("mở lời thế nào khi xe tới", "giới thiệu cho cả đoàn trên xe", "giới thiệu vài nét cho khách",
               "chào đoàn sắp tới vùng đất này", "kể vài điều khi đến đây", "gợi ý lời dẫn về nơi này",
               "quý khách sắp đặt chân tới", "soạn đoạn thuyết minh trên xe", "nói gì khi vừa đến",
               "tôi muốn kể cho du khách nghe về vùng đất này", "giới thiệu điểm đến trước khi xuống xe", "xe sắp tới thì nói gì cho đoàn", "nói gì cho khách trên xe",
               "đoàn sắp đến nên giới thiệu gì", "sắp tới rồi nói sao cho khách dễ hiểu"),
    "overview": ("nơi này có gì hay", "vùng đất này nổi tiếng về điều gì", "cho mình biết đôi nét",
                 "lần đầu ghé có gì đặc biệt", "giới thiệu sơ qua về nơi này", "vài nét tổng quan",
                 "tìm hiểu xem nơi đây có gì nổi bật", "giới thiệu chung về điểm đến"),
    "food": ("đến đây ăn gì", "đặc sản địa phương nào đáng thử", "ở đây có món gì ngon",
             "khách hỏi những món ăn đặc trưng", "kể vài món ngon nổi tiếng", "ẩm thực vùng này có gì"),
    "history": ("kể về lịch sử nơi đây", "giới thiệu lịch sử của vùng đất này", "lịch sử địa phương có gì",
                "mình muốn tìm hiểu chút về lịch sử", "tóm lược lịch sử hình thành"),
    "culture": ("văn hóa ở đây có gì đặc biệt", "giới thiệu văn hóa địa phương", "nét văn hoá đặc trưng",
                "kể chuyện văn hóa cho du khách", "văn hóa vùng này có gì hay"),
    "other": ("làm sao tới đây", "xe chạy thế nào", "nên đi đường nào", "đoàn nên ở đâu",
              "đường đến điểm này", "sắp tới trễ", "xuống xe ở chỗ nào", "nên đi lúc nào",
              "khách muốn nghỉ", "lời nhắc giờ đón", "lịch xe có gì thay đổi", "ở đây có an toàn không")
}
_PROMPT = {"speech":"Thuyết minh về ", "overview":"Giới thiệu ", "food":"Ẩm thực của ",
           "history":"Lịch sử của ", "culture":"Văn hóa của "}
_SKIP = re.compile(r"\d|\b(?:chuyen bay|lu|bao|mua|du bao|thoi tiet|ngap|sat lo|benh|di ung|tai nan|"
                   r"chay|nguy hiem|khuyen cao|canh bao|nghi|an toan|cau cuu|gia|ve vao|lich trinh|"
                   r"khoang cach|xe lan|nguoi gia|di bo|gio|hom nay|ngay mai|hien tai|mo cua|dong cua|"
                   r"dat cho|thue|xe dien|nha hang|khach san|so sanh|khong|dung|tieng anh|dich sang|"
                   r"mon chay|an chay|an kieng|luu y|nguon goc|dieu kien|phap ly|thuoc tinh|bien gioi|"
                   r"bao nhieu|quoc lo|giao thong|duong di|di dau|dia chi|o dau|han che|so luong|ben xe|"
                   r"gan|duong|bi thuong|sap gio|sap tre|ruou|bia hoi|thuoc la|tau|thuyen|phut|tinh hinh|khi nao|khoang bao lau|thang|nam nao|su kien|diem don)\b")
_STOP=set("toi toi minh ve cho nhe nho voi tai giup cua nhi o se ban hay da mot rat xin nha vui long em anh nhe".split())


def _tokens(text):
    return ' '.join(re.findall('[a-z0-9]+',fold(text)))


def _features(text):
    tokens=[t for t in _tokens(text).split() if t not in _STOP]
    return set(tokens)|{a+'_'+b for a,b in zip(tokens,tokens[1:])}


@lru_cache(maxsize=1)
def _fit():
    rows=[(label,_features(s)) for label,examples in _EXAMPLES.items() for s in examples]
    df=Counter(x for _,doc in rows for x in doc)
    weights={x:(1+log((1+len(rows))/(1+n)))**2 for x,n in df.items()}
    return [(k,v,sqrt(sum(weights[x] for x in v))) for k,v in rows],weights


def classify(text):
    rows,w=_fit()
    features=_features(text)
    if not features or len({x for x in features if '_' not in x and x not in w})>2:
        return
    length=sqrt(sum(w.get(x,8) for x in features))
    scored=sorted(((sum(w[x] for x in (f & features))/(length*norm),label)
                   for label,f,norm in rows),reverse=True)
    votes=Counter()
    for score,label in scored[:5]:
        votes[label]+=score**2
    top=votes.most_common(2)
    if (not top or top[0][0]=="other" or scored[0][0]<.34 or
            (len(top)>1 and top[0][1]<1.45*top[1][1])):
        return
    return top[0][0]


@lru_cache(maxsize=1)
def _catalogue():
    from guide_vietnam import _index
    places,hubs,names=_index()
    keys={_tokens(alias):name for alias,name in names.items() if name in hubs or name in places}
    return keys,re.compile(r"\b(?:"+"|".join(map(re.escape,sorted(keys,key=len,reverse=True)))+r")\b")


def natural_reference(message):
    if not isinstance(message,str) or not 8<=len(message)<=210:
        return
    q=_tokens(message)
    keys,pattern=_catalogue()
    names={keys[m[0]] for m in pattern.finditer(q)}
    if len(names)!=1:
        return
    name=next(iter(names))
    rest=pattern.sub(' ',q)
    if _SKIP.search(rest):
        return
    topic=classify(rest)
    if topic not in _PROMPT:
        return
    if topic in {"speech","overview"} and re.search(r"\b(?:mon|quan an|lich su|van hoa|dia ly|dan so|le hoi|kien truc|dac san|am thuc|tac gia|ton giao|thanh lap|tieng gi|dan toc|nghe truyen thong)\b",rest):
        return
    if topic=="speech" and not re.search(r"\b(?:gioi thieu|noi|ke|thuyet minh|loi dan|mo loi|chao doan)\b",rest):
        return
    if topic=="food" and not re.search(r"\b(?:mon|am thuc|dac san|an gi)\b",rest):
        return
    from guide_vietnam import reference
    result=reference(_PROMPT[topic]+name)
    if result and result.get("guide_sources") and result.get("answer"):
        return result


def official_visit_check(message):
    if not isinstance(message,str) or len(message)>210:
        return
    q=' '.join(re.findall(r"[\w]+",message.lower()))
    if (not re.search(r"\b(?:lăng bác|lăng chủ tịch hồ chí minh|lăng hồ chủ tịch)\b",q)
            or not re.search(r"\b(?:viếng|lịch|mở cửa|đóng cửa|đón khách|mấy giờ|giờ mở|tạm dừng)\b",q)
            or re.search(r"\b(?:nguy hiểm|cấp cứu|bão|ngập|sạt lở|mưa|thời tiết|cháy|tai nạn|giá vé|lịch trình|thuyết minh)\b",q)):
        return
    url="https://btllang.mod.gov.vn/"
    return {"ok":True, "intent":"CURRENT_STATUS", "field_task":"SERVICE_CHECK", "data_status":"UNKNOWN",
            "answer":("Mình chưa xác nhận được lịch viếng Lăng Chủ tịch Hồ Chí Minh cho buổi đoàn định đến. "
                      "Trước khi đưa khách đi, mở trang Bộ Tư lệnh Lăng " + url +
                      " và xem mục Thông báo tổ chức lễ viếng. Kiểm tra ngày, giờ tiếp nhận và thông báo tạm dừng hoặc tu bổ. "
                      "Nếu lịch chưa rõ, liên hệ Ban Tổ chức lễ viếng theo thông tin trên trang."),
            "places":[],"days":[],"subjects":[],"guide_sources":[url]}
