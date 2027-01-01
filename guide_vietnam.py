"""Editorial tour introductions. Local catalogues are never treated as live evidence."""
import re
import unicodedata
from functools import lru_cache
from destination_catalog import DESTINATIONS
from province_data import PROVINCES_CURRENT
from guide_reference import CARDS, TOPICS, fold, reference_reply

# The regional names here set the scope of each introduction, not route coordinates.
# Do not infer administrative containment by reversing tourism hub lists.
SITES = {
    "Văn Miếu – Quốc Tử Giám": (
        "Hà Nội",
        "Văn Miếu – Quốc Tử Giám ở Hà Nội còn giữ 82 tấm bia tiến sĩ ghi tên và quê quán của những người thi đỗ ngày trước. "
        "Hai dãy bia nằm hai bên giếng, nhắc chúng ta về cách người xưa tôn vinh việc học.",
        "https://vanmieu.gov.vn/vi/doctoral-stelae-garden"),
    "Dinh Độc Lập": (
        "TP. Hồ Chí Minh",
        "Dinh Độc Lập ở TP. Hồ Chí Minh do kiến trúc sư Ngô Viết Thụ thiết kế. "
        "Mời quý khách nhìn lên tầng hai. Bức rèm ở đây làm bằng đá, có hình những đốt trúc. "
        "Những khoảng hở giữa các đốt trúc giúp điều tiết ánh sáng đi vào bên trong dinh.",
        "https://dinhdoclap.gov.vn/kien-truc-dinh-doc-lap/"),
    "Tràng An": (
        "Ninh Bình",
        "Tràng An thuộc tỉnh Ninh Bình. Khách thường ngồi đò, còn gọi là thuyền, len giữa các dãy núi đá vôi và đi xuyên hang. "
        "Khi thuyền ra khỏi cửa hang, quý khách thử nhìn xem mặt nước và vách núi mở ra trước mắt khác thế nào so với lúc ở trong hang.",
        "https://vietnamtourism.gov.vn/post/67417"),
    "Chợ nổi Cái Răng": (
        "Cần Thơ",
        "Ở chợ nổi Cái Răng trên sông Cần Thơ, quý khách thử nhìn lên những cây sào dựng trên ghe. "
        "Đó là cây bẹo. Người bán treo nông sản lên cao để người mua từ xa biết ghe mình bán gì. "
        "Giữa chợ trên sông, bảng hiệu lại chính là món hàng.",
        "https://dt.gov.vn/data/cho-noi-cai-rang"),
    "Chùa Cầu": (
        "Hội An",
        "Chùa Cầu ở Hội An còn có tên là cầu Nhật Bản. Quý khách hãy nhìn từ bên hông cầu để thấy phần chùa nhô ra ở giữa. "
        "Chính sự kết hợp giữa hai công trình trong cùng một kiến trúc đã gợi nên tên gọi Chùa Cầu.",
        "https://hoianheritage.danang.gov.vn/index.php/vi/bao-chi/bao-chi-ve-di-san/chua-cau-404.html"),
    "Cầu Rồng": (
        "Đà Nẵng",
        "Cầu Rồng ở Đà Nẵng mang tên này vì cây cầu được tạo hình như một con rồng. "
        "Quý khách nhìn dọc theo thân cầu sẽ thấy dáng rồng uốn lượn qua sông Hàn, đầu ngẩng về phía biển.",
        "https://danang.gov.vn/web/dng/-/toan-canh-cau-rong-tu-tren-cao-i"),
    "Thác Bản Giốc": (
        "Cao Bằng",
        "Thác Bản Giốc ở Cao Bằng nằm trên dòng Quây Sơn. Trước khi đổ xuống thành thác, con sông uốn qua những cánh đồng. "
        "Quý khách thử hình dung hai dáng vẻ rất khác nhau của cùng một dòng nước.",
        "https://vietnamtourism.gov.vn/post/38706"),
    "Pác Bó": (
        "Cao Bằng",
        "Khi nhắc đến Pác Bó ở Cao Bằng, có hai tên gọi thường đi cùng nhau là núi Các Mác và suối Lê Nin. "
        "Bên dòng suối này, Chủ tịch Hồ Chí Minh từng ngồi câu cá trong thời gian ở Pác Bó.",
        "https://dsvh.gov.vn/di-tich-lich-su-pac-bo-2950"),
    "Tháp Bà Ponagar": (
        "Nha Trang",
        "Tháp Bà Ponagar ở Nha Trang nằm trên một ngọn đồi bên cửa sông Cái. "
        "Quý khách thử nhìn từ phía dòng sông để hình dung vị trí của cụm tháp trong cảnh quan cửa biển.",
        "https://csdl.vietnamtourism.gov.vn/dest/?item=510"),
}
# Broad topics only. Names with homonyms remain with the entity resolver.
_LOCAL = "HDVIA Destination Catalog"
_HUBS = "HDVIA Province Catalog 2026"
EXCLUDED_HUBS = {"Mỹ Sơn", "Yên Tử", "Phong Nha", "Quận 1"}
_DISHES = {
    "Đà Nẵng": (("mì Quảng", "bánh tráng cuốn thịt heo", "bún chả cá"), "https://danang.nssc.gov.vn/banh-trang-cuon-thit-heo-da-nang/"),
    "Hội An": (("cao lầu", "cơm gà Hội An", "bánh mì"), "https://vietnam.travel/things-to-do/4-must-try-dishes-in-hoi-an/"),
    "Huế": (("bún bò Huế", "cơm hến", "bánh bèo", "bánh nậm", "bánh lọc"), _LOCAL),
    "Hà Nội": (("phở", "bún chả", "chả cá", "bánh cuốn"), _LOCAL),
    "TP. Hồ Chí Minh": (("cơm tấm", "bánh xèo", "hủ tiếu", "phá lấu"), _LOCAL),
}
_FIELDS = {"CULTURE":"culture", "HISTORY":"history", "FOOD":"food", "DESTINATION":"overview"}
_NUMBERS = {"hai":2, "ba":3, "bon":4, "nam":5, "2":2, "3":3, "4":4, "5":5}
_PREFIX = re.compile(
    r"(?:(?:ban |em )?(?:hay |giup toi |giup minh |nen )?)"
    r"(?:(?:ke ten|goi y|ke|soan|viet|tim hieu|noi|tom tat|gioi thieu|thuyet minh)"
    r"(?: (?:cho|giup) (?:toi|minh|khach|doan))? )?"
    r"(?:(?:mot |vai |doi |mot vai )?(?:bai |loi |doan )?(?:thuyet minh |gioi thieu |net ))?"
    r"(?:tren xe |tai diem )?(?:ngan gon |ngan |so luoc |vai net |doi net )?"
    r"(?:ve |cho khach |dieu gi dac biet ve )?")
