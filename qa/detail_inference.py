"""Bounded Vietnamese inference on explicit subject, role, count and recipe facts.

The caller checks source authority. Parse answer and premise separately, compare
typed values, and abstain on missing members. Never issue a score or a grant.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
import re
import unicodedata

PROMPTS = {
    "designer": "Ai thiết kế {subject}?",
    "creator": "Ai sáng tạo {subject}?",
    "witness_count": "Có bao nhiêu người chứng kiến {subject}?",
    "recipe_amount": "Định lượng từng nguyên liệu của {subject} là bao nhiêu?",
}
_ROLES = {
    "designer": r"(?:thiết kế|vẽ bản thiết kế(?: cho)?|lập bản vẽ(?: cho)?)",
    "creator": r"(?:sáng tạo(?: ra)?|làm ra|sáng chế(?: ra)?|nghĩ ra|phát minh(?: ra)?)",
}
_PERSON = (r"(?:(?:ông|bà|kiến trúc sư|kỹ sư|nghệ nhân|đầu bếp) )?"
           r"(?P<value>(?-i:[A-ZÀ-ÖØ-ÞĐĂƠƯẠ-Ỹ][\w-]*(?: [A-ZÀ-ÖØ-ÞĐĂƠƯẠ-Ỹ][\w-]*){1,5}))")
_UNCERTAIN = re.compile(
    r"\b(?:có thể|chưa|dự kiến|khoảng|ít nhất|hơn|tối đa|ước tính|nghe nói|theo truyền thuyết|"
    r"không rõ|không chắc|không biết|không xác nhận|không chỉ|chẳng rõ|hoặc|được cho là|có lẽ)\b", re.I)
_UNITS = {"g": "g", "gam": "g", "gram": "g", "kg": "kg", "ml": "ml", "l": "l", "lít": "l"}
_AMOUNT = r"(?P<num>\d{1,6}(?:[.,]\d{1,2})?)\s*(?P<unit>gam|gram|kg|ml|lít|g|l)\b"
_ITEM = r"(?P<item>[^\W\d_]+(?: [^\W\d_]+){0,5})"
_PORTION = re.compile(r"\b(mỗi|một|từng|\d{1,3}) (?:suất|khẩu phần|phần ăn)\b", re.I)


def _clean(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def _contains(text, term):
    return bool(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I))


def _result(field, subject, verdict="UNKNOWN", reason="NO_BOUND_PREMISE", *, question=None):
    return dict(field=field, question=question or PROMPTS[field].format(subject=subject),
                verdict=verdict, reason=reason)


def _clauses(text):
    for part in re.split(r"(?<!\d)\.|\.(?!\d)|[!;•\n]|(?<!\d),(?=\s*(?:nhưng|còn)\b)", text):
        clause = _clean(part).strip(" -*")
        if not clause or len(clause) > 1600 or _UNCERTAIN.search(clause) or "?" in clause:
            continue
        clause = re.sub(r"^(?:kiến trúc|lịch sử|đặc trưng|nguồn gốc ẩm thực|"
                        r"cách thưởng thức món ăn|sự kiện lịch sử): *", "", clause, flags=re.I)
        yield clause


def _count_words(text):
    """Cardinal numbers up to 99 directly governing a person count only."""
    words = "không một hai ba bốn năm sáu bảy tám chín".split()
    data = {word: n for n, word in enumerate(words)}
    data.update({"tư": 4, "lăm": 5, "mốt": 1})
    def cardinal(match):
        units = match[0].casefold().split()
        if len(units) == 1 and units[0] in data:
            return str(data[units[0]])
        if units[0] == "mười":
            return str(10 + (data[units[1]] if len(units) > 1 else 0))
        return str(data[units[0]] * 10 + (data[units[-1]] if len(units) > 2 else 0))
    one = "(?:" + "|".join(data) + ")"
    return re.sub(rf"\b(?:(?:{one} mươi|mười)(?: {one})?|{one})(?= (?:người|nhân chứng)\b)",
                  cardinal, text, flags=re.I)


def _role_values(field, subject, text, first):
    name = re.escape(subject)
    if field == "witness_count":
        count = r"(?P<value>\d{1,9})"
        patterns = [
            rf"(?:tại|trong) {name},? (?:đã )?có {count} (?:người (?:đã )?(?:chứng kiến|mục kích)|nhân chứng)",
            rf"{name} (?:đã )?có {count} (?:người (?:đã )?(?:chứng kiến|mục kích)|nhân chứng)",
            rf"(?:đã )?(?:có )?{count} người (?:đã )?(?:chứng kiến|mục kích) {name}",
            rf"số (?:người chứng kiến|nhân chứng (?:của|tại)) {name} (?:là|gồm) {count}(?: người)?",
        ]
    else:
        role = _ROLES[field]
        if field == "creator" and not subject.casefold().startswith("món "):
            name = r"(?:món )?" + name
        patterns = [
            rf"{name} (?:được )?{role} bởi (?:ông |bà )?{_PERSON}",
            rf"{_PERSON} là (?:tác giả|người) {role} (?:của |ra )?{name}",
            rf"(?:kiến trúc sư |nghệ nhân )?{_PERSON} (?:đã |là người )?{role} (?:ra |cho )?{name}",
            rf"{name} (?:được )?do {_PERSON} (?:đã )?{role}",
            rf"{name} (?:được )?{role} (?:bởi|do) {_PERSON}",
            rf"{_PERSON} (?:đã |là người )?{role} {name}",
            rf"(?:người |tác giả ){role} {name} là {_PERSON}",
            rf"{name} (?:có )?người {role} là {_PERSON}",
        ]
    values = set()
    for clause in _clauses(text):
        if field == "witness_count":
            clause = _count_words(clause)
            clause = re.sub(r"\b(?:tận mắt|trực tiếp) (?:nhìn thấy|chứng kiến|mục kích)\b",
                            "chứng kiến", clause, flags=re.I)
        clause = re.sub(r"\bkhông phải (?:là )?người ", "không là người ", clause, flags=re.I)
        if first and not re.search(r"\b(?:người|nghệ nhân|kiến trúc sư) đầu tiên\b", clause, re.I):
            continue
        negative = bool(re.search(r"\b(?:không|chẳng)\b", clause, re.I))
        clause = re.sub(r"\b(?:không(?: phải)?|chẳng|đầu tiên) ", "", clause, flags=re.I)
        if field == "creator":
            clause = re.sub(r"\b(?:nghệ nhân|đầu bếp) (?=[A-ZĐÀ-Ỹ])", "", clause)
        for pattern in patterns:
            m = re.fullmatch(pattern, clause, flags=re.I)
            if m:
                if field != "witness_count" and not all(w[0].isupper() for w in m["value"].split()):
                    continue
                value = m["value"].casefold()
                if not re.search(r"\b(?:chưa|không|ai|vô danh|ẩn danh|người khác)\b", value):
                    values.add((value, negative))
                break
    return values


def _compare_role(field, subject, facts, answer, query):
    first = _contains(query, "đầu tiên")
    premise = _role_values(field, subject, facts, first)
    claims = _role_values(field, subject, answer, first)
    if len(premise) != 1:
        return _result(field, subject, reason="CONFLICTING_SOURCES" if premise else "NO_BOUND_PREMISE")
    if not claims:
        return _result(field, subject, reason="MISSING_ANSWER_VALUE")
    value, negative = next(iter(premise))
    if (value, not negative) in claims:
        return _result(field, subject, "CONTRADICTED", "OPPOSITE_POLARITY")
    if negative or len(claims) != 1:
        return _result(field, subject, reason="SOURCE_NEGATIVE_OR_AMBIGUOUS_ANSWER")
    if claims == premise:
        return _result(field, subject, "ENTAILED", "SAME_SUBJECT_ROLE_VALUE")
    if any(not neg for _, neg in claims):
        return _result(field, subject, "CONTRADICTED", "DIFFERENT_VALUE")
    return _result(field, subject, reason="NEGATED_OTHER_VALUE")


def _portions(text):
    return {int(m[1]) if m[1].isdigit() else 1 for m in _PORTION.finditer(text)}


def _recipes(subject, text):
    """Accept an explicit ingredient list in a single subject-bound clause."""
    for clause in _clauses(text):
        line = clause.casefold()
        if not _contains(line, subject) or _contains(line, "không"):
            continue
        parts = re.split(r"\s*(\b(?:bao gồm|gồm|cần)\b|:)\s*", line, 1)
        if len(parts) != 3:
            continue
        head, marker, body = parts
        if not body or len(body) > 1000:
            continue
        serving = _portions(line)
        body = re.sub(r" (?:cho )?(?:một|mỗi|từng|\d{1,3}) (?:suất|khẩu phần|phần ăn)$", "", body)
        head = _PORTION.sub("", head).strip()
        head = _clean(re.sub(r"\b(?:nguyên liệu|công thức|định lượng|làm|của|cho|món|để)\b", "", head))
        if head != subject.casefold() and head != re.sub(r"^món ", "", subject.casefold()):
            continue
        if not (marker in {"gồm", "bao gồm"} or "nguyên liệu" in line or "công thức" in line):
            continue
        ingredients = {}
        for token in re.split(r",\s+(?:và )?|\s+và\s+", body):
            m = (re.fullmatch(_AMOUNT + r" " + _ITEM, token)
                 or re.fullmatch(_ITEM + r"(?:\s*:\s*| )" + _AMOUNT, token))
            if not m or m["item"] in ingredients:
                break
            ingredients[m["item"]] = (Decimal(m["num"].replace(",", ".")), _UNITS[m["unit"]])
        else:
            if len(serving) <= 1 and 0 not in serving and len(ingredients) <= 30:
                yield tuple(sorted(serving)), tuple(sorted(ingredients.items()))


def _single_amount(subject, facts, answer, query):
    """Named ingredient only. Never use this path for a request about every item."""
    q = _clean(query).casefold()
    if re.search(r"\b(từng|tất cả|nguyên liệu|mọi|hoặc|và)\b|[,;/]", q):
        return None
    match = re.search(r"\b(?:bao nhiêu|mấy) (gam|gram|kg|ml|lít|g|l) (.+?)(?: cho | để |[?!.]|$)", q)
    serving = re.search(r"\b(một|mỗi|1) (suất|phần|chiếc|bát|tô|khẩu phần|cốc|ly|đĩa)\b", q)
    if not match or not serving or not re.fullmatch(_ITEM, match[2]):
        return None
    item = match[2]
    if re.search(r"\b(?:mỗi|cho|trong|của|để|với|khác)\b", item):
        return None
    unit, amount = _UNITS[match[1]], re.escape(serving[2])
    portion = rf"(?:một|mỗi|1) {amount} (?:món )?{re.escape(subject.casefold())}"
    value = _AMOUNT + " " + re.escape(item)
    def values(text):
        result = set()
        for part in _clauses(text):
            matched = re.fullmatch(rf"(?:để làm )?{portion} (?:dùng|cần|gồm|có|sử dụng|dùng hết) {value}",
                                   part.casefold())
            if not matched:
                matched = re.fullmatch(rf"(?:cần |dùng )?{value} (?:cho|để làm) {portion}", part.casefold())
            if matched:
                result.add((Decimal(matched["num"].replace(",", ".")), _UNITS[matched["unit"]]))
        return result
    before, after = values(facts), values(answer)
    q2 = f"Một {amount} {subject} cần bao nhiêu {match[1]} {item}?"
    if len(before) != 1 or len(after) != 1:
        return _result("recipe_amount", subject, reason="MISSING_OR_COMPETING_VALUES", question=q2)
    expected, actual = before.pop(), after.pop()
    if expected[1] != unit or actual[1] != unit:
        return _result("recipe_amount", subject, reason="UNIT_REVIEW", question=q2)
    if expected != actual:
        return _result("recipe_amount", subject, "CONTRADICTED", "AMOUNT_MISMATCH", question=q2)
    return _result("recipe_amount", subject, "ENTAILED", "NAMED_AMOUNT_MATCH", question=q2)


def _compare_recipe(subject, facts, answer, query):
    field = "recipe_amount"
    single = _single_amount(subject, facts, answer, query)
    if single:
        return [single]
    recipes = set(_recipes(subject, facts))
    delivered = set(_recipes(subject, answer))
    if len(recipes) != 1:
        return [_result(field, subject, reason="CONFLICTING_RECIPES" if recipes else "NO_ROSTER")]
    serving, roster = next(iter(recipes))
    if len(roster) < 2 or (_portions(query) and set(serving) != _portions(query)):
        return [_result(field, subject, reason="INCOMPLETE_ROSTER_OR_SCOPE")]
    units = {_UNITS[m] for m in re.findall(r"\b(?:gam|gram|kg|ml|lít|g|l)\b", query.casefold())}
    if len(delivered) != 1:
        return [_result(field, subject, reason="MISSING_OR_AMBIGUOUS_RECIPE")]
    portions, pairs = next(iter(delivered))
    claims = dict(pairs)
    result = []
    for item, expected in roster:
        prompt = f"Định lượng {item} của {subject} cho {serving[0]} suất là bao nhiêu?" if serving else (
            f"Định lượng {item} của {subject} là bao nhiêu?")
        if portions != serving:
            verdict, reason = "UNKNOWN", "SERVING_MISMATCH"
        elif item not in claims:
            verdict, reason = "UNKNOWN", "INGREDIENT_MISSING"
        elif expected[1] != claims[item][1] or (units and expected[1] not in units):
            verdict, reason = "UNKNOWN", "UNIT_MISMATCH"
        elif expected != claims[item]:
            verdict, reason = "CONTRADICTED", "AMOUNT_MISMATCH"
        else:
            verdict, reason = "ENTAILED", "INGREDIENT_QUANTITY_MATCH"
        result.append(_result(field, subject, verdict, reason, question=prompt))
    if set(claims) - set(dict(roster)):
        result.append(_result(field, subject, reason="EXTRA_INGREDIENT"))
    return result


def detail_checks(query: str, details: list[str], answer: str, rows: list[dict]) -> list[dict]:
    """Generate independent probes for explicit members. No subject inferred from an answer."""
    requested = [k for k in PROMPTS if k in details]
    if not requested:
        return []
    if not isinstance(query, str) or len(query) > 4096 or not isinstance(answer, str) or len(answer) > 32000:
        return [_result(k, "đối tượng được hỏi", reason="INPUT_LIMIT") for k in requested]
    query = _clean(query)
    grouped = defaultdict(list)
    ids = defaultdict(set)
    for row in rows:
        if not isinstance(row, dict):
            continue
        subject, fact = row.get("subject"), row.get("fact")
        if (isinstance(subject, str) and 0 < len(subject.strip()) <= 180 and isinstance(fact, str)
                and len(fact) <= 16000 and _contains(query, _clean(subject))):
            grouped[_clean(subject)].append(fact)
            ids[_clean(subject)].add(str(row.get("entity_id") or ""))
    masked = query
    for subject in sorted(grouped, key=len, reverse=True):
        masked = re.sub(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", " ", masked, flags=re.I)
    # A known member cannot prove a set is complete. The subject of a record
    # must be the actual member, never just its city or parent region.
    incomplete = (
        any(len(keys) != 1 for keys in ids.values())
        or re.search(r"\b(?:cầu|chùa|công trình|lễ hội|bảo tàng|sự kiện)\s+\w", masked, re.I)
        or re.search(r"\b(?:từng|mỗi|các|những) (?:cây cầu|cầu|công trình|món|sự kiện)\b", masked, re.I)
        or re.search(r"\b(?:cầu|công trình|món|sự kiện) đầu tiên\b", masked, re.I)
    )
    if not grouped or incomplete or len(grouped) > 16:
        return [_result(k, "đối tượng được hỏi", reason="SUBJECT_ROSTER_UNKNOWN") for k in requested]
    checks = []
    for subject, facts in grouped.items():
        text = "\n".join(facts)
        for field in requested:
            if field == "recipe_amount":
                checks.extend(_compare_recipe(subject, text, answer, query))
            else:
                check = _compare_role(field, subject, text, answer, query)
                if field in _ROLES and _contains(query, "đầu tiên"):
                    check["question"] = check["question"].replace("Ai ", "Ai là người đầu tiên ", 1)
                checks.append(check)
    return checks
