"""Short Vietnamese introductions and interpretation from named heritage records.

Static editorial text, researched 2026-12-22. No generated facts, itinerary,
opening status or automatic import from discovery/review queues.
"""
from dataclasses import dataclass
import re
import unicodedata

from guide_reference import fold


@dataclass(frozen=True)
class _Note:
    name: str
    subject: str
    details: str
    summary: str
    example: str
    question: str
    sources: tuple[str, ...]
    place: bool = False
    # Keep a direct answer even if a short introduction was requested.
    focus: str = ""
    focus_answer: str = ""


_NOTES = (
    _Note(
        "Vịnh Hạ Long",
        r"vinh ha long|ha long bay",
        r"quang ninh|canh quan|phong canh|canh vinh|mat vinh|ve dep|dieu thu vi|"
        r"(?:hon |ngon |khoi )?(?:dao|nui|vach) da(?: voi)?|(?:hon )?dao|nho len|giua bien|tren bien|"
        r"chan (?:dao|nui)|sat mat nuoc|(?:bi )?lom(?: vao)?|vet lom|hom sau|bi bao mon|hinh thap|vi sao|tai sao",
        "Ở vịnh Hạ Long, biển đã tràn vào một vùng núi đá vôi. Những hòn đảo ta thấy trên mặt vịnh chính là phần núi nhô lên khỏi mặt nước.",
        "Quý khách thử nhìn từ đỉnh xuống chân một đảo hình tháp. Ở sát mặt nước, có những chỗ vách đá bị sóng bào mòn, lõm sâu vào trong.",
        "Nếu chỉ nhìn đường viền của các đảo ở Vịnh Hạ Long, quý khách thấy dáng đảo nào giống một ngọn tháp?",
        ("https://whc.unesco.org/en/list/672/",),
        place=True,
        focus=r"lom|hom sau|bao mon",
        focus_answer="Ở vịnh Hạ Long, sóng biển bào mòn phần đá vôi sát mặt nước, tạo nên những vết lõm ở chân đảo.",
    ),
    _Note(
        "Dân ca Quan họ Bắc Ninh",
        r"quan ho|lien anh (?:va |voi )?lien chi|lien chi (?:va |voi )?lien anh",
        r"bac ninh|(?:vung |xu )?kinh bac|dan ca|nguoi ta|nhac den|nhac toi|nghe nhac|hay goi|cach goi|goi|"
        r"lien anh|lien chi|cach hat|hat|voi nhau|cung nhau|doi dap|loi hat|nguoi hat|ai|vi sao|"
        r"tai sao|thuong nghe|nhac|nghia la|duoc goi la|cau hat|dap lai|giai dieu|khac loi|doi loi|loi ca",
        "Trong dân ca Quan họ Bắc Ninh, người hát nam được gọi là liền anh, người hát nữ là liền chị. Một nét đặc trưng của Quan họ là lối hát đối đáp.",
        "Chẳng hạn, hai liền chị cùng cất tiếng, hai liền anh làng bạn đáp lại bằng một giai điệu quen thuộc nhưng đổi lời. "
        "Quý khách cứ hình dung một cuộc trò chuyện bằng câu hát.",
        "Khi nghe liền anh đáp lời liền chị trong một canh hát Quan họ, quý khách nhận ra điều gì thay đổi giữa hai câu hát?",
        ("https://ich.unesco.org/en/RL/quan-ho-bac-ninh-folk-songs-00183",
         "https://dsvh.gov.vn/Upload/files/Tap%20chi%20DSVH/So%2016/"
         "1612_Bao%20ton%20dan%20ca%20quan%20ho%20Bac%20Ninh%20tu%20vat%20the%20den%20phi%20vat%20the.pdf#page=2"),
        focus=r"khac loi|doi loi|giai dieu",
        focus_answer="Trong Quan họ Bắc Ninh, liền anh có thể đáp lời liền chị bằng giai điệu tương tự nhưng đổi lời.",
    ),
    _Note(
        "Xòe Thái",
        r"xoe (?:cua )?(?:nguoi )?thai|xoe vong|vong xoe",
        r"tay bac|son la|dien bien|lai chau|yen bai|nghia lo|nguoi thai|dieu|mua|vong|nam tay(?: nhau)?|"
        r"dong tac|y nghia|hinh thuc|cong dong|nhung buoc chan|buoc nhay|gan ket|ban lang",
        "Trong điệu xòe vòng của người Thái ở Tây Bắc, mọi người nắm tay nhau thành vòng tròn và cùng bước theo nhịp.",
        "Quý khách thử để ý đôi tay người múa, lúc mở rộng rồi hạ xuống nắm tay người bên cạnh. "
        "Vòng xòe gắn kết mọi người, gửi gắm ước mong cả bản khỏe mạnh, thuận hòa.",
        "Trong vòng xòe của người Thái, quý khách thấy đôi tay người múa thay đổi thế nào theo nhịp bước?",
        ("https://ich.unesco.org/en/RL/art-of-xoe-dance-of-the-tai-people-in-viet-nam-01575?RL=01575",
         "https://bvhttdl.gov.vn/Pages/chi-tiet.aspx?url=%2Fnghe-thuat-xoe-thai-loai-hinh-mua-dac-sac-can-duoc-bao-ton-phat-trien-20191230125609093.htm"),
        focus=r"y nghia|gan ket",
        focus_answer="Trong vòng xòe, người Thái ở Tây Bắc nắm tay nhau, cùng bước theo nhịp và gửi gắm ước mong cả bản khỏe mạnh, thuận hòa.",
    ),
    _Note(
        "Ca trù",
        r"ca tru",
        r"mien bac|buoi|ngoai (?:giong|tieng) hat|(?:tieng |giong )?hat|tieng dan(?: day)?|"
        r"tieng|phach|trong chau|dan day|kep dan|dem dan(?: day)?|phan biet|nhan biet|"
        r"nhac cu(?: nao)?|dao nuong|(?:nguoi )?go phach|trinh dien|dung|ai vua hat|ai go phach|"
        r"ai|nguoi hat|vua|di kem|hoa nhip|dem theo",
        "Trong một buổi ca trù, đào nương vừa hát vừa gõ phách. Kép đàn đệm cho giọng hát bằng đàn đáy. Người cầm chầu gõ trống chầu.",
        "Quý khách thử nhìn tay người hát để nhận ra tiếng phách, rồi lắng nghe tiếng đàn trầm hơn đi cùng câu hát.",
        "Khi nghe ca trù, quý khách có nhận ra ai vừa hát vừa gõ phách không?",
        ("https://ich.unesco.org/en/USL/ca-tru-singing-00309?USL=00309",
         "https://dsvh.gov.vn/Upload/files/Tap%20chi%20DSVH/So%2049/"
         "4915_Tu%20lien%20hoan%20ca%20tru%20toan%20quoc%20nam%202014%20nghi%20toi%20viec%20bao%20ton%20phat%20huy.pdf#page=3"),
    ),
    _Note(
        "Ví, Giặm Nghệ Tĩnh",
        r"vi (?:va )?giam",
        r"nghe tinh|nghe an|ha tinh|xu nghe|dan ca|hat|doi song|lao dong|cong viec|sinh hoat|gan voi|"
        r"lam viec|lam|nhac cu dem|nhac dem|cheo thuyen|lam non|ru con|lam dong|trong luc|gan lien voi",
        "Ở Nghệ An và Hà Tĩnh, người ta có thể hát Ví, Giặm ngay khi chèo thuyền, làm nón hay ru con, chẳng cần nhạc cụ đệm.",
        "Quý khách thử hình dung giữa buổi làm đồng, một câu hát cất lên. Lời ca vừa giúp người hát vơi mệt nhọc, vừa để họ gửi gắm tình cảm.",
        "Nếu vừa chèo thuyền vừa hát Ví, Giặm, quý khách nghĩ mình sẽ hát về điều gì?",
        ("https://ich.unesco.org/en/RL/vi-and-gim-folk-songs-of-ngh-tnh-01008?RL=01008",),
    ),
    _Note(
        "Nhã nhạc cung đình Huế",
        r"nha nhac",
        r"cung dinh|hue|(?:trieu|thoi) nguyen|trieu dinh|ngay xua|ngay truoc|xua kia|thuo xua|xua|"
        r"(?:nghi le|dip|le|buoi le)(?: nao| gi)?|vai tro|choi|vang len|dung|trinh tau|tau len|cu hanh",
        "Nhã nhạc cung đình Huế gắn với những nghi lễ của triều đình, như lễ vua lên ngôi hay lễ tiếp đón chính thức.",
        "Quý khách thử hình dung khoảnh khắc bắt đầu một buổi đại lễ. Dàn nhạc cất lên khi mở lễ, rồi lại vang lên khi nghi lễ khép lại.",
        "Nếu nhắm mắt nghe Nhã nhạc cung đình Huế, quý khách hình dung mình đang dự nghi lễ nào?",
        ("https://ich.unesco.org/en/RL/nha-nhac-vietnamese-court-music-00074",
         "https://dsvh.gov.vn/Upload/files/5702_Di%20san%20van%20hoa%20cung%20dinh%20thoi%20Nguyen.pdf#page=2"),
    ),
    _Note(
        "Gốm Chăm",
        r"gom (?:cua )?(?:nguoi )?cham|nguoi cham (?:nan|lam) gom",
        r"nghe|lam|tao (?:hinh|dang)|nguoi tho|nguoi phu nu|truyen thong|do gom|cach|nung|san pham|"
        r"(?:chiec )?(?:binh|lo|hu)|dat set|khoi dat|nan|bang tay|bang cach nao|dung ban xoay|"
        r"(?:ma |van )?khong (?:can |dung |su dung |can dung )?ban xoay|di quanh|trang men",
        "Khi làm gốm Chăm theo lối truyền thống, người phụ nữ đi quanh khối đất, dùng tay nắn thành bình mà không cần bàn xoay.",
        "Quý khách hãy để ý đôi chân người thợ khi chiếc bình dần thành hình. "
        "Gốm để mộc, không tráng men, rồi được nung ngoài trời bằng củi và rơm.",
        "Khi người Chăm nặn một chiếc bình theo lối truyền thống, theo quý khách, chiếc bình hay người thợ sẽ xoay?",
        ("https://ich.unesco.org/en/USL/art-of-pottery-making-of-chm-people-01574?USL=01574",),
        focus=r"nung|trang men",
        focus_answer="Gốm Chăm truyền thống không tráng men. Người thợ nung gốm ngoài trời bằng củi và rơm.",
    ),
    _Note(
        "Đờn ca tài tử Nam Bộ",
        r"don ca tai tu|dan ca tai tu",
        r"nam bo|mien nam|mien tay|song nuoc|(?:cach )?ung tac|giai dieu|nghe nhan|ban don|nhan nha|"
        r"cach choi|cung mot ban|hai nguoi (?:choi|don)|khac nhau|ma|lai|vi sao|tai sao",
        "Trong đờn ca tài tử Nam Bộ, người chơi có thể ứng tác trên giai điệu và nhịp điệu chính của một bản đờn.",
        "Quý khách thử nghe hai người cùng đờn một bản. Có đoạn ta nhận ra ngay nét nhạc quen, lại có chỗ mỗi người nhấn nhá một cách riêng.",
        "Cùng chơi một bản đờn ca tài tử Nam Bộ, theo quý khách, hai người đờn có thể nhấn nhá khác nhau ở đâu?",
        ("https://ich.unesco.org/en/RL/art-of-don-ca-tai-tu-music-and-song-in-south-viet-nam-00733",),
    ),
)