_TOPIC = re.compile(r"(?:(hai|ba|bon|nam|[2-5]) )?(lich su|van hoa|am thuc|dac san|mon ngon|mon an|diem tham quan|diem den|diem noi bat|noi nen ghe)(?: noi bat| tieu bieu| dia phuong)?")
_KIND = {"lich su":"HISTORY", "van hoa":"CULTURE", "am thuc":"FOOD", "dac san":"FOOD", "mon ngon":"FOOD", "mon an":"FOOD"}


@lru_cache(maxsize=1)
def _index():
    from guide_source_cycle import site_cards
    SITES.update(site_cards())
    places = {row["name"]: row for row in DESTINATIONS}
    hubs = {}
    names = {fold(n): n for n in places if n not in EXCLUDED_HUBS}
    for row in PROVINCES_CURRENT:
        name = re.sub(r"^(?:Tỉnh|Thành phố) ", "", row["name"])
        if name == "Hồ Chí Minh":
            name = "TP. Hồ Chí Minh"
        hubs[name] = tuple(p for p in row["tourism_hubs"] if p not in EXCLUDED_HUBS and p != name)
        names[fold(row["name"])] = name
        if name != "TP. Hồ Chí Minh":
            names[fold(name)] = name
    for alias in ("TP HCM","TP.HCM","TPHCM","Sài Gòn"):
        names[fold(alias)] = "TP. Hồ Chí Minh"
    for site,(region,_,_) in SITES.items():
        for alias in (site,site + " " + region,site + " ở " + region):
            names[fold(alias)] = site
    for place in ("Sài Gòn", "TP HCM", "TPHCM", "Thành phố Hồ Chí Minh"):
        for sep in (" ", " o ", " tai "):
            names["dinh doc lap" + sep + fold(place)] = "Dinh Độc Lập"
    for alias in ("van mieu ha noi", "van mieu o ha noi", "quoc tu giam ha noi"):
        names[alias] = "Văn Miếu – Quốc Tử Giám"
    for alias in places.get("Bà Nà Hills", {}).get("aliases", ()):
        names.setdefault(fold(alias), "Bà Nà Hills")
    names.update({"thap ba po nagar":"Tháp Bà Ponagar", "ban gioc":"Thác Bản Giốc", "pho co hoi an":"Hội An"})
    return places, hubs, names


