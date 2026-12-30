"""Decompose reviewed multi-fact claims into exact source-bound fields.

A source row is never relabelled or rewritten. Retrieval is restricted to its
original entity/topic and a compatible, independently parsed question family.
A projection is a verbatim sentence (or adjacent sentences only for anaphora),
not a generated answer or a new independently verified claim.
"""
import re
from knowledge_recognition import normalize

_WORD = r"[^\W\d_]+"
_NAME = rf"{_WORD}(?: {_WORD}){{0,10}}"
_UNCERTAIN = re.compile(r"\b(?:không|chưa|chẳng|có lẽ|có thể|dự kiến|đính chính|thu hồi|hoặc|hay|nào|gì|ai|vân vân|tạm ghi|bất kỳ)\b")
_QUERY_PATTERNS = (
    ("INSCRIPTION", "COUNT_SCRIPT", "topic:16", "HISTORY", "số chữ và loại văn tự",
     rf"bài khắc trên bia (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) có bao nhiêu chữ và viết bằng chữ gì"),
    ("INSCRIPTION", "RELOCATION", "topic:16", "HISTORY", "lý do di dời bia",
     rf"vì sao (?:người ta )?(?:phải )?tách bia (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) ra khỏi vách núi"),
    ("INSCRIPTION", "REPLICA_SITES", "topic:16", "HISTORY", "nơi đặt bản sao bia",
     rf"(?:các )?bản sao bia (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) (?:đã )?được đặt (?:ở|tại) (?:những )?đâu"),
    ("FISHING_VILLAGE", "LIVELIHOOD", "topic:17", "PEOPLE", "nghề nghiệp của nhóm cư dân",
     rf"(?:ở|tại) (?P<local>{_NAME}) ngư dân (?P<site>{_NAME}) gắn với những nghề nào"),
    ("FISHING_VILLAGE", "FISH_MATERIAL", "topic:17", "PEOPLE", "loại cá dùng làm nước mắm",
     rf"người làm nước mắm (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) thường dùng loại cá nào"),
    ("TOWER", "ENTRANCE", "topic:27", "ARCHITECTURE", "hướng lối vào và các mặt tháp",
     rf"tháp phía nam (?:ở|tại) (?P<site>{_NAME}) zzcommafieldzz (?P<local>{_NAME}) có bốn mặt(?: zzcommafieldzz)? vậy lối vào ở mặt nào"),
    ("TOWER", "MATERIAL_JOIN", "topic:27", "ARCHITECTURE", "vật liệu và cách xếp gạch",
     rf"quan sát tường tháp (?P<site>{_NAME}) (?:ở|tại) (?P<local>{_NAME}) có thể nhận thấy gì về vật liệu và cách xếp gạch"),
)


def parse_field(question):
    if not isinstance(question, str) or not 0 < len(question) <= 280:
        return None
    text = normalize(question)
    for family, field, facet, intent, label, expr in _QUERY_PATTERNS:
        # Preserve the explicit delimiter between site and locality. A
        # multi-word province cannot be greedily consumed by the site name.
        candidate = normalize(question.replace(",", " zzcommafieldzz ")) if field == "ENTRANCE" else text
        if match := re.fullmatch(expr, candidate):
            parts = match.groupdict()
            if any(_UNCERTAIN.search(part) or re.search(r"\b(?:và|này|đó|kia|khác)\b", part)
                   for part in parts.values()):
                return None
            return dict(family=family,field=field,facet=facet,intent=intent,label=label,**parts)
    return None


def compatible_source_question(row, detail):
    stored = parse_field(row.get("question"))
    return bool(stored and all(stored[k] == detail[k] for k in ("family","site","local","facet")))


def cross_field_lineage(row, detail):
    if not compatible_source_question(row,detail):
        return False
    stored = parse_field(row["question"])
    if stored["field"] == detail["field"]:
        return True
    # A different original question is eligible only for a genuine approved
    # multi-candidate bundle, never a single unrelated reviewed fact.
    ids = row.get("origin_candidate_ids")
    return (isinstance(ids,list) and len(ids)>=2 and all(type(k) is int and k>0 for k in ids)
            and len(set(ids)) == len(ids))


def _sentences(raw):
    if not isinstance(raw,str) or not raw.endswith(".") or re.search(r"[!?;\n]",raw):
        return []
    return re.split(r"(?<=\.)\s+",raw)


