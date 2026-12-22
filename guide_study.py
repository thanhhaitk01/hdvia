"""Sourced study readings. No scraping, automatic publication or live decisions.

Resolve complete topic names first. Match facets only within one study and keep
the source URLs for the selected paragraphs. A follow-up is re-evaluated as
a new request using only the subject of the signed conversation.
"""
import re
import unicodedata

from guide_reference import fold
from guide_study_north import STUDIES as NORTH
from guide_study_central import STUDIES as CENTRAL
from guide_study_south import STUDIES as SOUTH
from guide_study_vietnam import STUDIES as OVERVIEW

STUDIES = OVERVIEW + NORTH + CENTRAL + SOUTH
BY_NAME = {r["name"]: r for r in STUDIES}
HEADINGS = {"history": "Lịch sử", "geography": "Địa lý", "culture": "Văn hóa",
            "why": "Giải thích", "observe": "Quan sát", "caution": "Điều dễ nhầm"}


def key(s):
    return " ".join(re.findall(r"[a-z0-9]+", fold(s)))


_ALIASES = {key(a): r["name"] for r in STUDIES for a in r["aliases"]}
_NAMES = re.compile(r"\b(?:" + "|".join(sorted(_ALIASES, key=len, reverse=True)) + r")\b")
_EXCLUDE = re.compile(
    r"\b(?:vé|giá|phí|giờ|đặt|đường đi|(?<!làm )ăn|dị ứng|cấp cứu|lạc đoàn|tắc đường|khẩn cấp|tai nạn|"
    r"sự cố|ngập lụt|sạt lở|chìm|cháy|thời tiết|cảnh báo|nguy hiểm|xuất bến|đóng cửa|mở cửa|"
    r"hôm nay|ngày mai|đi được|năm nay|tháng này|mới nhất|lịch trình|không cần|đừng|không muốn)\b"
)
_FACETS = {
    'history': r'lich su|khi nao ra doi|su kien|nien dai|qua khu|moc thoi gian|hinh thanh|lich su hinh thanh|ra doi|dau moc',
    'geography': r'dia ly|dia li|dia hinh|dia the|vi tri|vi tri dia ly|canh quan|song ngoi|thien nhien|tu nhien',
    'culture': r'van hoa|phong tuc|sinh hoat|tin nguong|doi song|kien truc|sinh ke|tap tuc',
    'why': r'vi sao|tai sao|sao lai|giai thich|nguyen nhan|ly do|li do|vi dau',
    'observe': r'quan sat|goi mo|nhin gi|nhin vao dau|chi cho khach|chu y gi|cau hoi cho khach',
    'caution': r'de hieu nham|hieu nham|de nham|hay nham|can phan biet|luu y khi ke|nham lan|hieu lam',
}
_DEEP = re.compile(r'\b(?:chuyen sau|nghien cuu|sau hon|di sau|sau ve|phan tich|tim hieu ky|ke ky|lien he|ket noi|tong quan)\b')
_SHORT = re.compile(r'\b(?:ngan|tom tat|rut gon|tom gon|van tat|gon lai)\b')
# A cue points to the actual subject of a paragraph. It is never a countrywide
# synonym (e.g. a river name alone cannot select a historical site).
_CUES = {
    'Việt Nam': (r'1975|1976|ten nuoc|quoc hieu', r'dong bang|doi nui|cao nguyen', r'dan toc|dan ca|quan ho|vi giam', '', ''),
    'Văn hóa Đông Sơn': (r'1924|phat hien|lay ten|ten goi|ten tu dau', r'luu vuc|song ma', r'tang trong|hoa van|trong dong', r'gia gao|nghe nong|lua nuoc', r'14 tia'),
    'Hoàng thành Thăng Long': (r'doi do|1010|ly cong uan|ly thai to|dai la', r'truc chinh|song hong', r'long tri|quang chieu|hoi den', r'chon (?:noi nay|lam kinh do|dai la)|chieu doi do|doi do', r'doan mon|kinh thien'),
    'Tràng An': (r'hoa lu|nguoi tien su|hang dong', r'da voi|thung lung|hang xuyen', r'vo oc|bua an|nhuyen the', r'hon hop|unesco|ghi danh|2014', r'vom da'),
    'Sông Bạch Đằng': (r'938|981|1288|ngo quyen|le hoan|tran hung dao', r'song chanh|trang kenh|yen giang', r'vua ba|tuong truyen|truyen thuyet', r'thuy trieu|con nuoc|trieu len|trieu xuong', r'bai coc'),
    'Cao nguyên đá Đồng Văn': (r'2010|2015|unesco|cong vien dia chat', r'ma pi leng|nho que|hem vuc', r'canh tac|cai cay|nguoi mong', r'trong (?:duoc )?ngo|cay ngo|hoc da|nuong ngo', r'hang da'),
    'Phố cổ Hội An': (r'thuong cang|buon ban|dang trong|sam uat|hung thinh', r'song thu bon|cua bien|bo song', r'nha go|nha co|khung go', r'tan ky|hai mat|hai phia|hai loi|hai dau|nha buon', r'loi vao'),
    'Kinh thành Huế': (r'1802|1805|1832|xay (?:tu )?nam nao|gia long|minh mang|trieu nguyen|dinh do|xay thanh', r'song huong|ngu binh|phong thuy|tien an', r'ngo mon|ky dai|thai hoa', r'ngu ha|song dao|tieu nuoc|thoat nuoc', r'truc chinh'),
    'Thánh địa Mỹ Sơn': (r'den go|thap gach|van bia|the ky', r'thung lung|thu bon', r'shiva|siva|an do giao|than nao|than chinh|vi than', r'meru|nui thieng|kalan|tuong trung', r'thap chinh'),
    'Không gian văn hóa cồng chiêng Tây Nguyên': (r'2005|2008|unesco|ghi danh', r'buon ky|nguon nuoc', r'dan chieng|cach choi|chiec chieng|bai chieng|danh chieng|nhip chieng', r'khong gian|mua vu|lua moi', r'nguoi choi'),
    'Chợ nổi Cái Răng': (r'2016|the ky|ra doi', r'song can tho|kenh rach|duong song', r'hu tieu|ca phe|trai cay', r'cay beo|treo|hang mau|rao hang', r'mui ghe'),
    'Óc Eo – Ba Thê': (r'malleret|1944|phu nam', r'canh dong|ba the', r'hat chuoi|thuy tinh', r'kenh co|lung lon|thuong cang|duong thuy', r'go oc eo'),
    'Bến Nhà Rồng': (r'1911|nguyen tat thanh|tim duong cuu nuoc|bac ho|chuyen di', r'song sai gon|nga ba', r'1863|phuong tay', r'ten goi|ten la|doi rong|goi la|hai con rong', r'noc nha'),
    'Mũi Cà Mau': (r'2003|2012|ramsar|thanh lap', r'bien dong|vinh thai lan|thuy trieu|trieu xuong', r'nuoi tom|sinh ke|con nuoc', r'cay mam|cay duoc|re tho|re chong|giu phu sa', r'bai boi'),
}

