"""Evidence-bound ranked retrieval for stable Vietnamese local detail fields.

Ranking proposes a row from an already exact entity/topic pair. An
independent slot contract must match its original reviewed question and
literal evidence. No identity, answer, or publication authority follows
from BM25 or a similarity score.
"""
import re
from datetime import datetime, timezone

from knowledge_recognition import normalize

_NAME = r"[^\W\d_]+(?: [^\W\d_]+){0,10}"
_OPEN = re.compile(r"\b(?:nào|gì|ai|đâu|chưa|không|hoặc|hay|có lẽ|dự kiến|thu hồi|đính chính|này|đó|kia|khác)\b")
_AMBIGUOUS = re.compile(r"\b(?:chưa rõ|chưa xác|không rõ|có lẽ|có thể|tương truyền|dự kiến|thu hồi|đính chính|bất kỳ|nào|gì|ai|đâu|nơi khác|hay|hoặc)\b")

# Each question grammar describes a typed slot, not a list of actual answers.
# Slot variables are matched literally, including Vietnamese diacritics.
_RULES = (
    ("TEMPLE_DIRECTION", "topic:20", "RELIGION", "đối tượng thờ và hướng trấn",
     rf"(?P<site>đền {_NAME}) (?:ở|tại) (?P<local>{_NAME}) thờ ai và trấn giữ hướng nào"),
    ("PALACE_INTERVAL", "topic:12", "HISTORY", "khoảng thời gian xây dựng",
     rf"(?P<site>dinh {_NAME}) (?:ở|tại) (?P<local>{_NAME}) được xây dựng trong khoảng thời gian nào"),
    ("PALACE_USAGE", "topic:12", "HISTORY", "gia đình sử dụng và công năng",
     rf"(?P<site>dinh {_NAME}) (?:ở|tại) (?P<local>{_NAME}) từng được gia đình nào sử dụng và dùng vào việc gì"),
    ("PLANT_MOTIF", "topic:27", "ARCHITECTURE", "họa tiết thực vật",
     rf"trong kiến trúc (?P<site>dinh {_NAME}) (?:ở|tại) (?P<local>{_NAME}) có những họa tiết thực vật gì"),
    ("ROOF_COLOR_MATERIAL", "topic:27", "ARCHITECTURE", "vật liệu mái màu xanh ngọc",
     rf"(?:ở|tại) (?P<site>văn miếu {_NAME}) (?P<local>{_NAME}) màu xanh ngọc trên những mái cong đến từ vật liệu nào"),
    ("FOOD_PAIR", "topic:26", "FOOD", "món dùng kèm",
     rf"(?:ở|tại) (?P<local>{_NAME}) ngoài (?P<excluded>{_NAME}) thì (?P<site>{_NAME}) còn (?:có thể |được )?ăn (?:với|cùng) (?:món )?gì"),
    ("FOOD_TOPPING", "topic:26", "FOOD", "nguyên liệu bánh và phần rắc",
     rf"trong chén (?P<site>bánh {_NAME}) (?P<local>{_NAME}) phần bánh và phần rắc lên trên làm từ gì"),
    ("FOOD_FILLING", "topic:26", "FOOD", "bánh có nhân hay không",
     rf"(?P<site>bánh cuốn {_NAME}?) (?:kiểu )?truyền thống (?:ở|tại) (?P<local>{_NAME}) có nhân không"),
    ("INCENSE_BINDER", "topic:25", "CULTURE", "mục đích lấy lá làm hương",
     rf"vì sao (?:người|thợ) làm hương (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) (?:lại )?(?:đi )?hái lá rừng"),
    ("ROOF_PART_NAME", "topic:27", "ARCHITECTURE", "tên bộ phận đầu mái",
     rf"hai thanh bắt chéo (?:ở|tại) đầu mái nhà sàn (?:của )?người (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) (?:được )?gọi là gì"),
    ("WOODBLOCK_REVERSE", "topic:16", "HISTORY", "lý do khắc chữ ngược",
     rf"vì sao chữ trên mộc bản (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) (?:lại )?được khắc ngược"),
    ("RICE_PAPER_ORDER", "topic:25", "CULTURE", "trình tự nướng và phơi sương",
     rf"người làm bánh tráng (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) phơi sương trước hay sau khi nướng"),
    ("FLOWER_GRAFT", "topic:29", "CULTURE", "cách ghép hoa hồng",
     rf"người trồng hoa (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) (?:đã )?ghép hoa hồng (?:như thế nào|ra sao)"),
    ("POTTERY_FINISH", "topic:25", "CULTURE", "trình tự khắc và phủ màu",
     rf"trên gốm mỹ nghệ (?P<local>{_NAME}) thợ gốm kết hợp khắc hoa văn và tạo màu (?:như thế nào|ra sao)"),
)


