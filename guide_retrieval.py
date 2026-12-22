"""Small offline TF-IDF index for questions about a specifically named attraction.
Only select editorial paragraphs. Never use lexical similarity for current facts,
new claims, food restrictions, people, logistics, or ambiguous identities.
"""
from collections import Counter
from functools import lru_cache
from math import log, sqrt
import re

from guide_reference import fold

# The descriptors describe evidence in the site note. Generic city paragraphs
# are deliberately excluded, even if a city shares words with the site.
_TOPICS = {
    "Đoan Môn": "cửa giữa cửa bên cổng lối đi trục biển đá điện kính thiên",
    "Hang Đầu Gỗ": "hình thành thành tạo tạo nên nguồn gốc hang động đá vôi địa chất nước mưa hòa tan",
    "Địa đạo Vịnh Mốc": "ba tầng cấu trúc hầm làng dưới đất cuộc sống sinh hoạt tránh bom",
    "Bảo tàng Chứng tích Chiến tranh": "khởi đầu ra đời tiền thân nhà trưng bày",
    "Chợ nổi Cái Răng": "cây bẹo treo hàng nông sản buôn bán ghe sào quảng cáo",
    "Văn Miếu – Quốc Tử Giám": "bia tiến sĩ khắc tên quê quán thi đỗ giếng",
    "Dinh Độc Lập": "thiết kế kiến trúc kiến trúc sư rèm đá trúc",
    "Thác Bản Giốc": "dòng sông tên sông trên sông nào",
    "Tháp Bà Ponagar": "vị trí cửa sông ngọn đồi sông nào",
    "Cầu Rồng": "dáng rồng tạo hình tên gọi hình dạng",
    "Chùa Cầu": "tên gọi kết hợp chùa kiến trúc cầu Nhật Bản",
    "Tràng An": "tham quan bằng gì phương tiện ngồi đò thuyền xuyên hang",
    "Đồng Tháp": "món sen ngó sen hạt sen củ sen ẩm thực chế biến món ăn",
}
_LOTUS = ("Tại Đồng Tháp, hãy kể với khách về những phần khác nhau của cây sen. "
          "Ngó sen có thể trộn gỏi, hạt sen nấu chè, còn củ sen dùng nấu canh. "
          "Khi mời khách thử, có thể hỏi họ nhận ra phần nào của cây sen trong món ăn.",
          "https://dongthap.gov.vn/web/svhttdldt/tin-tuc/chi-tiet?id=3949493")
_REJECT = re.compile(r"\d|\b(?:ve vao|gia|ve tham quan|thoi tiet|gio|ngay|nam|mua lu|bao|du bao|dang|hien nay|"
                     r"mo cua|dong cua|cho phep|an toan|thue|duong di|tai nan|di ung|benh|cam|tranh|lich trinh|"
                     r"xe lan|khuyet tat|chay|chuyen tau|thuoc tinh|dien tich|bao xa|bao lau|so sanh|mien phi)\b")
_FILL = re.compile(r"\b(?:khach tren xe|tren xe|tai diem|huong dan vien|cho doan|cho khach|toi muon|toi can|"
                   r"giai thich|gioi thieu|ke chuyen|noi ve|cho toi|giup toi|nhu the nao|the nao|ra sao|"
                   r"vi sao|tai sao|biet them|cho biet|thu vi|nay|khach|muon|giup|hoi|hieu|ke|noi|"
                   r"bang cach nao|duoc|lam|la|gi|nao|co|ve|cua|tu|de|o|tai|do|nhi|nhe|voi|trong|noi|rat)\b")


def _features(words):
    return set(words) | {a + '_' + b for a,b in zip(words,words[1:])}


@lru_cache(maxsize=1)
def _index():
    rows = {k: _features(fold(s).split()) for k,s in _TOPICS.items()}
    df = Counter(f for row in rows.values() for f in row)
    return rows,{f: 1+log((1+len(rows))/(1+n)) for f,n in df.items()}


def retrieve(message, sites):
    if not isinstance(message,str) or len(message) > 190:
        return
    q = " ".join(re.findall("[a-z0-9]+", fold(message)))
    if not q or _REJECT.search(q):
        return
    names = [k for k in _TOPICS if ' '+' '.join(re.findall('[a-z0-9]+',fold(k)))+' ' in ' '+q+' ']
    if len(names)!=1:
        return
    name = names[0]
    label = ' '.join(re.findall('[a-z0-9]+',fold(name)))
    q = q.removesuffix(' khong')
    if ' khong ' in ' '+q+' ':
        return
    words = _FILL.sub(' ', q.replace(label,' ')).split()
    if name=="Đồng Tháp":
        if "sen" not in words or not set(words).intersection({"mon","an","am","bien","san"}):
            return
        text,source = _LOTUS
    else:
        if name not in sites:
            return
        _,text,source = sites[name]
    rows,idf=_index()
    features = _features(words)
    if not features or len(set(words) - rows[name]) > 1:
        return
    norm = sqrt(sum(idf.get(f,4)**2 for f in features))
    def score(row):
        return sum(idf[f]**2 for f in row & features) / (norm*sqrt(sum(idf[f]**2 for f in row)))
    ranking = sorted(((score(doc),key) for key,doc in rows.items()),reverse=True)
    best,top = ranking[0]
    if top != name or best < 0.24 or best-ranking[1][0]<0.12:
        return
    return {"intent":"FOOD" if name=="Đồng Tháp" else "DESTINATION", "field_task":"SITE_REFERENCE",
            "subjects":[{"entity_type":"PLACE","name":name}], "specific_site":name in sites,
            "answer":text, "guide_sources":[source], "guide_choices":[],
            "reference_scope":{"name":name, "vietnam_topic":"FOOD" if name=="Đồng Tháp" else "DESTINATION"}}