# Informal framing is allowed. An unrecognized subject or an unsupported
# operational request must be left to the general conversation engine.
_FRAME = set("""
a ah ai an anh ay ba bac bai ban bao bat bay ben biet bo boi ca cac cach cai cam can cau chan chat chi
chia chieu chinh cho chu chung chut chuyen co con cong cot cu cua cung cuoc da dac dai dan dang danh dao
dat dau day de den di dia diem dieu dinh do doan doi dong du dua dung duoc duong em ga gan ghe ghi gi
giai gioi giong giua giup goc goi gom gon gop hai hay he hien hieu hinh ho hoa hoac hoat hoc hoi hon
ngoai huong ke ket khac khach khao khi khien khoi khong khu kien ky la lai lay lam lan le len lich lien loi luc
lung ly ma mac mang mat mau may minh moc moi mot muc muon nam nao nay nen net neu ngan ngay nghe nghia
nguoc nguoi nguon nha nhac nham nhanh nhat nhau nhe nhi nhieu nhin nho nhom nhu nhung niem noi nua nuoc
o phai phan phep phong qua quan ra rang rat rieng ro roi sai san sang sao sap sau se sinh so su ta tac tai
tat tay te ten thac tham thang that thay the them theo thi thich thieu thoi thong thu thuc thuyet tich
tien tiet tim tinh toc toi tra trang tre tren trinh tro trong trung truoc truyen tu tung tuoi tuong va
vai van vay ve vi viec vien viet voi vua vuc vung xa xac xay xe xem xua xuat xuoi y
""".split())
_DOMAINS = ('history', 'geography', 'culture')
_REJECT = re.compile(r"\b(?:thuoc tinh|thuoc thanh pho|dia gioi|hanh chinh|dia chi|toa do|o dau|gia ve|mua ve|phi|mat bao lau|bao nhieu tien|gia phong|cho o|mo cua|dong cua|"
                     r"du bao|hom nay|ngay mai|mua lon|di duoc|an toan|xe may|chuyen bay|dich sang|anh ngu|"
                     r"tieng anh|lich trinh|bao xa|khach san|benh|cap cuu|bi lac|nguon nao|trich dan)\b")