_BOAT_QUESTION = re.compile(
    r"trang an(?: (?:thuoc|o) tinh nao[,?]? (?:va |con )?)?"
    r"(?: ?(?:du )?khach )?(?:thuong )?(?:di )?(?:tham quan|di) bang (?:phuong tien )?gi"
)


_MEAL = re.compile(
    r"(?:(?:toi|minh) )?(?:(?:dan|dua) (?:doan|khach) )?(?:toi |den |o |tai )?"
    r"(?P<place>[a-z ]{2,42}?)[, ]+"
    r"(?:(?:doan|khach|minh|toi) )?(?:muon |nen |co )?(?:thu )?"
    r"(?:bua sang|an sang|diem tam)(?: dan da| kieu dia phuong| mon gi| gi| an gi)?"
    r"(?:,? (?:goi y|nhac|ke ten)(?: giup| cho)?(?: toi|minh)? (?:vai|mot so|hai|2) mon)?"
)
_BREAKFAST = {
    "Huế": ("bún bò Huế", "cơm hến"),
    "Hà Nội": ("phở", "bánh cuốn"),
    "TP. Hồ Chí Minh": ("cơm tấm", "hủ tiếu"),
    "Hội An": ("cao lầu", "bánh mì"),
    "Đà Nẵng": ("mì Quảng", "bún chả cá"),
}


_CAKE = re.compile(
    r"(?:(?:cho (?:toi|minh) |khach )?hoi |gioi thieu (?:ve )?|noi ve )?"
    r"(?:(?:o |tai )?can tho,? )?(?:mon )?banh cong(?: (?:o |tai |cua )?can tho)?"
    r"(?:(?:,? | va )(?:thuong |duoc |thi )?(?:lam (?:tu|bang)|co|gom|dung|an (?:kem |chung )?(?:voi )?|cham (?:voi )?)"
    r" *(?:(?:nhung )?(?:nguyen lieu|thanh phan|mon|rau|nuoc cham) )?(?:nao|gi)){0,2}"
)
_DINH_NAME = re.compile(
    r"(?:(?:khach |cho toi )?hoi[, :]+)?"
    r"(?:(?:tai sao|vi sao|sao) (?:noi nay |dinh nay |o day )?(?:lai |duoc )?"
    r"(?:goi (?:la )?|mang ten |co ten (?:la )?|dat ten (?:la )?|doi ten (?:thanh )?)"
    r"|(?:y nghia|nguon goc|lich su) (?:cua )?(?:cai ten|ten goi|ten) )"
    r"dinh doc lap(?: (?:o |tai )?(?:sai gon|tp\.? hcm))?(?: la gi| tu dau)?"
    r"|(?:ten goi |cai ten |ten )?dinh doc lap (?:co y nghia gi|co tu dau|bat nguon tu dau|vi sao (?:co ten|goi) nhu vay)"
)