def _phrases(options):
    return re.compile(r"\b(?:" + options + r")\b")


_MATCHERS = tuple((note, _phrases(note.subject), _phrases(note.details)) for note in _NOTES)
_REQUEST = _phrases(
    r"gioi thieu|thuyet minh|giai thich|ke|noi|mo loi|loi dan|tom tat|tim hieu|cau hoi|"
    r"la ai|la gi|gi dac biet|co gi|nhu the nao|the nao|ra sao|vai tro|y nghia|"
    r"vi sao|tai sao|dac trung|dac diem|(?:dip|le) (?:nao|gi)|nhac cu|cach hat|hoi ve|"
    r"cong viec gi|ai vua hat|ai go phach|bang cach nao|de y|chu y|dung ban xoay|"
    r"phan biet|nhan biet|mo ta|ta dong tac|ta cach"
)
# Drop audience framing separately from the topic vocabulary. Match a whole
# phrase so a hypothetical condition, time or booking request stays visible.
_FRAMING = _phrases(
    r"neu (?=(?:cho |voi )?(?:du khach|khach|doan|cac em|hoc sinh)\b)|"
    r"(?:moi |vua )?(?:nghe den|nghe noi ve|biet den|tim hieu ve)|"
    r"(?:bao|nhac|dan|chi) (?:ho|khach|ca doan|cac em)|cho ho|de ho|"
    r"mo ta|(?<!nguoi )ta|dien dat|trinh bay|theo cach|that de hieu"
)
_WORDING = _phrases(
    r"hdvia|tro ly|minh|toi|ban|em|anh|nho|giup|xin|vui long|hay|moi|muon|can|nen|soan|viet|"
    r"goi y|(?:bai )?(?:gioi thieu|thuyet minh)|giai thich|loi dan|mo loi|tom tat|tim hieu|ke|noi|cau hoi|"
    r"(?:chi )?con (?:it|vai|mot vai) phut(?: nua)?|truoc khi|sap toi|sap den|den|roi|khi|tren xe|tai diem|"
    r"du khach|quy khach|khach|ca doan|doan|(?:goi (?:su |tri )?)?to mo|"
    r"qua|lan dau(?: tien)?|moi den|nghe thu|con co|de y|chu y|quan sat|nhac|nhung|cac|"
    r"cac em|cac be|tre em|hoc sinh|thieu nhi|tieu hoc|huong dan vien|dan doan|"
    r"vai net|doi net|mot chut|mot so|ngan gon|ngan|so luoc|that|de hieu|de nho|de hinh dung|don gian|"
    r"van hoa|nghe thuat|dac trung|dac diem|dac biet|dac sac|doc dao|noi bat|thu vi|net rieng|"
    r"dieu|gi|nhu the nao|the nao|ra sao|sao|loi|mot|de|cho|ve|o|tai|cua|la|"
    r"co|voi|trong|thi|va|hoi|duoc|thuong|vao|nghe|biet|nhi|nhe|nha|a"
)
_CHILD = _phrases("cac em|cac be|tre em|hoc sinh|thieu nhi")
_SPEECH = _phrases("tren xe|tai diem|thuyet minh|loi gioi thieu|mo loi|loi dan|(?:voi|cho) (?:du khach|khach|doan)|ca doan")