def _one(matches):
    # Multiple matching statements can disagree; do not break ties by rank.
    return matches[0] if len(matches)==1 else None


def project_field(row, detail):
    """Return a verbatim span from the selected revision or nothing.

    The caller checks complete row/provenance eligibility and uniqueness.
    No text of another entity or adjacent record is ever stitched into it.
    """
    if not cross_field_lineage(row,detail):
        return None
    if detail["field"] == "REPLICA_SITES" and not _replica_context(row, detail):
        return None
    return _one(_literal_candidates(row, detail))


def competing_field_assertion(row, detail):
    """A differently worded stored question must not conceal a competing value."""
    if detail["field"] == "REPLICA_SITES":
        # Even a denied, incomplete or differently phrased assertion competes.
        value = " " + normalize(row.get("value")) + " "
        return " bản sao bia " + detail["site"] + " " in value
    return bool(_literal_candidates(row, detail))


def _replica_span(sentence, detail):
    """The place in the title is the origin. Each copy needs its own named site."""
    site, local = (re.escape(detail[k]) for k in ("site", "local"))
    prefix = rf"bản sao bia {site} (?:ở|tại) {local} (?:đã )?được đặt (?:ở|tại) "
    match = re.fullmatch(prefix + r"([^.,;!?]+)\.", sentence, re.I)
    if not match or _UNCERTAIN.search(sentence.lower()):
        return False
    destinations = match[1].split(" và ")
    if not 1 <= len(destinations) <= 3 or len(set(destinations)) != len(destinations):
        return False
    landmark = r"(?:khu vực )?(?:tượng đài|di tích|bảo tàng|nhà lưu niệm|đền|chùa)"
    for target in destinations:
        parts = re.fullmatch(landmark + rf" ({_NAME}) (?:ở|tại) ({_NAME})", target)
        if (not parts or any(len(name.split()) > 6 or not all(w.istitle() for w in name.split())
                             for name in parts.groups())):
            return False
    return True


def _replica_context(row, detail):
    ids = row.get("origin_candidate_ids")
    citations = row.get("provenance")
    scope = normalize(row.get("scope"))
    name = "bia " + detail["site"]
    if (not isinstance(ids, list) or len(ids) != 3 or not all(type(i) is int and i > 0 for i in ids)
            or len(set(ids)) != 3 or len(set(row.get("sources", ()))) < 2
            or not all((" " + k + name + " ") in (" " + scope + " ")
                       for k in ("văn tự trên ", "di dời ", "bản sao "))
            or not isinstance(citations, list) or len(citations) < 2
            or any(not isinstance(c, dict) or c.get("publication_authorized", True) is not True
                   for c in citations)
            or not any("bản sao" in normalize(c.get("locator"))
                       and c.get("review_method") == "PUBLISHER_PAGE_TEXT" for c in citations)):
        return None
    return True