def _parse_request(q, names):
    # Closed grammar. Do not answer a compound fare, safety or date question
    # with a travel description simply because it contains a location.
    q = re.sub(r"[, ]+(?:nhe|nhi|nha|voi|giup toi|giup minh|a)$", "", q)
    q = re.sub(r"^(?:ban |em |hdvia )?(?:hay |giup toi |giup minh |vui long )", "", q)
    q = re.sub(r"[, ]+(?:danh )?cho (?:doan khach|khach|du khach|ca doan|doan) (?:moi |lan dau (?:tien )?)"
               r"(?:ghe(?: choi| tham| tham quan)?|toi|den|tham quan)(?: day| noi day| noi nay)?$", "", q)
    q = re.sub(r"^(?:ke|noi|giai thich|tom tat)(?: ngan gon| ngan)?(?: giup (?:minh|toi))? (?=(?:tai sao|vi sao|sao) )", "", q)
    q = re.sub(r"\bco ten goi (?:la )?", "co ten ", q)
    q = re.sub(r"\b(?:ben trong co gi|co gi ben trong|nhan co gi|co nhan gi)\b", "co gi", q)
    q = re.sub(r"\bgi ngon$", "gi", q)
    if _DINH_NAME.fullmatch(q):
        return "Dinh Độc Lập","NAMING",None
    if _CAKE.fullmatch(q) and "can tho" in q:
        return "Cần Thơ","CAKE",None
    q = re.sub(r"\s*[-–—]\s*", " – ", q)
    q = re.sub(r"\bvan mieu quoc tu giam\b", "van mieu – quoc tu giam", q)
    q = re.sub(r",? (?:danh )?cho (?:doan|khach|doan khach) lan dau (?:den|toi) (.+)$",
               lambda m: " o " + m[1] if m[1] in names else m[0], q)
    meal = _MEAL.fullmatch(q)
    if meal and names.get(meal["place"]) in _BREAKFAST:
        return names[meal["place"]], "BREAKFAST", None
    sights = re.fullmatch(r"(?:o |tai )?(.+?) co (?:nhung |cac )?(?:dia )?diem (?:tham quan|du lich|noi bat) nao", q)
    if sights and sights[1] in names:
        return names[sights[1]],"SIGHTS",None
    q = re.sub(r"^(?:khach hoi |cho toi hoi )?(?:tai sao|vi sao) (?:lai )?goi (?:la )?", "", q)
    q = re.sub(r"(?:[?.!, ]+(?:tra loi sao cho ngan gon|ngan gon|cho khach|cho doan|cho doan khach lan dau den mien tay|de toi gioi thieu cho doan|cho doan khach|nhe|nhi|voi))$", "", q)
    q = _PREFIX.sub("", q, count=1).strip()
    if _BOAT_QUESTION.fullmatch(q):
        return "Tràng An","DESTINATION",None
    if q in names:
        return names[q],"DESTINATION",None
    location = re.fullmatch(r"(.+?) (?:o dau|thuoc tinh nao|nam o dau|thuoc tinh thanh nao)", q)
    if location and names.get(location[1]) in SITES:
        return names[location[1]],"DESTINATION",None
    q = re.sub(r" (?:co gi noi bat|co gi dac biet|co gi hay|co gi|nhu the nao|la gi|co nhung gi)$", "", q)
    if q in names:
        return names[q],"DESTINATION",None
    for head in (True, False):
        chunks = q.split()
        for size in range(1, min(len(chunks), 7)):
            part, name = ((" ".join(chunks[:size]), " ".join(chunks[size:])) if head else
                          (" ".join(chunks[-size:]), " ".join(chunks[:-size])))
            if head:
                name = re.sub(r"^(?:o|tai|cua|ve|khi den) ", "", name)
            else:
                name = name.removesuffix(" co")
            label = _TOPIC.fullmatch(part)
            if label and name in names:
                return names[name], _KIND.get(label[2], "SIGHTS"), _NUMBERS.get(label[1])
    return None


