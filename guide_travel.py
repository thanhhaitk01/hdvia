"""Vietnam travel field briefs. Editorial guidance only, without inventory or live claims."""
from datetime import date
import re
import unicodedata
from functools import lru_cache

from guide_reference import fold
from guide_operations import _EMERGENCY
from guide_travel_active import CARDS as ACTIVE
from guide_travel_business import CARDS as BUSINESS
from guide_travel_local import CARDS as LOCAL
from guide_travel_nature import CARDS as NATURE
from guide_travel_ops import CARDS as OPS
from guide_travel_services import CARDS as SERVICES
from guide_travel_society import CARDS as SOCIETY

GROUPS = (
    ("Văn hóa và trải nghiệm địa phương", LOCAL),
    ("Lịch sử, xã hội và giáo dục", SOCIETY),
    ("Thiên nhiên và bảo tồn", NATURE),
    ("Thể thao và trải nghiệm chuyên đề", ACTIVE),
    ("Lưu trú, nhà hàng và dịch vụ", SERVICES),
    ("Điều hành và chất lượng dịch vụ", BUSINESS),
    ("Đi lại và xử lý tình huống", OPS),
)
CARDS = {row["id"]:row for _, group in GROUPS for row in group}
# Interleave sections so the first week covers different types of work.
CYCLE = tuple(group[i]["id"] for i in range(max(len(g) for _,g in GROUPS))
              for _, group in GROUPS if i < len(group))
START = date(2026,12,23)


def review_focus(day):
    """One additional lens for an existing exercise, not an acquisition job."""
    n = (day-START).days
    if n < 0:
        raise ValueError("Review cycle begins on 2026-12-23")
    card = CARDS[CYCLE[n % len(CYCLE)]]
    return {"id":card["id"], "title":card["title"], "question":card["question"],
            "status":"PENDING_REVIEW","publication_authorized":False}


def _words(s):
    return " ".join(re.findall("[a-z0-9]+",fold(s)))


def _pattern(terms):
    return re.compile(r"\b(?:" + "|".join(sorted(set(terms),key=lambda v:(-len(v),v))) + r")\b")


# Resolve competing matches by whole phrase. Short generic phrases like
# 'nhận phòng' must not silently eat independent questions about a price.
_TERMS = {k:tuple(_words(t) for t in row["anchors"]) for k,row in CARDS.items()}
_ALIASES = {t:k for k,terms in _TERMS.items() for t in terms}
_ANCHOR = _pattern(_ALIASES)
_REQUEST = re.compile(
    r"\b(?:hdv|huong dan vien|dan doan|cho doan|dua doan|dua khach|khach hoi|neu|can|nen|luu y|chuan bi|"
    r"the nao|lam sao|lam gi|ra sao|cach|giup|ke|gioi thieu|thuyet minh|noi gi|nhac|nghiep vu|"
    r"xu ly|kiem tra|lien he|to chuc|vi sao|tai sao|goi y|chu y|xem gi|hoi gi|huong dan|chuyen de|"
    r"chia viec|sao day|bat dau|dan khach|tu dau|len lich|sao cho|viec gi|nhung gi|dan ca doan|trao doi|chon|dieu phoi|hanh trinh|quy trinh|phan biet|nhu the nao|giay to gi|nao|phai lam)\b"
)
_LIVE = re.compile(
    r"\b(?:hom nay|ngay mai|sang mai|toi mai|luc nay|hien tai|bay gio|dang mo|thu may|"
    r"con cho|con phong|con ve|co mo|gio mo|dong cua|may gio|gio tau|gio bay|lich chay|"
    r"mua ve|dat ve|dat phong giup|phi vao|bao nhieu tien|gia ve|gia phong|bao nhieu dong|phi bao nhieu|"
    r"bao lau|may ngay|xa khong|bao xa|duoc phep|co duoc|cam khong|quy dinh moi|luat|dieu khoan|"
    r"so dien thoai|dia chi|toa do|duong di|chi duong|map|mien thi thuc|mien visa|can visa|can thi thuc|"
    r"han visa|du dieu kien|co an toan|so tien|bao nhieu phan tram|du bao thoi tiet|co mua khong|"
    r"di dau|ghe dau|ghe cho nao|ghe diem nao|chon diem nao|con hoat dong|mo cua|tam dung|tinh hinh|truc tiep|dang co|dang chay|ngay thu|doi ngay|lich trinh|truong hop khan cap|tieng anh|dich sang)\b"
)
_CRITICAL = re.compile(
    r"\b(?:di ung|benh|dau bung|sot cao|nga xe|ngo doc|co thai|mang thai|soc nhiet|bi nga|"
    r"hoa hoan|bao lut|sat lo|ngap lut|bao lon|thieu ao phao|khong mac ao phao|mat tich|cuop|"
    r"lac doan|khach di lac|bat tinh|chay mau|cap cuu|duoi nuoc|kho tho|nga xuong|tac duong|dong duong|that lac tre|that lac nguoi|bi lac|nguy kich|cuu nan|vuot rao|trespass)\b"
)


@lru_cache(maxsize=1)
def _locations():
    from guide_region import STORIES
    return _pattern([_words(n) for n in STORIES]+[
        'hoi an','ha long','sa pa','sapa','da lat','nha trang','phu quoc','con dao','cu lao cham',
        'cat ba','saigon','sai gon','hue','son tra','my son','ba na','ha giang','hai van','quang nam'])