def heritage_reference(q):
    """Keep the entire question within one documented topic, including its modifiers."""
    if not isinstance(q, str) or not 4 <= len(q) <= 260:
        return
    # Preserve distinctions otherwise lost in accent folding.
    normalized = " ".join(unicodedata.normalize("NFC", q).casefold().split())
    if re.search(r"\b(?:vé|mưa|bão|đặt chỗ|nhà nhạc|vì giảm|vì giám)\b", normalized):
        return
    raw = fold(q)
    if re.search(r"[^a-z ,.:!?…“”'’‘–—\-()\u0022]", raw):
        return
    text = " ".join(re.findall("[a-z]+", raw))
    # A city name alone cannot be narrowed to the bay.
    if re.search(r"\b(?:canh vinh|dao da voi|mat vinh)\b", text):
        text = re.sub(r"(?<!vinh )\bha long\b", "vinh ha long", text)
    # The notes describe music, they do not list repertoire or provide lyrics.
    if not _REQUEST.search(text) or re.search(r"\b(?:cac|nhung) ban don\b", text):
        return
    matches = [(note, subject, details) for note, subject, details in _MATCHERS if subject.search(text)]
    if len(matches) != 1:
        return
    note, subject, details = matches[0]
    # A final yes/no tag is compatible with a documented facet. Keep internal
    # negations for the per-topic patterns, e.g. pottery without a wheel.
    question = text.removesuffix(" khong") if " co " in " " + text else text
    question = _FRAMING.sub(" ", question)
    remainder = details.sub(" ", subject.sub(" ", question))
    if _WORDING.sub(" ", remainder).strip():
        return

    child = bool(_CHILD.search(text))
    ask = text.startswith("cau hoi cho khach ve ")
    spoken = child or ask or bool(_SPEECH.search(text))
    if ask:
        answer = note.question
    else:
        answer = note.summary
        if not re.search(r"\b(?:tom tat|ngan)\b", text):
            answer += " " + note.example
        elif note.focus and _phrases(note.focus).search(text):
            answer = note.focus_answer
        if child:
            answer = "Các em thử hình dung nhé. " + answer.replace("quý khách", "các em").replace("Quý khách", "Các em")
        elif spoken:
            answer = "Thưa quý khách, " + answer[0].lower() + answer[1:]
    topic = "DESTINATION" if note.place else "CULTURE"
    return {"intent": "GUIDE_SCRIPT" if spoken else topic, "field_task": "SITE_REFERENCE",
            "specific_site": note.place, "subjects": [{"name": note.name, "entity_type": "PLACE" if note.place else "CULTURE"}],
            "answer": answer, "guide_sources": list(note.sources), "guide_choices": [],
            "reference_scope": {"name": note.name, "vietnam_topic": topic}}


def heritage_reply(q: str) -> str | None:
    result = heritage_reference(q)
    return result["answer"] if result else None
