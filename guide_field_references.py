"""Editorial field notes. Only answer an explicit subject + facet, never a general province match."""
from dataclasses import dataclass
import re
import unicodedata

from guide_reference import fold


@dataclass(frozen=True)
class FieldNote:
    key: str
    intent: str
    subject: str
    anchors: tuple[str, ...]
    vocabulary: str
    answer: str
    publisher: str
    url: str


_NOTES = (
    FieldNote("dong-ho.paper", "CULTURE", "Tranh Đông Hồ",
              ("dong ho", "giay|tranh dong ho", "ong anh|lap lanh|vat lieu|chat lieu|quet gi|phu gi|bot gi|giay diep"),
              "lang tranh dong ho bac ninh nen giay do diep co ong anh lap lanh vat lieu chat tao "
              "hieu ung nghe nhan dung quet phu bot vo so tron ho gao mau sac giup mat cach lam bang lam",
              "Nghệ nhân nghiền vỏ sò điệp thành bột, trộn với hồ gạo rồi quét lên giấy dó. "
              "Ánh xà cừ từ vỏ điệp làm nền giấy óng ánh.",
              "NSSC Bắc Ninh", "https://bacninh.nssc.gov.vn/lang-tranh-dan-gian-dong-ho/"),
    FieldNote("ede.harvest", "FESTIVAL", "Lễ mừng lúa mới của người Ê Đê",
              ("e de|ede", "lua moi|com moi", "gieo|thu hoach|khi nao|luc nao|truoc hay sau|y nghia|ta on|thoi diem|muc dich"),
              "le hoi mung an cung mua lua com moi nguoi e de ede dak lak lac tay nguyen truoc sau hay "
              "gieo hat xong thu hoach vao kho to chuc dien ra ta on y nghia luc nao mua vu khi nao thoi diem muc dich than linh",
              "Người Ê Đê ở Đắk Lắk làm lễ mừng lúa mới sau khi thu hoạch, khi lúa đã vào kho. "
              "Bà con tạ ơn thần lúa và thần đất đã phù hộ cho mùa màng bội thu.",
              "Bộ Văn hóa, Thể thao và Du lịch", "https://bvhttdl.gov.vn/dak-lak-bao-ton-va-phat-huy-gia-tri-le-hoi-truyen-thong-cua-dan-toc-e-de-20251115161717823.htm"),
    FieldNote("hue.citadel-bank", "DESTINATION", "Kinh thành Huế",
              ("kinh thanh hue", "song huong", "bo nao|ben nao|phia nao|bo bac|bo nam|phia bac|phia nam"),
              "kinh thanh hue nam ben bo song huong bac phia thuoc ban do hay vi tri nao",
              "Kinh thành Huế nằm ở bờ bắc sông Hương.",
              "Cơ sở dữ liệu ngành Du lịch", "https://csdl.vietnamtourism.gov.vn/dest/?item=84"),
    FieldNote("tin-keo.decision", "HISTORY", "Đồi Tỉn Keo",
              ("tin keo|atk dinh hoa", "0?6 (?:thang )?12 (?:nam )?1953", "quyet dinh|bo chinh tri|thong qua|cuoc hop|su kien"),
              "doi tin keo atk dinh hoa phu thai nguyen ngay thang nam bo chinh tri quyet dinh "
              "mo chien dich dien bien phu thong qua cuoc hop su kien chu tri tich ho chi minh dieu gi da xay ra",
              "Ngày 6/12/1953, tại đồi Tỉn Keo ở ATK Định Hóa, Chủ tịch Hồ Chí Minh chủ trì cuộc họp Bộ Chính trị. "
              "Bộ Chính trị thông qua phương án tác chiến của Tổng Quân ủy và quyết định mở Chiến dịch Điện Biên Phủ.",
              "Cổng thông tin phường Phan Đình Phùng, Thái Nguyên", "https://phandinhphung.thainguyen.gov.vn/chi-tiet-tin-tuc/atk-thai-nguyen-noi-khoi-nguon-chien-dich-dien-bien-phu-33177.html"),
)
# Require every non-scaffolding word to belong to the same facet. This keeps
# unrelated stops, second questions, logistics and other dates on normal routes.
_FRAME = frozenset(("mot vi khach dang xem ban do va hoi nghi thay nghe noi rang huong dan vien hdv "
                    "nen giai thich lai the nao trong hai 2 cau xin kem dan nguon cu the tai khi thuyet minh "
                    "toi anh chi em cho biet gi la co phai khong o tren bang cach nhu the nao cua ve de "
                    "tra loi ngan gon giup minh voi tu sao vi tai sao cho doan hay dung vay nay ay lien ket "
                    "cho xin tai lieu tham khao chinh thuc nao dung hay sai").split())
_INDEX = tuple((note, tuple(re.compile(r"\b(?:" + a + r")\b") for a in note.anchors),
                _FRAME.union(note.vocabulary.split())) for note in _NOTES)
_DATE = re.compile(r"\b0?6 (?:thang )?12 (?:nam )?1953\b")
_TIME_REQUEST = re.compile(r"\b(?:nam (?:nao|may|bao nhieu)|khi nao|luc nao|thoi diem|bao gio)\b")
_REASON_REQUEST = re.compile(r"\b(?:sao|ly do|nguyen nhan|vi dau|de lam gi)\b")


def field_reference_answer(query):
    if not isinstance(query, str) or not 1 <= len(query) <= 300:
        return None
    raw = unicodedata.normalize("NFC", query).casefold()
    if re.search(r"\b(?:vé|ảnh|giá|bão|lũ|giờ|đường|sóng)\b|https?://", raw):
        return None
    # Keep the explicit clock meaning before diacritic folding maps it to Đông Hồ.
    if re.search(r"\bđồng[\W_]+hồ\b", raw):
        return None
    q = " ".join(re.findall(r"\w+", fold(raw)))
    for note, required, vocabulary in _INDEX:
        if not all(pattern.search(q) for pattern in required):
            continue
        # A named river bank may be the premise of a question. Neither
        # the location nor the paper recipe establishes an origin date.
        # Leave the whole request to normal routing if a facet is missing.
        if note.key in {"hue.citadel-bank", "dong-ho.paper"} and _TIME_REQUEST.search(q):
            continue
        if note.key == "hue.citadel-bank" and _REASON_REQUEST.search(q):
            continue
        words = _DATE.sub("", q, count=1) if note.key == "tin-keo.decision" else q
        if set(words.split()) - vocabulary:
            continue
        entity = {"name": note.subject, "entity_id": "field:" + note.key}
        evidence = {"subject": note.subject, "entity_id": entity["entity_id"],
                    "claim_key": note.key, "fact": note.answer, "source": note.publisher,
                    "source_urls": [note.url], "status": "REFERENCE"}
        return {"ok": True, "query": query, "intent": note.intent, "intents": [note.intent],
                "answer": note.answer, "data_status": "REFERENCE", "confidence": "MEDIUM",
                "subjects": [entity], "places": [], "days": [], "knowledge_evidence": [evidence],
                "guide_sources": [note.url], "guide_source_label": note.publisher,
                "sources": [note.publisher], "field_task": "FIELD_REFERENCE",
                "guide_choices": [], "predicted_questions": []}
    return None