_SITE_PURPOSE = re.compile(
    r"(?P<label>[^,;.!?]{2,120}) có gì (?:đặc biệt|nổi bật)(?:,| và|, và) "
    r"(?:(?:vì sao|tại sao) (?:nó )?(?:lại )?được xây(?: dựng)?|"
    r"(?:nó )?được xây(?: dựng)? để làm gì)[?.!]*"
)
_BUILT_SITES = {"Văn Miếu – Quốc Tử Giám", "Dinh Độc Lập", "Chùa Cầu", "Cầu Rồng",
                "Tháp Bà Ponagar", "Đoan Môn", "Địa đạo Vịnh Mốc", "Bảo tàng Chứng tích Chiến tranh"}


def compound_site(message):
    """Only a single exact site, optionally qualified by its own region."""
    if len(message) > 240:
        return
    match = _SITE_PURPOSE.fullmatch(" ".join(unicodedata.normalize("NFC", message).casefold().split()))
    if not match:
        return
    _index()
    matches = [name for name, (region, _, _) in SITES.items()
               if name in _BUILT_SITES and match["label"] in (
                   name.casefold(), f"{name} ở {region}".casefold(), f"{name} tại {region}".casefold())]
    if len(matches) == 1:
        return matches[0]


def reference(message):
    """Return a scoped editorial answer or None so the next specialist can run."""
    if not isinstance(message,str) or not 2 <= len(message) <= 240:
        return
    from guide_study import study_reference
    if reading := study_reference(message):
        return reading
    from guide_travel import travel_reference
    if brief := travel_reference(message):
        return brief
    from guide_heritage import heritage_reference
    if note := heritage_reference(message):
        return note
    from guide_region import STORIES, regional_reference
    q = fold(message)
    places, hubs, names = _index()
    child = bool(re.search(r" (?:cho|danh cho) (?:tre em|cac be|hoc sinh(?: tieu hoc)?)$", q))
    if child:
        q = q.rsplit(" cho ",1)[0].removesuffix(" danh")
    ask = q.startswith("cau hoi cho khach ve ")
    q = q.removeprefix("cau hoi cho khach ve ")
    site = compound_site(message)
    parsed = (site, "DESTINATION", None) if site else _parse_request(q,names)
    if not parsed or (parsed[1] == "CULTURE" and parsed[0] not in CARDS):
        if story := regional_reference(message):
            return story
    if not parsed:
        from guide_retrieval import retrieve
        return retrieve(message, SITES)
    name,kind,count = parsed
    if count and kind not in {"FOOD", "SIGHTS"}:
        return
    spoken = bool(re.search(r"\b(?:thuyet minh|loi gioi thieu|loi dan)\b", q))
    short = q.startswith("tom tat ") or "ngan gon" in q
    if name in CARDS and not count and kind in TOPICS:
        base = ("thuyết minh " if spoken else "tóm tắt " if short else "")
        return reference_reply(base+TOPICS[kind]+" của "+name)
    card = places.get(name,{})
    refs = []
    if kind == "NAMING":
        text = ("Tên Dinh Độc Lập thay cho tên cũ là Dinh Norodom. Sau khi phía Pháp bàn giao dinh năm 1954, "
                "Ngô Đình Diệm quyết định đổi tên dinh. Tư liệu của di tích xác nhận việc đổi tên, "
                "nhưng chưa nêu lý do cụ thể ông chọn hai chữ “Độc Lập”.")
        refs = ["https://dinhdoclap.gov.vn/di-tich-lich-su-dinh-doc-lap/"]
        kind = "DESTINATION"
        short = False
    elif kind == "CAKE":
        text = ("Bánh cống Cần Thơ thường làm từ bột gạo, đậu xanh và tôm. Một số nơi còn thêm thịt băm. "
                "Khi ăn, quý khách có thể cuốn miếng bánh với rau sống, rồi chấm nước mắm chua ngọt.")
        refs = ["https://canthotourism.vn/vi/detailnews/?id=news_473&t=mon-ngon-can-tho",
                "https://canthotourism.vn/vi/detailrestaurant/?id=4302"]
        kind = "FOOD"
    elif name == "Cao Bằng" and kind == "DESTINATION":
        text = ("Cao Bằng nằm ở vùng núi Đông Bắc, nơi có Công viên địa chất Non nước Cao Bằng. "
                "Một điểm đáng ghé là thác Bản Giốc. Quý khách thử hình dung dòng Quây Sơn uốn quanh đồng ruộng "
                "trước khi đổ xuống thành thác.")
        refs = ["https://caobang.gov.vn/doi-ngoai/hoi-dam-hop-tac-giua-cvdc-toan-cau-unesco-non-nuoc-cao-bang-viet-nam-va-lac-nghiep-phuong-son-tr-870538",
                SITES["Thác Bản Giốc"][2]]
    elif kind == "DESTINATION" and name in SITES:
        _,text,source = SITES[name]
        if site:
            text += f"\nMình chưa có đủ căn cứ để xác nhận lý do xây dựng {name}."
        refs = [source]
    elif kind == "BREAKFAST":
        dishes = _BREAKFAST[name]
        text = f"Ăn sáng ở {name}, đoàn có thể thử {dishes[0]} hoặc {dishes[1]}."
        refs = [_DISHES[name][1]]
        if name == "Huế":
            refs.append("https://svhttdl.hue.gov.vn/tin-trong-tinh/hue-diem-den-am-thuc-hang-dau-the-gioi-2025.html")
        kind = "FOOD"
    elif kind == "FOOD" and name in _DISHES:
        dishes,source = _DISHES[name]
        if count and count > len(dishes):
            return
        text = f"Ở {name}, quý khách có thể thử " + ", ".join(dishes[:count]) + "."
        refs = [source]
    elif count and kind == "FOOD":
        return
    elif kind in {"DESTINATION","SIGHTS"}:
        items = card.get("highlights") or hubs.get(name,())
        if count and count > len(items):
            return
        bits = []
        if kind == "DESTINATION" and card.get("overview"):
            bits.append(card["overview"])
            refs.append(_LOCAL)
        elif kind == "DESTINATION" and name in STORIES:
            bits.append(STORIES[name].story)
            refs.append(STORIES[name].source)
        if items:
            refs.append(_LOCAL if card.get("highlights") else _HUBS)
            bits.append("Các điểm có thể tìm hiểu gồm " + ", ".join(items[:count or 3]) + ".")
        if not bits:
            return
        text = name + ". " + " ".join(bits)
    else:
        value = card.get(_FIELDS.get(kind,""))
        if not value:
            return
        refs = [_LOCAL]
        text = f"{TOPICS[kind].capitalize()} ở {name}. {value}"
    if short:
        text = re.split(r"(?<!TP\.)(?<=\.) ",text,1)[0] if name in SITES else (
            name + ". " + card["overview"] if kind == "DESTINATION" and card.get("overview") else text)
    if ask:
        points = card.get("highlights") or hubs.get(name, ())
        point = points[0] if points and kind == "SIGHTS" else name
        if point == "Chợ nổi Cái Răng":
            text = "Khi tới Chợ nổi Cái Răng, quý khách thử đoán xem người bán trên ghe làm cách nào để khách từ xa biết họ đang bán gì?"
            refs = [SITES[point][2]]
        else:
            text = f"Khi đến {point}, quý khách muốn khám phá điều gì đầu tiên và vì sao?"
    elif child:
        if name == "Văn Miếu – Quốc Tử Giám":
            text = ("Các em có biết ở Văn Miếu – Quốc Tử Giám, tên những người thi đỗ ngày xưa được khắc lên đá không? "
                    "Ở đây còn 82 tấm bia như thế. Ngoài tên, trên bia còn ghi quê của từng người. "
                    "Nếu tìm thấy tên một người cùng quê mình trên bia, các em sẽ cảm thấy thế nào?")
        else:
            text = f"Các em ơi, mình cùng tìm hiểu {name} nhé! " + text.removeprefix(name + ". ").replace("Quý khách", "Các em").replace("quý khách", "các em")
            text += " Các em nhớ nhất chi tiết nào trong câu chuyện vừa rồi?"
    elif spoken:
        if text.startswith(name + " "):
            text = "Thưa quý khách, " + text
        else:
            text = f"Thưa quý khách, mời cả đoàn cùng tìm hiểu {name}. " + text.removeprefix(name+". ")
    topic = TOPICS.get(kind,"điểm tham quan" if kind=="SIGHTS" else "")
    spoken = spoken or child or ask
    choices = [] if spoken else ["Thuyết minh tại điểm về "+" ".join(filter(None,[topic,name]))]
    supplementary = {}
    if name == "Tràng An" and _BOAT_QUESTION.fullmatch(_PREFIX.sub("",q,count=1).strip()):
        supplementary["additional_reference"] = (
            "Tham khảo về cách tham quan. Khách thường ngồi đò hoặc thuyền len giữa các dãy núi đá vôi và đi xuyên hang."
        )
    return {**supplementary, "specific_site":name in SITES, "intent":"GUIDE_SCRIPT" if spoken else ("DESTINATION" if kind=="SIGHTS" else kind),
            "subjects":[{"entity_type":"PLACE","name":name}],
            "answer":text,"guide_sources":list(dict.fromkeys(refs)),"guide_choices":choices,
            "reference_scope":{"name":name,"vietnam_topic":kind}, "field_task":"SITE_REFERENCE"}


