"""Small offline TF-IDF index for questions about a specifically named attraction.
Only select editorial paragraphs. Never use lexical similarity for current facts,
new claims, food restrictions, people, logistics, or ambiguous identities.
"""
from collections import Counter
from functools import lru_cache
from math import log, sqrt
import re
import unicodedata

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
    if re.search(r"\b(?:doan mon|vinh moc|dinh doc lap)\b", q):
        # Folding obscures vé / về and sóng / sống. Keep ticket, permission and
        # access questions out of both the observation and similarity paths.
        if (re.search(r"\b(?:vé|sóng)\b", unicodedata.normalize("NFC", message).casefold())
                or _REJECT.search(q.replace("gia dinh", " "))
                or re.search(r"\b(?:khi nao|luc nao|co duoc|co cho|cho phep|duoc vao|co the|ban ve|"
                             r"cho vao|chi phi|mien ve|con song|dang song|o day khong)\b", q)
                or q.endswith(" duoc khong") and not q.endswith(" song duoc khong")):
            return
        if observation := _observation(q, sites):
            return observation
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


# These paragraphs answer one facet each. Accept paraphrases, but require
# every non-conversational phrase to be covered by the same source.
_TOPIC_REFERENCES = {
    "banh gai tu tru": (
        "Bánh gai Tứ Trụ", "FOOD", "FOOD",
        "Quý khách thử nhìn lớp vỏ sẫm màu của bánh gai Tứ Trụ. Người làm bánh kết hợp lá gai với bột nếp. "
        "Lá gai tạo màu sẫm cho vỏ, còn nếp góp phần làm nên độ dẻo của bánh.",
        "https://csdl.vietnamtourism.gov.vn/shop/?item=656",
        r"thanh hoa|xu thanh|lop vo|vo banh|vo|banh|sam mau|mau|den|sam|la gai|bot nep|nep|"
        r"lam tu|lam bang|do dau|vi dau|giup|tao nen|tao|gi ma|ay|lai|vi|do|tu|bang",
    ),
    "cay beo": (
        "Chợ nổi Cái Răng", "DESTINATION", "PLACE",
        "Ở chợ nổi Cái Răng, quý khách thử tìm một cây sào có treo trái cây trên mũi ghe. Đó là cây bẹo. "
        "Người bán treo hàng mẫu lên cao để người mua từ xa nhìn qua mặt sông đã biết ghe ấy bán gì.",
        "https://csdl.vietnamtourism.gov.vn/dest/?item=545",
        r"can tho|cho noi|cai rang|ghe|sao|hang mau|nong san|trai cay|hang hoa|hang|"
        r"vai tro|tac dung|cong dung|dung de|de lam|lam|treo|len|tren|ban|nhan ra|tu xa",
    ),
    "cau rong": (
        "Cầu Rồng", "DESTINATION", "PLACE",
        "Hãy hình dung một con rồng khổng lồ vươn ra biển. Ở Đà Nẵng, thân rồng chính là phần "
        "uốn lượn dọc theo Cầu Rồng bắc qua sông Hàn. Nhìn từ bên bờ sông, quý khách sẽ thấy đầu rồng ngẩng cao về phía biển.",
        "https://danang.gov.vn/vi/w/toan-canh-cau-rong-tu-tren-cao-i",
        r"da nang|song han|net rieng|net doc dao|dac biet|dac sac|noi bat|thu vi|an tuong|"
        r"thiet ke|kien truc|tao hinh|hinh dang|hinh thu|hinh anh|hinh con gi|mo ta|hinh dung|"
        r"dang ve|trong giong|trong ra sao|trong the nao|dau rong|huong ve dau|quay ve dau|"
        r"cay cau|diem|net|dac diem|dac trung|nhin tu xa|nhin tu bo song",
    ),
    "mi quang": (
        "Mì Quảng", "FOOD", "FOOD",
        "Điểm khác dễ thấy là lượng nước dùng. Mì Quảng thường chỉ chan xâm xấp một ít nước nhưn "
        "đậm đà. Khi trộn, nước nhưn bám vào từng sợi mì, còn với nhiều món mì nước, sợi mì ngập trong nước dùng.",
        "https://danang.nssc.gov.vn/mi-quang/",
        r"xu quang|da nang|quang nam|mi nuoc|nuoc dung|nuoc leo|nuoc nhan|nuoc nhun|"
        r"thong thuong|binh thuong|mon nuoc|mon mi|xam xap|dac trung|dac diem|"
        r"khac biet|dac biet|khac|so voi|nhat la|diem|phan|to|bat|mon|nuoc|chan|it|nhieu|"
        r"ngap|mat mi|soi mi|vay|it nuoc|dam da|dam vi|cach an|tron|thuong",
    ),
    "cong chieng": (
        "Cồng chiêng Tây Nguyên", "CULTURE", "CULTURE",
        "Ở Tây Nguyên, mỗi người trong một đội cồng chiêng có thể chơi một chiếc khác nhau. "
        "Khi cùng hòa nhịp trong nghi lễ cầu phúc cho lúa, họ cùng gửi gắm ước mong của buôn làng. "
        "Với nhiều cộng đồng, tiếng cồng chiêng còn là cách con người trò chuyện với thần linh.",
        "https://ich.unesco.org/en/RL/space-of-gong-culture-00120",
        r"tay nguyen|khong gian van hoa|van hoa|buon lang|cong dong|doi song|sinh hoat|"
        r"tinh than|tam linh|nghi le|le hoi|vai tro|y nghia|quan trong|gan ket|"
        r"tieng|am thanh|am nhac|nhac cu|doi voi|truyen thong|nhung dip nao|dip nao|"
        r"khi nao|vang len|danh|choi|nguoi dan|ba con|dan lang|cac dan toc|gop phan|nhu nao",
    ),
}
_PRESENTATION = re.compile(
    r"\b(?:minh|toi|em|ban|hay|giup|vui long|sap|dan doan|dua doan|di tham|len|ve|"
    r"du khach|khach|ca doan|doan|hoc sinh|thieu nhi|tre em|cac em|cac be|"
    r"hoi|thac mac|giai thich|gioi thieu|noi sao|ke sao|ke|noi|thuyet minh|tom tat|"
    r"ngan gon|ngan|that|de hieu|de hinh dung|de nho|hieu|biet|hinh dung|"
    r"cho|de|ve|tai|o|cua|trong|co|la|gi|mot|vai|the nao|nhu the nao|ra sao|"
    r"vi sao|tai sao|nao|voi|va|thi|the|nhi|nhe|nha|a|tren xe|tai diem|cho biet|"
    r"muon|can|nen|duoc|dieu|phai|khi|thuong|vao)\b")