def _match(text):
    hits = list(dict.fromkeys(_ALIASES[m[0]] for m in _ANCHOR.finditer(text)))
    if len(hits) != 1:
        return
    row = CARDS[hits[0]]
    # Place-specific examples are not transferable to a different attraction.
    if hits[0] in {r["id"] for r in LOCAL+SOCIETY+NATURE+ACTIVE} | {"museum","night"}:
        scope = _words(" ".join(row[k] for k in ("question","title","explain","actions","check")))
        if any(f' {p} ' not in f' {scope} ' for p in _locations().findall(text)):
            return
    return row


_FOLLOW = {
    "script":r"(?:noi (?:the nao|gi) voi khach|nhac khach (?:the nao|ra sao)|viet (?:loi nhac|loi dan)(?: cho khach)?|viet thanh loi dan)",
    "check":r"(?:(?:can |phai )?(?:xac nhan|kiem tra)(?: lai)? (?:voi ai|gi|o dau)|hoi ai|con gi can xac nhan)",
    "actions":r"(?:can lam gi truoc|hdv (?:can |nen )?lam gi|cac buoc (?:xu ly|thuc hien)|rut gon lai|viec can lam)",
    "explain":r"(?:giai thich them|ke ky hon|cho vi du|mot vi du cu the)",
}


def continuation(message,scope):
    row = CARDS.get(scope.get("travel_id"))
    if not row or row["title"] != scope.get("name"):
        return
    q = _words(message)
    for mode, pattern in _FOLLOW.items():
        if re.fullmatch(pattern+r"(?: nhe| voi| giup minh)?",q):
            return _PREFIX[mode] + row["anchors"][0]


_PREFIX = {"script":"Lời nhắc cho khách về ", "check":"Đầu mối cần xác nhận về ",
           "actions":"Các bước thực hiện về ", "explain":"Ví dụ thực tế về "}


def travel_reference(message):
    if not isinstance(message,str) or not 4 <= len(message) <= 300:
        return
    raw = " ".join(unicodedata.normalize("NFC",message).casefold().split())
    q = _words(raw)
    if not _ANCHOR.search(q) or _EMERGENCY.search(raw) or _LIVE.search(q) or _CRITICAL.search(q):
        return
    if re.search(r"\d|\b(?:thuốc|trưa mai|tuần này|bị lạc|khẩn cấp|ngừng|hủy chuyến|bão|mưa lớn|đừng|không cần|ngoại trừ|không muốn)\b",raw):
        return
    # Distinguish requests for a clock time from the adverb in “giờ xử lý sao”.
    residual = re.sub(r"\b(?:đánh giá|chi phí|lệch giờ|khác giờ|giờ (?=xử lý|làm gì|phải làm))\b", " ", raw)
    if re.search(r"\b(?:giờ|phí|giá)\b", residual):
        return
    row = _match(q)
    if not row:
        return
    k = row["id"]
    mode = next((m for m,p in _PREFIX.items() if q == _words(p+row["anchors"][0])), None)
    if k == "passport" and not mode:
        if re.search(r"\b(?:khach viet|nguoi viet|o nuoc ngoai|tai nuoc ngoai)\b", q):
            return
        if not re.search(r"\b(?:nuoc ngoai|quoc te|ngoai quoc)\b", q):
            return
        if not (_locations().search(q) or re.search(r"\b(?:viet nam|nuoc ta)\b", q)):
            return
    if k in {"visa", "passport"} and not mode and re.search(
            r"\b(?:nuoc ngoai tai|tai|o|sang|di|den|vao) (?:thai lan|lao|han quoc|my|trung quoc|nhat ban|singapore|anh|phap|uc|campuchia)\b", q):
        return
    if k=="visa" and not mode and not re.search(r"\b(?:viet nam|nuoc ta)\b",q):
        return
    if k=="visa" and re.search(r"\b(?:sang|di|vao|nhap canh) (?!viet nam|nuoc ta)\w+",q):
        return
    if not mode and not _REQUEST.search(q) and q not in _TERMS[k]:
        return
    if not mode and k not in {"urban", "roots", "folklore"} and re.search(r"\b(?:lich su|phat hien)\b",q):
        return
    if not mode and k != "budget" and "chi phí" in raw:
        return
    if not mode and re.search(r"\b(?:dat cho|phong trong|gia bao nhieu|nam nao|nam sinh|sang tac|"
                              r"bao nhieu|danh sach cac|khach san nao|nha hang nao|dat giup|tim giup|tour nao)\b",q):
        return
    if mode:
        answer = row[mode]
    else:
        answer = row["explain"] + "\n\n" + row["actions"] + "\n\n" + row["check"]
    return {"field_task":"TRAVEL_BRIEF","intent":"GUIDE_SCRIPT" if mode=="script" else "SERVICE",
            "subjects":[{"name":row["title"],"entity_type":"TOPIC"}],
            "answer":answer, "guide_sources":list(row["sources"]), "guide_choices":[],
            "reference_scope":{"name":row["title"], "vietnam_topic":"TRAVEL","travel_id":k}}