_PATTERNS = {k: re.compile(r"\b(?:" + v + r")\b") for k,v in _FACETS.items()}
_POINTS = {name: {k: re.compile(r"\b(?:" + v + r")\b") for k,v in zip(HEADINGS, values) if v}
           for name,values in _CUES.items()}
_WORDS = {name: set(key(" ".join(row[k] for k in HEADINGS)).split()) | set(key(row["region"]).split())
          for name,row in BY_NAME.items()}


def _facets(text, name):
    parts = {k for k,p in _PATTERNS.items() if p.search(text)}
    clues = {k for k,p in _POINTS[name].items() if p.search(text)}
    deep = _DEEP.search(text)
    if re.search(r"\b(?:bao nhieu|co may|may (?:nha|thap|chiec|nguoi|cai))\b",text):
        if name == "Việt Nam" and "dan toc" in text:
            return ["culture"]
        return []
    if (re.search(r"\b(?:ten goi|ten la|co ten|ten cua|goi la gi|nguon goc ten)\b",text)
            and name not in {"Bến Nhà Rồng","Văn hóa Đông Sơn"}):
        return []
    if name == "Kinh thành Huế" and "ngo mon" in text and re.search(r"\b(?:cong|vong thanh)\b", text):
        return ["caution"]
    if name == "Việt Nam" and re.search(r'\b(?:1975|1976|ten nuoc|quoc hieu)\b', text):
        return ["caution"]
    if name == "Sông Bạch Đằng" and re.search(r"\b(?:981|1288)\b",text) and "why" in clues and "938" not in text:
        return []
    if "why" in parts and not ({"history","culture","geography"} <= parts):
        if name == "Phố cổ Hội An" and "history" in clues and "why" not in clues:
            return ["geography", "history", "why"]
        if name == "Chợ nổi Cái Răng" and "hop" in text and "song" in text and "why" not in clues:
            return ["geography", "history"]
        if name == "Sông Bạch Đằng" and ("938" in text or "ngo quyen" in text):
            return ["why", "history"]
        if name == "Văn hóa Đông Sơn" and "ten" in text:
            return ["history"]
        if name == "Không gian văn hóa cồng chiêng Tây Nguyên" and "goi la" in text:
            clues.add("why")
        if name == "Bến Nhà Rồng" and "ten" in text:
            clues.add("why")
        if name == "Hoàng thành Thăng Long" and "kinh do" in text:
            clues.add("why")
        # No answer to the wrong question just because a place matched.
        if "why" not in clues and not re.fullmatch(
                r"(?:(?:hay |xin )?giai thich(?: them| ky hon)?|vi sao|tai sao|ly do)(?: ve| cua)?", text):
            if "giai thich" in text and (parts - {"why"} or clues) and not re.search(r"\b(?:vi sao|tai sao)\b",text):
                parts.remove("why")
            else:
                return []
    if deep or re.search(r"\bchuyen de\b",text):
        if not parts:
            return [*_DOMAINS, "why", "observe", "caution"]
        if len(parts & set(_DOMAINS)) == 3:
            return [*_DOMAINS, "why", "caution"]
    if not (parts or clues) and name == "Văn hóa Đông Sơn":
        return ["history","culture"]
    if "why" in clues and not parts & {"caution","observe"}:
        parts.add("why")
    if not parts or (not parts & set(_DOMAINS) and len(clues) > 1):
        parts |= clues
    if "why" in parts and len(parts) > 1 and not parts & {"history","geography","culture"}:
        return ["why"] + [k for k in HEADINGS if k != "why" and k in parts]
    return [k for k in HEADINGS if k in parts]


def _known_request(text, name):
    # Drop phrases structurally before checking the remaining words.
    rest = _DEEP.sub(" ", _SHORT.sub(" ", text))
    for pattern in (*_PATTERNS.values(), *_POINTS[name].values()):
        rest = pattern.sub(" ", rest)
    return not (set(rest.split()) - _FRAME - _WORDS[name])