_ALLOWED_DETAILS = {key: re.compile(r"\b(?:" + row[-1] + r")\b") for key,row in _TOPIC_REFERENCES.items()}


# Aliases and supported visual details for an existing site card. Every other
# word must be a presentation cue, never an inferred date, fee or identity.
_OBSERVATIONS = {
    "Đoan Môn": (
        r"doan mon", r"quan sat|nhin|chu y|truc chinh|truc than dao|cua giua|loi di|cot co|dien kinh thien",
        r"hoang thanh(?: thang long)?|ha noi|cong|cua ben|dem|cac cua|bien da",
    ),
    "Địa đạo Vịnh Mốc": (
        r"(?:dia dao )?vinh moc", r"(?:ca |ngoi )?lang|sinh hoat|cuoc song|sinh song|gia dinh|song",
        r"quang tri|duoi long dat|trong long dat|duoi dat|duoi ham|ham|duong ham|dia dao|"
        r"nguoi ta|nguoi dan|goi day|goi|nay|tung|cac|ba tang|cho o",
    ),
    "Dinh Độc Lập": (
        r"dinh doc lap", r"mat ngoai|mat tien|kien truc|rem (?:hoa )?da|(?:dot|cay) truc",
        r"sai gon|thanh pho ho chi minh|tp hcm|tp ho chi minh|goi (?:len )?(?:hinh anh|hinh dang)|"
        r"tang hai|buc rem|anh sang|nhin|quan sat|chu y|cua so|mo phong",
    ),
}
_OBSERVE_FRAME = re.compile(
    r"\b(?:dung truoc|dung o|dung tai|dung chan|truoc|dau tien|lam sao|chi tiet|diem nao|"
    r"cau chuyen|nhin vao|nhin len|tren|moi|den|nhung|nay|day)\b"
)