def continue_scope(message,scope):
    name = scope["name"]
    kind = scope["vietnam_topic"]
    if kind == "TRAVEL":
        from guide_travel import continuation
        return continuation(message,scope)
    if kind == "STUDY":
        from guide_study import continuation
        return continuation(message, scope)
    q = fold(message)
    q = re.sub(r"[, ]+(?:nhe|nha|voi)$", "", q)
    topic = TOPICS.get(kind, "điểm tham quan" if kind=="SIGHTS" else "")
    if kind == "STORY":
        topic = "câu chuyện văn hóa"
    subject = " ".join(filter(None,[topic,name]))
    if re.fullmatch(
            r"(?:ke|viet|noi|giai thich|thuyet minh)(?: lai)?(?: sao)? (?:cho|de) (?:may |cac |doan )?"
            r"(?:be|em|hoc sinh|tre em|thieu nhi)(?: tieu hoc| lop [1-5])?(?: de hieu| hieu)?"
            r"(?:,? (?:cuoi doan |cuoi bai |roi )?(?:dat cau hoi|hoi)(?: (?:cac )?(?:em|be))?(?: mot cau)?)?", q):
        return "Giới thiệu " + subject + " cho học sinh"
    if re.fullmatch(
            r"(?:noi|ke|viet|tom tat|rut gon)(?: lai)?(?: ngan gon| ngan hon| that ngan)?"
            r"(?: nhu (?:luc |khi )?(?:toi |minh )?(?:dang )?cam (?:micro|mic)(?: ay)?| (?:cho khach nghe|tren xe|qua micro))", q):
        return "Thuyết minh ngắn gọn về " + subject
    if re.fullmatch(
            r"(?:(?:chon|lay) (?:mot|1) diem(?: trong so do| trong danh sach)?[, ]+)?"
            r"(?:goi y |soan |viet |dat )?(?:mot |1 )?cau(?: hoi)? (?:de (?:toi |minh )?hoi |cho |hoi )"
            r"(?:du khach|khach|ca doan|doan)(?: tren xe| tai diem)?", q):
        return "Câu hỏi cho khách về " + subject
    if re.fullmatch(r"(?:con |the )?(?:am thuc|van hoa|lich su)(?: thi sao)?", q):
        return next((t + " " + name for t in TOPICS.values() if fold(t) in q),None)
    if q in {"viet thanh bai thuyet minh tai diem", "viet thanh bai thuyet minh tren xe","rut gon lai"}:
        style = "tóm tắt" if q=="rut gon lai" else ("thuyết minh tại điểm" if q.endswith("tai diem") else "thuyết minh trên xe")
        return " ".join(filter(None,[style,topic,name]))