def study_reference(message):
    if not isinstance(message,str) or not 3 <= len(message) <= 240:
        return
    raw = unicodedata.normalize("NFC", message).casefold()
    # "Hôm nay đoàn ghé ..." can frame a historical question. Expressions
    # about current fees, conditions, services or permission still fail closed.
    raw = re.sub(r"^hôm nay (?:đoàn|nhóm|xe)(?: mình| tôi)? (?:ghé|đến|qua|thăm) ", "", raw)
    text = key(raw)
    if _EXCLUDE.search(raw) or _REJECT.search(text) or re.search(
            r"\b(?:hien nay|quy dinh|bao gio|thuoc tinh|tinh nao|xa nao|phuong nao|sau sap nhap|thanh pho nao|"
            r"khoang cach|den duoc|ton tai den|dung duoc den|so sanh|ngoai tru|khong ke|bo qua|khong noi)\b",text):
        return
    names = list(dict.fromkeys(_ALIASES[m[0]] for m in _NAMES.finditer(text)))
    if len(names) != 1:
        return
    name = names[0]
    row = BY_NAME[name]
    focus = " ".join(_NAMES.sub(" ", text).split())
    if not _known_request(focus,name):
        return
    if not focus and name != "Văn hóa Đông Sơn":
        return
    facets = _facets(focus, name)
    if not facets:
        return
    child = bool(re.search(r'\b(?:hoc sinh|tre em|cac em)\b', focus))
    talk = child or re.search(r'\b(?:khach|loi dan|tren xe|tai diem|thuyet minh|cho doan)\b',focus)
    short = bool(_SHORT.search(focus))
    pieces = []
    for facet in facets:
        section = row[facet]
        if short and facet not in ("why","caution") and (len(facets) > 1 or len(section.split()) > 60):
            section = section.split(". ",1)[0].rstrip(".") + "."
        if child:
            section = section.replace("Quý khách","Các em").replace("quý khách","các em")
        pieces.append(section)
    # No invented claim is created by concatenating two unrelated passages.
    intro = ("Các em ơi, mình cùng tìm hiểu " + name + " nhé." if child else
             "Thưa quý khách, mời cả đoàn cùng tìm hiểu " + name + "." if talk else name)
    urls = list(dict.fromkeys(url for url, fields in row["sources"] if set(fields.split()).intersection(facets)))
    if not urls:
        return
    kind = {"history":"HISTORY","culture":"CULTURE"}.get(facets[0],"DESTINATION")
    return {"intent":"GUIDE_SCRIPT" if talk else kind, "field_task":"SITE_REFERENCE",
            "specific_site":name not in {"Việt Nam", "Văn hóa Đông Sơn"},
            "subjects":[{"entity_type":"PLACE" if name!="Văn hóa Đông Sơn" else "CULTURE","name":name}],
            "answer":intro + "\n\n" + "\n\n".join(pieces),
            "guide_sources":urls, "guide_choices":[],
            "reference_scope":{"name":name, "vietnam_topic":"STUDY","study_fields":facets}}


_AMBIGUOUS = {"vi sao", "tai sao", "vi sao vay", "tai sao vay", "vi sao lai nhu vay", "giai thich them"}


def clarify_study(message, scope):
    if (scope.get("name") in BY_NAME and key(message) in _AMBIGUOUS
            and scope.get("study_fields") != ["why"]):
        return ("Với " + scope["name"] + ", bạn muốn giải thích chi tiết nào vừa nhắc? "
                "Bạn có thể nêu một mốc thời gian, một đặc điểm địa hình hoặc một nét văn hóa.")


def continuation(message,scope):
    name = scope.get("name")
    if name not in BY_NAME or not isinstance(message,str) or _NAMES.search(key(message)):
        return
    q = key(message)
    if not q or len(q) > 150:
        return
    edit = re.fullmatch(r"(?:ke lai cho hoc sinh|viet thanh bai thuyet minh (?:tren xe|tai diem)|rut gon lai|tom tat lai)",q)
    if edit:
        selected = scope.get("study_fields",())
        if not selected or not all(k in HEADINGS for k in selected):
            return
        message = message + " " + " ".join(HEADINGS[k] for k in selected)
    elif q in _AMBIGUOUS:
        message = "Giải thích"
    elif q in {"ke tiep", "noi sau hon", "tim hieu sau hon"}:
        message = "Chuyên đề"
    revised = name + " " + message
    if study_reference(revised):
        return revised


def physical_study(message):
    """Reserve the registry for administrative questions, not supported landforms."""
    text = key(message)
    if (not re.search(r"\b(?:dia ly|dia li|dia hinh|dia the|luu vuc|song ngoi|canh quan)\b",text)
            or re.search(r"\b(?:thuoc vung|vung nao|thuoc dia phan|tinh nao|thanh pho nao|o dau|dia chi|"
                         r"phuong nao|xa nao|toa do|gan day|lan can|hanh chinh|ma tinh|dia gioi)\b",text)
            and "luu vuc" not in text):
        return False
    scope = (study_reference(message) or {}).get("reference_scope",{})
    return "geography" in scope.get("study_fields",())
