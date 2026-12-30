"""Conservative event/time entailment for Vietnamese QA.

A time expression is linked to a named subject and a specific event. The
reader asks a fresh question for each link and extracts the two answers
separately. No search, guessing from nearby numbers or publication decisions.
"""
from __future__ import annotations

import calendar
from datetime import date
import re
import unicodedata


# Long, composite actions precede their components. Starting construction and
# finishing restoration do not each imply a separately dated construction.
_ACTION = {
    "restoration_date": r"trung tu|tu bo|phuc dung|ton tao|trung kien|dai tu|khoi phuc|xay (?:dung )?lai|tai thiet|trung tao|phuc che|sua chua lon",
    "start_date": r"(?:khoi cong|dong tho|khoi su|dat vien da dau tien|khoi xay)(?: xay(?: dung)?)?|bat dau (?:thi cong|xay(?: dung)?|khoi dung)|khoi duc",
    "completion_date": r"hoan (?:thanh|tat|cong|thien)(?: (?:viec )?(?:xay dung|thi cong))?|xay (?:dung )?xong|ket thuc thi cong|thi cong xong|xay dung hoan tat|lam xong",
    "opening_date": r"khanh thanh|cat bang(?: khanh thanh)?|khai truong|(?:dua|di) vao (?:su dung|hoat dong|khai thac)|thong xe(?: ky thuat)?|chinh thuc mo cua|mo cua lan dau|mo cua don khach lan dau",
    "foundation_date": r"thanh lap|lap(?= (?:tu |vao )?(?:nam|ngay|#))|sang lap|thiet lap|lap nen|ra doi|khai sinh|khai lap|lap lang|hinh thanh|thanh hinh",
    "national_rank_date": r"(?:xep hang|cong nhan|xep loai) (?:la |o cap )?(?:di tich(?: lich su| van hoa| lich su van hoa)? )?(?:cap )?quoc gia(?: dac biet)?",
    "designation_date": r"(?:trao danh hieu|phong tang|cong nhan|ton vinh|xep hang|tro thanh) (?:la )?bao vat(?: cap)? quoc gia",
    "inscription_date": r"(?:unesco (?:da )?(?:cong nhan|ghi danh|ghi ten|vinh danh)|ghi danh)(?: (?:la |vao danh sach )?di san (?:van hoa |thien nhien )?the gioi)?",
    "birth_date": r"sinh(?: ra)?(?! (?:hoat|thai|vien|song|ton|nhat|ke|vat|san|ly|duong))|chao doi|cat tieng khoc dau doi",
    "death_date": r"qua doi|tu tran|hy sinh|hi sinh|ta the|bang ha|vien tich|mat(?! (?:phi|bao lau|dien|tich|tien|nuoc|troi|dat|bao nhieu|bang|may|thoi gian))|tu the|khuat nui",
    "construction_date": r"xay(?: dung| cat| nen)?|kien thiet|khoi dung|duoc dung|dung nen|dung len|tao dung|cat nen",
}
_LABEL = {
    "birth_date": "sinh", "death_date": "mất", "construction_date": "được xây dựng",
    "start_date": "khởi công", "completion_date": "hoàn thành", "opening_date": "khánh thành",
    "restoration_date": "được trùng tu", "foundation_date": "thành lập",
    "national_rank_date": "được xếp hạng di tích quốc gia",
    "inscription_date": "được UNESCO ghi danh",
    "designation_date": "được công nhận là bảo vật quốc gia",
}
_EVENT = re.compile(r"\b(?:" + "|".join(f"(?P<{key}>{expr})" for key, expr in _ACTION.items()) + r")\b")
_WHEN = re.compile(
    r"\b(?:nam (?:nao|may|bao nhieu)|ngay (?:nao|may|bao nhieu)|thang (?:may|nao)|"
    r"the k[yi] (?:thu )?(?:may|nao)|luc nao|tu bao gio|khi nao|bao gio|thoi diem|"
    r"moc thoi gian|nien dai|thoi gian nao|vao thoi nao|vao doi vua nao|"
    r"(?:ngay|nam|moc) (?=(?:khoi|xay|trung tu|sinh|mat|hoan|khanh|cat bang|thanh lap|"
    r"ghi danh|thong xe|dong tho|xep hang|cong nhan|dua vao|tu bo|phuc dung)\b))\b")