def parse_request(question, entity_name):
    if not isinstance(question, str) or not 0 < len(question) <= 280:
        return None
    local = normalize(entity_name)
    if not local:
        return None
    text = normalize(question)
    for kind, facet, intent, label, pattern in _RULES:
        # Bind the complete recognized locality before parsing the remaining
        # slots; never allow a greedy name match to choose a shorter suffix.
        expr = pattern.replace(f"(?P<local>{_NAME})", rf"(?P<local>{re.escape(local)})")
        if not (match := re.fullmatch(expr, text)):
            continue
        parts = match.groupdict()
        if any(_OPEN.search(part) or re.search(r"\b(?:và|này|đó|kia)\b", part)
               for part in parts.values()):
            return None
        return dict(kind=kind, facet=facet, intent=intent, label=label, **parts)
    return None


_PALACE = {"PALACE_INTERVAL", "PALACE_USAGE"}


def can_bind_unindexed(detail, markers):
    """A bounded local fact is not a new geographic identity or map pin."""
    allowed = {"TEMPLE_DIRECTION": "đền", "PALACE_INTERVAL": "dinh",
               "PALACE_USAGE": "dinh", "PLANT_MOTIF": "dinh",
               "ROOF_COLOR_MATERIAL": "miếu"}
    marker = allowed.get(detail["kind"])
    return (marker is not None and list(markers) == [marker]
            and marker in detail.get("site", "").split())


def _compatible(row, detail):
    other = parse_request(row.get("question"), detail["local"])
    if other == detail:
        return True
    return bool(other and other["kind"] in _PALACE and detail["kind"] in _PALACE
                and other["site"] == detail["site"] and other["local"] == detail["local"])


def same_request(row, detail):
    other = parse_request(row.get("question"), detail["local"])
    if other == detail:
        return True
    ids = row.get("origin_candidate_ids")
    return (_compatible(row, detail) and isinstance(ids, list) and len(ids) >= 2
            and all(type(i) is int and i > 0 for i in ids) and len(set(ids)) == len(ids))



def _literal(row, detail):
    if row.get("event_date") is not None or row.get("event_year") is not None:
        return None
    value = row.get("value")
    if not isinstance(value, str) or not value.endswith(".") or re.search(r"[!?;\n]", value):
        return None
    sentences = re.split(r"(?<=\.)\s+", value)
    if len(sentences) > 4:
        return None
    norm = [normalize(s) for s in sentences]
    if any(_AMBIGUOUS.search(n) for n in norm):
        return None
    site = re.escape(detail.get("site", ""))
    local = re.escape(detail["local"])
    kind, domain = detail["kind"], row.get("domain")
    # A negative statement is only admissible for the explicit yes/no slot.
    if kind != "FOOD_FILLING" and any(re.search(r"\b(?:không|chưa|chẳng)\b", n) for n in norm):
        return None

    def single(pattern):
        hits = [s for s, n in zip(sentences, norm) if re.fullmatch(pattern, n)]
        return hits[0] if len(hits) == 1 and len(sentences) == 1 else None

    if kind == "TEMPLE_DIRECTION" and domain == "RELIGION":
        return single(rf"{site} (?:ở|tại) {local} thờ (?:thần|vua) {_NAME} và là đền trấn phía (?:đông|tây|nam|bắc) của kinh thành {_NAME}")
    if kind in _PALACE and domain == "HISTORY":
        match = re.fullmatch(rf"{site} (?:ở|tại) {local} được xây từ năm ([1-9][0-9]{{3}}) đến năm ([1-9][0-9]{{3}})", norm[0])
        if not match or not int(match[1]) <= int(match[2]) <= datetime.now(timezone.utc).year:
            return None
        if kind == "PALACE_INTERVAL":
            return sentences[0] if len(sentences) <= 2 else None
        if len(norm) == 2 and re.fullmatch(
                rf"gia đình {_NAME} và con trai là {_NAME} từng dùng dinh thự (?:ở|tại) {local} làm nơi ở và làm việc", norm[1]):
            return " ".join(sentences)
    if kind == "PLANT_MOTIF" and domain in {"DESTINATION", "ARCHITECTURE"}:
        return single(rf"(?:ở|tại) {site} (?:ở|tại) {local} có các họa tiết nổi hình {_NAME} và {_NAME}")
    if kind == "ROOF_COLOR_MATERIAL" and domain in {"DESTINATION", "ARCHITECTURE"}:
        return single(rf"màu xanh ngọc của mái {site} (?:ở|tại) {local} đến từ ngói {_NAME} làm bằng {_NAME}")
    if kind == "FOOD_PAIR" and domain == "FOOD":
        other = re.escape(detail["excluded"])
        return single(rf"(?:ở|tại) {local} ngoài {other} {site} còn (?:được )?(?:dùng|ăn) (?:cùng|với) {_NAME}")
    if kind == "FOOD_TOPPING" and domain == "FOOD":
        if (len(norm) == 2 and re.fullmatch(rf"{site} chén (?:ở|tại) {local} làm từ {_NAME}", norm[0])
                and re.fullmatch(rf"người bán (?:thường )?rắc {_NAME} lên mặt bánh", norm[1])):
            return value
    if kind == "FOOD_FILLING" and domain == "FOOD":
        return single(rf"{site} truyền thống (?:ở|tại) {local} là loại bánh tráng mỏng (?:không có nhân|có nhân {_NAME})")
    if kind == "INCENSE_BINDER" and domain == "CULTURE":
        return single(rf"(?:thợ|người) làm hương (?:ở|tại) {site} {local} lấy lá {_NAME} về nghiền thành bột làm chất kết dính cho que hương")
    if kind == "ROOF_PART_NAME" and domain in {"DESTINATION", "ARCHITECTURE"}:
        return single(rf"trên mái nhà sàn truyền thống của người {site} (?:ở|tại) {local} cặp thanh gỗ bắt chéo ở đầu hồi có tên là {_NAME}")
    if kind == "WOODBLOCK_REVERSE" and domain == "HERITAGE":
        if (len(norm) == 2 and re.fullmatch(rf"mộc bản {site} (?:ở|tại) {local} dùng để in sách", norm[0])
                and re.fullmatch(r"chữ (?:hán|nôm|quốc ngữ) được khắc ngược trên ván để khi in ra giấy chữ hiện đúng chiều", norm[1])):
            return value
    if kind == "RICE_PAPER_ORDER" and domain == "CULTURE":
        return single(rf"(?:ở|tại) {site} {local} người làm bánh tráng (?:nướng bánh trước rồi mới đem phơi sương|phơi sương trước rồi mới nướng bánh)")
    if kind == "FLOWER_GRAFT" and domain == "PEOPLE":
        return single(rf"người trồng hoa (?:ở|tại) {site} {local} đã ghép giống hồng {_NAME} lên gốc hồng {_NAME}")
    if kind == "POTTERY_FINISH" and domain == "CULTURE":
        return single(rf"một cách trang trí gốm {local} là khắc hoa văn lên thân gốm rồi phủ men tạo màu trước khi nung")
    return None


