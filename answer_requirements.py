"""Explicit evidence requirements extracted independently of the retrieval plan."""
import re
from datetime import date
from unicodedata import normalize as unicode_normalize

from knowledge_recognition import normalize

_FIELDS = {
    'construction_date': ('thời điểm xây dựng', r'\b(?:xay(?: dung)?|duoc dung)\b'),
    'restoration_date': ('thời điểm trùng tu', r'\b(?:trung tu|tu bo|phuc dung)\b'),
    'start_date': ('thời điểm khởi công', r'\b(?:khoi cong|bat dau xay dung)\b'),
    'completion_date': ('thời điểm hoàn thành', r'\bhoan thanh\b'),
    'opening_date': ('thời điểm khánh thành', r'\bkhanh thanh\b'),
    'foundation_date': ('thời điểm thành lập', r'\bthanh lap\b'),
    'inscription_date': ('năm UNESCO ghi danh', r'\b(?:ghi danh|unesco cong nhan)\b'),
    'national_rank_date': ('năm xếp hạng di tích quốc gia', r'\b(?:xep hang|cong nhan) (?:la |o cap )?(?:di tich )?quoc gia(?: dac biet)?\b'),
    'designation_date': ('năm công nhận bảo vật quốc gia', r'\bcong nhan (?:la )?bao vat quoc gia\b'),
    'birth_date': ('năm sinh', r'\bsinh(?: ra)?\b'),
    'death_date': ('năm mất', r'\b(?:mat|qua doi)\b'),
    'designer': ('tên người thiết kế', r'\b(?:ai (?:da |la nguoi )?thiet ke|(?:ten |ho ten )?(?:kien truc su|nguoi thiet ke|tac gia thiet ke))\b'),
    'witness_count': ('số người chứng kiến từng sự kiện', r'\b(?:so (?:luong )?(?:nguoi chung kien|nhan chung)|bao nhieu (?:nguoi chung kien|nhan chung))\b'),
    'recipe_amount': ('công thức và định lượng nguyên liệu', r'\b(?:cong thuc|dinh luong|khoi luong nguyen lieu)\b'),
    'creator': ('tên người đầu tiên sáng tạo', r'\b(?:nguoi (?:dau tien )?(?:sang tao|sang che|phat minh)|ai (?:da )?(?:sang tao|sang che|phat minh))\b'),
}
_TIME_FIELDS = frozenset(field for field in _FIELDS if field.endswith('_date'))
_WAIVE = re.compile(r'\b(?:khong can|khong (?:hoi|yeu cau|muon)|dung (?:ke|noi|nhac)|bo qua|loai tru|ngoai tru)\b(?!\s+(?:thiet|chi))')
_TIMING = re.compile(r'\b(?:nam nao|nam bao nhieu|khi nao|bao gio|thoi diem|vao nam|the ky nao)\b')
_PEOPLE_VALUE = r'[A-ZÀ-ỸĐ][\wÀ-ỹĐđ-]+(?:\s+[A-ZÀ-ỸĐ][\wÀ-ỹĐđ-]+){1,5}'
_INSCRIPTION_ACTION = r'(?:ghi danh|cong nhan)'
_WORLD_HERITAGE = r'(?: (?:la |vao danh sach )?di san (?:van hoa )?the gioi)?'
_YEAR_AFTER = r' (?:vao |tu )?nam ([1-9]\d{0,3})\b'


def requested_details(question):
    """Retain detail requests even when no retrieval task recognizes them."""
    selected = {}
    # Split on punctuation and on independently opted-in clauses. A shared
    # date interrogative applies across coordinated verbs in its sentence.
    for clause in re.split(r'[;.!?]+', str(question or '')):
        text = normalize(clause, fold=True)
        if not text:
            continue
        waived = _WAIVE.search(text)
        positive = text if not waived else text[:waived.start()]
        negative = '' if not waived else text[waived.end():]
        resumed = re.split(r'\b(?:nhung|van can|con|chi can)\b', negative, maxsplit=1)
        if len(resumed) == 2:
            positive += ' ' + resumed[1]
            negative = resumed[0]
        timing = bool(_TIMING.search(positive))
        for field, (_, marker) in _FIELDS.items():
            if re.search(marker, negative):
                selected.pop(field, None)
                continue
            if (field not in _TIME_FIELDS or timing) and re.search(marker, positive):
                if (field == 'construction_date'
                        and not re.search(marker, re.sub(r'\b(?:bat dau|khoi cong) xay dung\b', '', positive))):
                    continue
                selected[field] = positive
    return selected