def _literal_candidates(row, detail):
    if row.get("event_year") is not None or row.get("event_date") is not None:
        return []
    raw = row.get("value")
    parts = _sentences(raw)
    if not parts or len(parts)>6:
        return []
    norm = [normalize(p) for p in parts]
    if any(_UNCERTAIN.search(t) for t in norm):
        return []
    site, local = (re.escape(detail[k]) for k in ("site","local"))
    family, field = detail["family"],detail["field"]
    if family=="INSCRIPTION" and row.get("domain")=="HERITAGE":
        count = rf"bài khắc trên bia {site} (?:ở|tại) {local} có [1-9][0-9]{{0,5}} chữ (?:hán|nôm|phạn|chăm|thái)"
        relocation = (rf"bia {site} (?:ở|tại) {local} được tách khỏi vách núi để tránh (?:bị )?ngập "
                      rf"khi hồ(?: thủy điện)? {_NAME} tích nước")
        if field == "REPLICA_SITES":
            # Reject additional assertions about a copy even if they cannot be parsed.
            mentions = [p for p in parts if "bản sao" in normalize(p)]
            if len(mentions) != 1 or not _replica_span(mentions[0], detail):
                return []
            return mentions
        pattern = count if field=="COUNT_SCRIPT" else relocation
        return [parts[i] for i,t in enumerate(norm) if re.fullmatch(pattern,t)]
    if family=="FISHING_VILLAGE" and row.get("domain")=="PEOPLE":
        # The second sentence's 'ở đây' is resolved only to its immediate,
        # explicit antecedent and product. Preserve that antecedent verbatim.
        occupation = (rf"người dân làng biển {site} (?:ở|tại) {local} làm nghề "
                      r"(?:đánh bắt|khai thác) hải sản và (?:chế biến|sản xuất) nước mắm")
        material = rf"loại cá thường được chọn để làm mắm ở đây là cá (?P<fish>{_NAME})"
        matches=[]
        for i,t in enumerate(norm):
            if not re.fullmatch(occupation,t):
                continue
            if field=="LIVELIHOOD":
                matches.append(parts[i]);continue
            if i+1<len(norm) and (match:=re.fullmatch(material,norm[i+1])) and match["fish"] not in {"khác","này","đó","kia"}:
                matches.append(" ".join(parts[i:i+2]))
        return matches
    if family=="TOWER" and row.get("domain") in {"DESTINATION","ARCHITECTURE"} and "architecture_annotations" not in row:
        entrance = (rf"(?:ở|tại) tháp phía nam của {site} {local} cửa chính quay về hướng "
                    r"(?:đông|tây|nam|bắc|đông nam|đông bắc|tây nam|tây bắc)")
        materials = (rf"trong kiến trúc tháp {site} (?:ở|tại) {local} gạch nung được ghép "
                     rf"(?:rất )?sát nhau và kết hợp với đá {_NAME}")
        if field=="MATERIAL_JOIN":
            return [parts[i] for i,t in enumerate(norm) if re.fullmatch(materials,t)]
        return [" ".join(parts[i:i+2]) for i,t in enumerate(norm[:-1])
                if re.fullmatch(entrance,t) and norm[i+1]=="ba mặt còn lại là cửa giả"]
    return []

def _short_complement(text, field):
    """The ordinary field parser allows long names; do not extend through a clause."""
    if field == "RELOCATION":
        name = re.search(r"\bhồ (?:thủy điện )?([^.,]+) tích nước\.$", text)
        return bool(name and 1 <= len(name[1].split()) <= 4
                    and all(w.isalpha() and w.istitle() for w in name[1].split()))
    if field not in {"FISH_MATERIAL", "MATERIAL_JOIN"}:
        return False
    prefix = "là cá " if field == "FISH_MATERIAL" else "kết hợp với đá "
    start, sep, name = text.removesuffix(".").partition(prefix)
    if (not sep or not start or not name.islower() or not re.fullmatch(rf"{_WORD}(?: {_WORD})?", name)
            or re.search(r"\b(?:ở|tại|từ|và|nhưng|chứ|có|đã|thì|của|hay|là|với|đến|này|đó|khác|"
                         r"giả|theo|chỉ|trong|gần|nên|như|rồi|cũng|về|sang|để|mà|cần|do|nếu)\b", name)):
        return False
    return True


def paired_field_text(row, detail, rows):
    """Accept one short, entirely parsed paragraph, never concatenate records.

    A second record in the same scope may dispute either field in prose
    the parser cannot interpret. Do not assume it is independent.
    """
    lead = project_field(row, detail)
    raw = row.get("value")
    if not lead or not raw.startswith(lead + " "):
        return None
    if any(r is not row and r.get("entity_id") == row["entity_id"]
           and r.get("topic_id") == row["topic_id"] for r in rows):
        return None
    tail = raw[len(lead) + 1:]
    if detail["family"] == "INSCRIPTION" and detail["field"] == "COUNT_SCRIPT" and ". " in tail:
        move = project_field(row, {**detail, "field": "RELOCATION"})
        copies = project_field(row, {**detail, "field": "REPLICA_SITES"})
        if (move and copies and tail == move + " " + copies
                and _short_complement(move, "RELOCATION")):
            return tail
        return None
    if not re.fullmatch(r"[\w ,]+\.", tail):
        return None
    for family, field, facet, _, _, _ in _QUERY_PATTERNS:
        if family != detail["family"] or facet != detail["facet"] or field == detail["field"]:
            continue
        span = project_field(row, {**detail, "field":field})
        # An anaphoric projection can include its own antecedent.
        if span in (tail, raw) and _short_complement(tail, field):
            return tail
    return None