def project(row, detail):
    return _literal(row, detail) if same_request(row, detail) else None


def competing(row, detail):
    """A competing exact field assertion may have differently worded prompts."""
    if _compatible(row, detail) or _literal(row, detail):
        return True
    # Conservative conflict protection: a second claim about the same name
    # and specific predicate is a hold even if it cannot pass the grammar.
    text = normalize(row.get("value"))
    site = detail.get("site", detail["local"])
    def phrase(needle):
        return (" " + needle + " ") in (" " + text + " ")
    markers = {
        "TEMPLE_DIRECTION": ("thờ", "trấn"),
        "PALACE_INTERVAL": ("được xây", "khởi công", "xây dựng"),
        "PALACE_USAGE": ("làm nơi ở", "dùng dinh thự"),
        "PLANT_MOTIF": ("họa tiết",),
        "ROOF_COLOR_MATERIAL": ("màu xanh ngọc", "ngói"),
        "FOOD_PAIR": ("ăn", "dùng cùng", "dùng với"),
        "FOOD_TOPPING": ("làm từ", "rắc"),
        "FOOD_FILLING": ("có nhân", "nhân bánh"),
        "INCENSE_BINDER": ("kết dính", "lá rừng", "lấy lá"),
        "ROOF_PART_NAME": ("bắt chéo", "đầu hồi"),
        "WOODBLOCK_REVERSE": ("khắc ngược",),
        "RICE_PAPER_ORDER": ("phơi sương", "nướng bánh"),
        "FLOWER_GRAFT": ("ghép giống", "gốc hồng", "ghép hoa"),
        "POTTERY_FINISH": ("khắc hoa văn", "phủ men"),
    }
    return phrase(site) and phrase(detail["local"]) and any(phrase(m) for m in markers[detail["kind"]])


def ranked_candidates(rows, job):
    """Use BM25 first, then RRF for discovery; never use rank as authority.

    The caller must check uniqueness over ALL rows first, then run the normal
    evidence projection and confirm the exact revision through the ledger.
    """
    from qa.hybrid_review_search import ReviewIndex

    if len(rows) > 2000:
        return ()
    try:
        index = ReviewIndex(rows, now=datetime.now(timezone.utc), max_rows=2000)
        question = job["site_detail"]["question"]
        entity_ids = {job["entity"]["entity_id"]}
        primary = index.search(question, entity_ids=entity_ids, method="bm25", limit=5)
        shadow = index.search(question, entity_ids=entity_ids, method="hybrid", limit=5)
    except (ValueError, TypeError, KeyError, RuntimeError):
        return ()
    keys = {(lead.knowledge_id, lead.revision) for lead in primary + shadow
            if lead.topic_id == job["facet"]}
    return tuple(row for row in rows if (row.get("knowledge_id"), row.get("revision")) in keys)