def _site_with_province(row, title):
    """Allow a formal landscape title only with the registry's exact province."""
    from knowledge_recognition import recognize
    from cognitive_evidence_bridge import exact_claim_revisions
    if (not title.startswith("Danh lam thắng cảnh ") or not exact_claim_revisions(row)
            or row.get("status") != "VERIFIED"):
        return False
    rec = recognize(row["subject"])
    if (rec.get("ambiguities") or rec.get("unresolved_specific") or rec.get("unresolved_geographic_mentions")
            or len(rec.get("entities", ())) != 1):
        return False
    site = rec["entities"][0]
    province = site.get("province")
    if (not site.get("is_geographic") or site.get("entity_id") != row.get("entity_id")
            or site.get("name") != row["subject"] or not province
            or site.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return False
    short = re.sub(r"^(?:Tỉnh|Thành phố) ", "", province)
    return title == f"Danh lam thắng cảnh {site['name']} ở {short}"


def _domestic_decision_year(row, request):
    """Extract a year from a selected, subject-bound domestic decision.

    Selection has already checked the original claim and its provenance in
    heritage_scope. Here recognize its exact displayed date without treating
    an arbitrary source date or other subject's date as the requested field.
    """
    subject = row.get('subject')
    if (row.get('claim_key') != 'topic:16' or not isinstance(subject, str)
            or not subject or not row.get('source_urls') or not row.get('claim_revisions')
            or type(row.get('event_year')) is not int):
        return False
    title = normalize(subject, fold=True)
    asked = re.fullmatch(
        r'(.+) duoc xep hang di tich quoc gia dac biet (?:vao )?(?:nam nao|nam may|khi nao)', request)
    if not asked:
        return False
    site = unicode_normalize('NFC', subject).replace('–', '-')
    fact = unicode_normalize('NFC', row['fact'])
    # A passive dated decision uses the full property name. The selected
    # canonical entity may be a shorter alias, but the requested name must
    # still match the complete assertion, and not an adjacent property.
    passive = re.fullmatch(
        r'([^.,;!?\n]+) được xếp hạng di tích quốc gia đặc biệt theo Quyết định '
        r'[1-9][0-9]{0,5}/QĐ-TTg ngày ([0-9]{2})/([0-9]{2})/([1-9][0-9]{3})\.'
        r'(?: \((?:mốc|phạm vi|hiệu lực từ|đơn vị): [^()\n.!?]+\)\.)?', fact)
    if passive:
        full_site = normalize(passive[1], fold=True)
        if (asked[1] != full_site or not re.search(r'(?<!\w)' + re.escape(title) + r'(?!\w)', full_site)
                or re.search(r'\b(?:va|hoac)\b', full_site)):
            return False
        try:
            issued = date(int(passive[4]), int(passive[3]), int(passive[2]))
        except ValueError:
            return False
        return issued.year if issued <= date.today() and issued.year == row['event_year'] else False
    if asked[1] != title:
        return False
    match = re.fullmatch(
        r'Ngày ([0-9]{2})/([0-9]{2})/([1-9][0-9]{3}), Thủ tướng Chính phủ xếp hạng '
        r'([^.,;!?\n]+) là di tích quốc gia đặc biệt theo Quyết định [1-9][0-9]{0,5}/QĐ-TTg\.'
        r'(?: \((?:mốc|phạm vi|hiệu lực từ|đơn vị): [^()\n.!?]+\)\.)?', fact)
    if not match or (match[4].replace('–', '-').casefold() != site.casefold()
                     and not _site_with_province(row, match[4])):
        return False
    try:
        issued = date(int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return False
    return issued.year if issued <= date.today() and issued.year == row['event_year'] else False


def _construction_and_alias_year(row, request):
    """Read an active-voice construction date only in a bound compound claim.

    The explicit site must occur after the construction verb, not merely in
    an unrelated citation. Require both requested assertions and the selected
    history claim's identity, sources and revisions. Never infer a date from
    the source timestamp.
    """
    if (row.get("claim_key") != "topic:12" or not row.get("source_urls")
            or not row.get("claim_revisions") or not isinstance(row.get("subject"), str)):
        return False
    title = re.fullmatch(r"(?P<site>[a-z ]{2,100}) xay nam nao va con co ten goi nao khac", request)
    if not title:
        return False
    site = title["site"]
    subject = normalize(row["subject"], fold=True)
    if not subject or not re.search(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", site):
        return False
    raw = row.get("fact")
    if not isinstance(raw, str) or re.search(r"[?!;\n]", raw):
        return False
    # The renderer appends this bounded scope label to verified evidence.
    # It is metadata, not the location, action, or date being verified.
    raw = re.sub(r" \(phạm vi: [^()\n.!?;]+\)\.$", "", raw.strip())
    # The renderer may prefix the typed event_year. It must agree with
    # both the metadata and the explicitly stated year inside the assertion.
    typed_prefix = re.match(r"([1-9]\d{2,3}): ", raw)
    if typed_prefix:
        if type(row.get("event_year")) is not int or int(typed_prefix[1]) != row["event_year"]:
            return False
        raw = raw[typed_prefix.end():]
    sentences = re.split(r"\.\s+", raw.removesuffix("."))
    if len(sentences) != 2:
        return False
    first, second = (normalize(x, fold=True) for x in sentences)
    unqualified = r"(?: (?:o|tai) [a-z ]{2,50})?" if site == subject else ""
    match = re.fullmatch(
        rf"[a-z ]{{2,80}} cho xay {re.escape(site)}{unqualified} (?:vao )?nam (?P<year>[1-9]\d{{2,3}})", first)
    alias = re.fullmatch(
        r"(?P<name>[a-z ]{2,100}) la mot ten goi khac cua (?:kinh thanh|di tich|cong trinh) nay", second)
    if (not match or not alias or alias["name"] == site
            or re.search(r"\b(?:chua|khong|co the|du kien|hoac|nghi la)\b", first+" "+second)):
        return False
    year = int(match["year"])
    if year > date.today().year or row.get("event_year") not in (None, year):
        return False
    return str(year)



def _supported(row, field, request):
    fact = row.get('fact')
    if not isinstance(fact, str):
        return False
    if field == 'national_rank_date' and (year := _domestic_decision_year(row, request)):
        return year
    if field == 'construction_date' and (year := _construction_and_alias_year(row, request)):
        return year
    marker = _FIELDS[field][1]
    sentences = re.split(r'(?<=[.!?;])\s+|\n+', fact)
    if field in _TIME_FIELDS:
        for sentence in sentences:
            dated = normalize(sentence, fold=True)
            if (re.search(r'\bnam [1-9]\d{0,3}\b', dated)
                    and not any(re.search(_FIELDS[action][1], dated) for action in _TIME_FIELDS)
                    and re.search(r'\b(?:ghi|nam|tai lieu|tu lieu|nguon|thong tin)\b', dated)):
                return False
    valid_years = set()
    for sentence in sentences:
        folded = normalize(sentence, fold=True)
        if re.search(r'\b(?:chua|khong|co the|du kien|chua ro|hoac|nghi la)\b', folded):
            continue
        if field in _TIME_FIELDS:
            subject = normalize(row.get('subject'), fold=True)
            if field == 'designation_date' and row.get('claim_key') == 'topic:11':
                owner = re.sub(r'^(?:nha|trieu) ', '', subject)
                artefact = re.match(rf'^(.+ (?:trieu|nha) {re.escape(owner)}) (?:da )?duoc {marker}', folded)
                if artefact and re.match(rf'^(?:bo |chiec )?{re.escape(artefact[1])}\b', request):
                    subject = artefact[1]
            if not subject or not re.search(r'(?<!\w)' + re.escape(subject) + r'(?!\w)', folded):
                continue
            if field == 'inscription_date':
                title = re.escape(subject)
                certificate = rf'(?:{title} (?:da )?duoc unesco {_INSCRIPTION_ACTION}|unesco (?:da )?{_INSCRIPTION_ACTION} {title})'
                if sentence.endswith(('?', '？')):
                    continue
                if match := re.fullmatch(certificate + _WORLD_HERITAGE + _YEAR_AFTER, folded):
                    valid_years.add(match[1])
                continue
            coordinated = re.split(r'\bva (?=(?:(?:duoc|da) )?'
                                   r'(?:xay|trung tu|tu bo|phuc dung|khoi cong|bat dau|hoan thanh|khanh thanh|'
                                   r'thanh lap|ghi danh|cong nhan|sinh|mat|qua doi)\b)', folded)
            for index, clause in enumerate(coordinated):
                if field == 'construction_date' and re.search(r'\b(?:bat dau|khoi cong) xay dung\b', clause):
                    continue
                match = re.search(marker, clause)
                years = set(re.findall(r'\bnam ([1-9]\d{0,3})\b', clause))
                numeric_years = set(re.findall(r'\b\d{3,4}\b', clause))
                anchored = index != 0 or match and bool(re.search(r'(?<!\w)' + re.escape(subject) + r'(?!\w)',
                                                                 clause[:match.start()]))
                if (anchored and match and len(years) == 1 and numeric_years <= years
                        and re.match(r'\s+(?:(?:vao|tu) )?nam [1-9]\d{0,3}\b', clause[match.end():])):
                    valid_years.update(years)
        elif field in {'designer','creator'}:
            role = (r'thiết kế|kiến trúc sư' if field == 'designer' else r'sáng tạo|sáng chế|phát minh')
            if ('tung ' in request or 'cau dau tien' in request or 'mon dau tien' in request) and not re.search(r'\b(?:tung|dau tien)\b', folded):
                continue
            if (re.search(rf'(?i:{role})\s+(?:(?:là|bởi|do)\s+){_PEOPLE_VALUE}\b', sentence)
                    or re.search(rf'\b{_PEOPLE_VALUE}\s+(?:(?:đã|là người)\s+)?(?i:{role})\b', sentence)):
                return True
        elif field == 'witness_count' and re.search(r'\b\d+ (?:nguoi chung kien|nhan chung|nguoi da chung kien)\b', folded):
            if 'tung ' not in request or 'tung ' in folded:
                return True
        elif field == 'recipe_amount' and re.search(r'\b(?:nguyen lieu|che bien|cong thuc)\b', folded):
            unit = r'(?:g|gam|gram)' if re.search(r'\b(?:gam|gram)\b', request) else r'(?:g|gam|gram|kg|ml|lit)'
            if re.search(rf'\b\d+\s*{unit}\b', folded):
                return True
    return next(iter(valid_years)) if len(valid_years) == 1 else False


def _reviewed_life_span(row, request, fields, question):
    """Check paired life dates on one selected person. Never infer a missing day."""
    from cognitive_evidence_bridge import exact_claim_revisions
    from knowledge_claims import public_source_url

    subject, fact, urls = row.get('subject'), row.get('fact'), row.get('source_urls')
    if (row.get('claim_key') != 'topic:15' or row.get('status') != 'VERIFIED'
            or row.get('publication_authorized', True) is not True
            or row.get('publication_status', 'APPROVED_FOR_PUBLICATION') != 'APPROVED_FOR_PUBLICATION'
            or row.get('event_year') is not None or len(exact_claim_revisions(row) or {}) != 1
            or not isinstance(urls, list) or not urls or not all(map(public_source_url, urls))
            or not isinstance(subject, str) or not isinstance(fact, str) or len(fact) > 600):
        return False
    subject = unicode_normalize('NFC', subject)
    name = normalize(subject, fold=True)
    action = ('sinh va mat' if len(fields) == 2 else
              'sinh' if 'birth_date' in fields else '(?:mat|qua doi)')
    match = re.fullmatch(r'(vua |hoang de )?' + re.escape(name)
                         + r'(?: la ai (?:va )?(?:ong|ba) ay)? ' + action
                         + r' (?:vao )?(?:khi nao|nam nao)', request)
    if (not match or not re.fullmatch(r'[a-z]+(?: [a-z]+){1,5}', name)
            or row.get('entity_id') != 'person:' + name.replace(' ', '-')
            or match[1] and not normalize(fact, fold=True).startswith(match[1] + name + ' ')):
        return False
    # Allow plain typing, but never transfer a date to an accented homonym.
    offset = len((match[1] or '').split())
    actor = ' '.join(normalize(question).split()[offset:offset + len(name.split())])
    if actor and not actor.isascii() and actor != normalize(subject):
        return False

    # The whole assertion must belong to the same person. The optional
    # burial note and renderer's scope are not sources of a life date.
    calendar = r'[0-9]{1,2}/[0-9]{1,2}/[1-9][0-9]{3}'
    match = re.fullmatch(
        r'(?:Theo tin báo tang của địa phương, )?(?:Vua |Hoàng đế |Mẹ Việt Nam anh hùng )?'
        + re.escape(subject) + r'(?:, người sáng lập triều [A-ZĐÀ-Ỹ][^\W\d_]{1,20},)?'
        rf' sinh (?:ngày (?P<born>{calendar})|năm (?P<year>[1-9][0-9]{{3}}))'
        rf'(?: và|,) mất ngày (?P<died>{calendar})\.'
        r'(?: (?:Ông|Bà|Mẹ) được an táng tại [^\W\d_][^\d.,!?;()\n]{1,140}\.)?'
        r'(?: \(phạm vi: (?:Ngày dương lịch(?: và nơi an táng)?|'
        r'Tên nghĩa trang theo thời điểm an táng năm (?P<burial>[1-9][0-9]{3}))\)\.)?',
        unicode_normalize('NFC', fact))
    if not match:
        return False

    def parse_date(value):
        day, month, year = map(int, value.split('/'))
        return date(year, month, day)

    try:
        died = parse_date(match['died'])
        ordered = (parse_date(match['born']) < died if match['born']
                   else int(match['year']) < died.year)
    except ValueError:
        return False
    return ordered and died <= date.today() and match['burial'] in (None, str(died.year))


def unsupported_details(requirements, evidence, *, question=None):
    rows = [row for row in evidence or [] if isinstance(row, dict) and row.get('status') == 'VERIFIED']
    if (requirements and set(requirements) <= {'birth_date', 'death_date'}
            and len(set(requirements.values())) == 1):
        request = next(iter(requirements.values()))
        # A verified pair may answer either date separately. Keep every
        # competing claim for the named subject in the conflict check.
        matching = [row for row in rows if row.get('claim_key') == 'topic:15'
                    and re.match(r'(?:vua |hoang de )?'
                                 + re.escape(normalize(row.get('subject'), fold=True))
                                 + r' (?:la ai |sinh |mat |qua doi )', request)]
        if any(re.search(r'\b(?:sinh|mất) ngày\b', unicode_normalize('NFC', row['fact']))
               for row in matching if isinstance(row.get('fact'), str)):
            # Never combine dates from different people or conflicting assertions.
            if len(matching) == 1 and _reviewed_life_span(matching[0], request, requirements, question):
                return []
            return [_FIELDS[field][0] for field in requirements]
    missing = []
    for field, request in requirements.items():
        support = [value for row in rows if (value := _supported(row, field, request))]
        if not support or field in _TIME_FIELDS and len(set(support)) != 1:
            missing.append(_FIELDS[field][0])
    return missing


def apply_detail_gaps(result, requirements):
    if not result.get('ok') or result.get('data_status') in {'ERROR', 'UNAVAILABLE'}:
        return result
    evidence = result.get('knowledge_evidence') or []
    if not requirements:
        # A biographical lookup can retrieve a birthplace when the question
        # asks for the year of a different event. A scope label is not a date.
        if (result.get("data_status") != "VERIFIED" or not evidence
                or not all(isinstance(r, dict) and r.get("claim_key") == "topic:15" for r in evidence)
                or not re.search(r"\bnam (?:nao|bao nhieu)$", normalize(result.get("query"), fold=True))
                or any(re.search(r"\b[1-9][0-9]{2,3}\b", str(r.get("fact", "")).split(" (phạm vi:")[0])
                       for r in evidence)):
            return result
        missing = ["năm diễn ra sự kiện"]
    else:
        missing = unsupported_details(requirements, evidence, question=result.get("query"))
    if not missing:
        return result
    resolved = any(row.get('status') == 'VERIFIED' and row.get('source_urls')
                   for row in evidence if isinstance(row, dict))
    old = result.get('answer_scope_gaps') or []
    gaps = list(dict.fromkeys([*old, *missing]))
    extra = [label for label in missing if label not in old]
    answer = result.get('answer') or ''
    if extra:
        answer = (answer + '\nChưa có đủ chứng cứ để xác nhận ' + ', '.join(extra) + '.').strip()
    return {**result, 'answer': answer, 'data_status': 'PARTIAL' if resolved else 'UNKNOWN',
            'answer_scope_gaps': gaps, 'scope_incomplete': True}