_SWITCH = re.compile(
    r"\b(?P<off>khong (?:can|hoi|muon|nhac|ke|quan tam|de cap|yeu cau|tinh)|"
    r"bo qua|loai tru|dung (?:hoi|noi|nhac|ke)|khoi (?:nhac|ke|hoi|can)|mien ke|"
    r"ngoai tru|chua can|xin bo)\b|\b(?:nhung|tuy nhien|chi (?:can|hoi|muon|quan tam)|"
    r"van (?:hoi|muon|can)|thay vao do|con ve|va hoi|va can|xin cho biet)\b|[,;!?\n.]")
_UNCERTAIN = re.compile(
    r"\b(?:du kien|co the|chua ro|uoc tinh|khoang|chua xac|khong ro|khong chac|"
    r"du doan|nghi la|tuong truyen|hinh nhu|cho rang|hoac|truoc nam|sau nam|"
    r"truoc cong nguyen|tcn|du dinh|se|co le|kha nang|den nay)\b")


def _normal(text):
    return unicodedata.normalize("NFC", text).casefold().strip()


def _fold(text):
    text = re.sub(r"\b(?:mặt|mắt|mát|mật|nằm|nắm)\b", "other", _normal(text))
    text = "".join(c for c in unicodedata.normalize("NFD", text.replace("đ", "d"))
                   if unicodedata.category(c) != "Mn")
    return re.sub(r"[ \t]+", " ", text)


def temporal_fields(query: str) -> list[str]:
    """Supplement a general reader with explicitly interrogated event types."""
    if not isinstance(query, str) or not 0 < len(query) <= 4096:
        return []
    text = re.sub(r"\bnhững\b", "các", _normal(query))
    text = re.sub(r"\b(?:hoc sinh|ve sinh|sinh nhat|thi sinh|nguoi xay dung|"
                  r"su dung|kinh phi xay dung|khong chi|khong nhung)\b", " ", _fold(text))
    # A shared "năm nào" may apply at either end of an event enumeration.
    # Skip commas introducing an unrelated clause or a scoped exclusion.
    text = re.sub(r",\s*(?=(?:va )?(?:duoc )?(?:khoi cong|hoan thanh|khanh thanh|"
                  r"thong xe|dong tho|trung tu|phuc dung|tu bo|xay dung|ghi danh)\b)", " ", text)
    fields = set()
    start, enabled = 0, True
    for switch in _SWITCH.finditer(text + "?"):
        span = text[start:switch.start()].strip()
        if enabled and re.search(r"\b(?:nam|ngay) (?:\w+ ){1,6}(?:qua doi|tu tran|hi sinh|sinh ra)$", span):
            for item in _EVENT.finditer(span):
                if item.lastgroup in {"birth_date", "death_date"}:
                    fields.add(item.lastgroup)
        if span and (not enabled or _WHEN.search(span)):
            for event in _EVENT.finditer(span):
                key = event.lastgroup
                if key == "inscription_date" and not re.search(r"\b(?:unesco|di san|the gioi)\b", span):
                    continue
                if enabled:
                    fields.add(key)
                else:
                    fields.discard(key)
        enabled = switch.lastgroup != "off"
        start = switch.end()
    return sorted(fields)


# Ordered alternatives prevent reinterpreting a malformed exact date as a year.
_DATE = re.compile(
    r"\b(?:(?:ngay )?(?P<day>\d{1,2})(?:[/.-]| thang )(?P<month>\d{1,2})(?:[/.-]| nam )(?P<year>\d{3,4})"
    r"|thang (?P<mo>\d{1,2})(?:[/.-]| nam )(?P<yr>\d{3,4})"
    r"|the k[yi] (?:thu )?(?P<century>\d{1,2}|[ivxl]+)"
    r"|nam (?P<y>[1-9]\d{2,3}))\b")
_ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI XXII".lower().split()
# Units are ordered by precision, from century to day.
_CENTURY, _YEAR, _MONTH, _DAY = range(4)


def _interval(match):
    if c := match["century"]:
        n = int(c) if c.isnumeric() else _ROMAN.index(c) + 1
        return date(100*n-99, 1, 1), date(100*n, 12, 31), _CENTURY
    year = int(match["year"] or match["yr"] or match["y"])
    if match["day"]:
        day = date(year, int(match["month"]), int(match["day"]))
        return day, day, _DAY
    if match["mo"]:
        month = int(match["mo"])
        return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]), _MONTH
    return date(year, 1, 1), date(year, 12, 31), _YEAR