def _observation(q, sites):
    for name, (alias, detail, context) in _OBSERVATIONS.items():
        subject = re.search(r"\b" + alias + r"\b", q)
        if not subject or name not in sites:
            continue
        if name == "Địa đạo Vịnh Mốc" and not re.search(r"\b(?:dia dao|ham|duoi dat|long dat|lang)\b", q):
            return
        if not re.search(r"\b(?:" + detail + r")\b", q):
            return
        rest = q[:subject.start()] + " " + q[subject.end():]
        rest = re.sub(r"\b(?:" + detail + "|" + context + r")\b", " ", rest.removesuffix(" khong"))
        if _PRESENTATION.sub(" ", _OBSERVE_FRAME.sub(" ", rest)).strip():
            return
        _, text, url = sites[name]
        sources = [url]
        if name == "Địa đạo Vịnh Mốc":
            # Family quarters described separately by the provincial culture department.
            text += " Dọc hai bên đường hầm, người dân khoét những ô nhỏ vào vách để từng gia đình ăn ở và sinh hoạt."
            sources.append("https://svhttdl.quangtri.gov.vn/chi-tiet/-/view-article/1/1657163147362/1695798148499")
        elif name == "Dinh Độc Lập":
            text = "Chi tiết nên tìm là rèm hoa đá. " + text
        if re.search(r"\b(?:hoc sinh|cac em|thieu nhi|tre em|cac be)\b", q):
            text = "Các em thử hình dung nhé. " + text.replace("quý khách", "các em")
        return {"intent": "DESTINATION", "field_task": "SITE_REFERENCE", "specific_site": True,
                "subjects": [{"entity_type": "PLACE", "name": name}],
                "answer": text, "guide_sources": sources, "guide_choices": [],
                "reference_scope": {"name": name, "vietnam_topic": "DESTINATION"}}


def topic_reference(message):
    """Explain an identified subject within a single documented editorial scope."""
    if not isinstance(message, str) or not 3 <= len(message) <= 240:
        return
    q = fold(message)
    if re.search(r"[^a-z ,.:!?…“”'’‘–—\-()\u0022]", q):
        return
    q = " ".join(re.findall("[a-z]+", q))
    keys = [key for key in _TOPIC_REFERENCES if f" {key} " in f" {q} "]
    if len(keys) != 1 or re.search(r"\b(?:di ung|an toan|duong di|khong the|lich|gia|dau bung|benh|canh bao)\b", q):
        return
    key = keys[0]
    if key != "cong chieng" and re.search(r"\b(?:khi nao|luc nao|dip nao)\b", q):
        return
    if key == "cong chieng" and "tay nguyen" not in q:
        return
    # Requiring a specific facet keeps a dish name alone or a city mention
    # available for the existing knowledge and clarification paths.
    if key == "mi quang" and not re.search(r"\b(?:nuoc|chan|cach an|tron|dac trung|dac biet)\b", q):
        return
    if key == "cong chieng" and not re.search(r"\b(?:y nghia|vai tro|quan trong|doi song|sinh hoat|nghi le|dip nao|cong dong|tam linh|buon lang)\b", q):
        return
    if key == "cau rong" and not re.search(r"\b(?:dac biet|dac trung|dac diem|doc dao|noi bat|net rieng|thiet ke|tao hinh|hinh|dang ve|mo ta|trong|huong ve dau|quay ve dau|kien truc|an tuong)\b", q):
        return
    if key in ("banh gai tu tru", "cay beo"):
        if re.search(r"\b(?:vé|bèo|mưa|mua|bán vé|đặt|nguy hiểm)\b", unicodedata.normalize("NFC", message).casefold()):
            return
        if key == "banh gai tu tru" and not re.search(r"\b(?:vo|mau|sam|den|la gai)\b",q):
            return
        if key == "cay beo" and not re.search(r"\b(?:cai rang|can tho)\b", q):
            return
        q = re.sub(r"\b(?:tren duong|vua|di) (?:len|xuong|qua|den|toi)\b|"
                   r"\b(?:duoc tang|duoc moi|thua doan|cho khach nho|noi sao|ke sao|bai noi)\b", " ", q)
    rest = _ALLOWED_DETAILS[key].sub(" ", q.replace(key, " "))
    if _PRESENTATION.sub(" ", rest).strip():
        return
    name, intent, entity_type, text, source, _ = _TOPIC_REFERENCES[key]
    if re.search(r"\b(?:hoc sinh|cac em|thieu nhi|tre em|cac be)\b", q):
        text = "Các em thử hình dung nhé. " + text.replace("quý khách", "các em")
    sources = [source]
    if key == "banh gai tu tru":
        from guide_reference import SOURCES
        sources.append(SOURCES["cake"])
    if key == "mi quang":
        sources.append("https://bvhttdl.gov.vn/cho-chu-choa-tai-ba-na-mang-dac-san-xu-quang-den-voi-ban-be-quoc-te-20260228171221231.htm")
    return {"intent": intent, "field_task": "SITE_REFERENCE", "specific_site": entity_type == "PLACE",
            "subjects": [{"entity_type": entity_type, "name": name}],
            "answer": text, "guide_sources": sources, "guide_choices": [],
            "reference_scope": {"name": name, "vietnam_topic": intent}}