def _precision(query):
    if re.search(r"\bngay (?:nao|may|bao nhieu|thang nam|cu the|chinh xac)\b", query):
        return _DAY
    if re.search(r"\bthang (?:nao|may)\b", query):
        return _MONTH
    if re.search(r"\bthe k[yi] (?:thu )?(?:nao|may)\b", query):
        return _CENTURY
    return _YEAR


def _mentions(text, subject):
    return bool(re.search(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", text))


def _extract(text, subject):
    """Yield only single event, single date propositions bound to the subject."""
    name = re.compile(r"(?<!\w)" + re.escape(_normal(subject)) + r"(?!\w)")
    # Do not interpret literal placeholder symbols from uncontrolled text.
    marked = name.sub("@", re.sub(r"[@#$]", " marker ", _normal(text)))
    for sentence in re.split(r"[;!\n]|(?<!\d)\.|\.(?!\d)", marked):
        if "@" not in sentence or "?" in sentence:
            continue
        # A proper-name Chùa in the subject was masked before accent folding.
        sentence = _fold(sentence)
        sentence = re.sub(r"\bunesco ghi danh @ vao danh sach di san (?:van hoa |thien nhien )?the gioi\s*",
                          "unesco ghi danh @ ", sentence)
        sentence = re.sub(r"(\b(?:nam \d{3,4}|the k[yi] [ivx]+))\s*,\s*(?=@)", r"\1 ", sentence)
        sentence = re.sub(r"(\bnam \d{3,4}),\s*(?=unesco\b)", r"\1 ", sentence)
        # Normalize explicit event titles, without carrying dates across sentences.
        sentence = re.sub(r"\ble (khanh thanh|khoi cong|dong tho|khai truong) @ (?:duoc to chuc|dien ra)",
                          r"@ \1", sentence)
        sentence = re.sub(r"\b(lan )?(trung tu|tu bo|phuc dung) (?:dau tien|lan dau) cua @ (?:la|dien ra)",
                          r"@ \2 lan dau", sentence)
        linked = False
        for clause in re.split(r"[,]|\b(?:va|roi|nhung|con|sau do|dong thoi)\b", sentence):
            clause = clause.strip(" :•*-")
            if not clause:
                continue
            if "@" in clause:
                linked = False
            elif not linked:
                continue
            if _UNCERTAIN.search(clause) or clause.count("@") > 1:
                linked = False
                continue
            matches = list(_DATE.finditer(clause))
            if len(matches) != 1:
                linked = False
                continue
            try:
                interval = _interval(matches[0])
            except ValueError:
                linked = False
                continue
            expression = _DATE.sub("#", clause)
            # An adjacent action with no requested role can establish the subject
            # for a second coordinated action. It cannot provide a date itself.
            if re.fullmatch(r"@ (?:duoc )?(?:che tac|phat hien|khai quat) (?:vao )?#", expression):
                linked = True
                continue
            events = list(_EVENT.finditer(expression))
            if len(events) != 1:
                linked = False
                continue
            event = events[0]
            key = event.lastgroup
            if key == "inscription_date" and not re.search(r"\b(?:unesco|di san|the gioi)\b", clause):
                linked = False
                continue
            expression = expression[:event.start()] + "$" + expression[event.end():]
            # Only remove closed lists of adjuncts. Reject an unknown second
            # predicate, a second date, another subject or an inference hedged by "khoảng".
            expression = re.sub(r"\b(?:chinh thuc|theo quyet dinh|theo sac lenh|theo nghi dinh|"
                                r"theo bia ky|theo su sach|theo tieu su|theo ho so)\b", " ", expression)
            expression = re.sub(r"#\s+(?:bang (?:da|go|gach)|(?:tai|o) (?:lang|xa|phuong|huyen|benh vien)"
                                r"(?: [a-z]+){0,4})$", "#", expression)
            expression = re.sub(r"\bden # (?=(?:moi )?(?:@|\$))", "# ", expression)
            expression = re.sub(r"# moi (?=\$)", "# ", expression)
            ordinal = re.search(r"\b(?:lan dau(?: tien)?|lan thu (?:nhat|hai|ba|[0-9]+))\b", expression)
            if ordinal:
                if not re.fullmatch("lan dau(?: tien)?|lan thu (?:nhat|1)", ordinal[0]):
                    linked = False
                    continue
                expression = expression[:ordinal.start()] + expression[ordinal.end():]
                key += "/first"
            negative = bool(re.search(r"\b(?:khong|chua|chang)\b", expression))
            expression = re.sub(r"\b(?:khong phai|khong|chua|chang|da|duoc|vao|la|tung)\b", " ", expression)
            shape = " ".join(expression.split())
            permitted = {"@ $ #", "# @ $", "@ # $", "$ @ #", "# $ @"}
            if linked:
                permitted.update({"$ #", "# $"})
            linked = shape in permitted
            if linked:
                yield key, interval, negative


def _judge(field, precision, reference, observed):
    facts = {interval for key, interval, negative in reference if key == field and not negative}
    if len(facts) > 1:
        return "UNKNOWN", "SOURCE_CONFLICT"
    if not facts or any(k == field and neg for k, _, neg in reference):
        return "UNKNOWN", "MISSING_EVENT_EVIDENCE"
    source, = facts
    found = {(interval, neg) for key, interval, neg in observed if key == field}
    if not found:
        return "UNKNOWN", "MISSING_ANSWER_EVENT"
    for period, negative in found:
        overlaps = max(period[0], source[0]) <= min(period[1], source[1])
        if (not negative and not overlaps) or (negative and period[0] <= source[0] <= source[1] <= period[1]):
            return "CONTRADICTED", "EVENT_TIME_CONFLICT"
    if len(found) != 1:
        return "UNKNOWN", "MULTIPLE_ANSWER_DATES"
    value, negative = next(iter(found))
    if negative or value[2] < precision or value[2] > source[2]:
        return "UNKNOWN", "INSUFFICIENT_TIME_PRECISION"
    return "ENTAILED", "EVENT_TIME_MATCH"


def _targets(scope, names, fields):
    """Separate named requests, preserving shared events and missing subjects."""
    if not names:
        return {None: fields}
    targets = {name: set() for name in names}
    active = set()
    for part in re.split(r"[,;?!]|\b(?:va|con|nhung)\b", scope):
        mentioned = {name for name in names if _mentions(part, _fold(name))}
        if mentioned:
            active = mentioned
        for event in _EVENT.finditer(part):
            if event.lastgroup in fields:
                for name in active:
                    targets[name].add(event.lastgroup)
    # If two names share one trailing interrogative, require both to be
    # answered. If ambiguous, keep all outstanding obligations open.
    all_fields = set().union(*targets.values())
    for name in targets:
        targets[name] = sorted(targets[name] or fields) if all_fields == set(fields) else fields
    # A missing record for another named bridge/temple must not disappear
    # simply because the returned authority contains a single subject.
    residual = scope
    for name in sorted(names, key=len, reverse=True):
        residual = re.sub(r"(?<!\w)" + re.escape(_fold(name)) + r"(?!\w)", "@", residual)
    if re.search(r"@\s*(?:va|,|cung) (?:cau|chua|thap|dinh|den|nha tho|bao tang) \w+", residual):
        targets[None] = fields
    return targets


def temporal_checks(query: str, details: list[str], answer: str, rows: list[dict]) -> list[dict]:
    """Probe each requested temporal event against independently validated rows."""
    fields = sorted(set(details).intersection(_LABEL))
    if not fields:
        return []
    q = _normal(query)
    scope = _fold(q)
    precision = _precision(scope)
    unit = ("thế kỷ", "năm", "tháng", "ngày")[precision]
    names = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        subject, fact = row.get("subject"), row.get("fact")
        if not isinstance(subject, str) or not subject.strip() or not isinstance(fact, str):
            continue
        if _mentions(q, _normal(subject)) or (q.isascii() and _mentions(scope, _fold(subject))):
            names.setdefault(subject, []).append(fact)
    probes = []
    for subject, requested in _targets(scope, sorted(names), fields).items():
        sources = [item for text in names.get(subject, []) for item in _extract(text, subject)]
        observed = list(_extract(answer, subject)) if subject else []
        for field in requested:
            requested = field
            if re.search(r"\b(?:lan dau(?: tien)?|lan thu (?:nhat|1))\b", scope):
                if field == "restoration_date" or len(fields) == 1:
                    requested += "/first"
            verdict, reason = _judge(requested, precision, sources, observed)
            question = f"{subject or 'Đối tượng được hỏi'} {_LABEL[field]} vào {unit} nào?"
            probes.append(dict(field=field, question=question, verdict=verdict, reason=reason))
    return probes
