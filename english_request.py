"""Translate complete independent English request forms for the existing router.

Never translate the user's saved text, quotations, itinerary events or follow-ups.
A matched place is a routing label only. The normal evidence checks still apply.
"""
import re

_NUMBERS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split()
_COUNT = r"(?a:[1-9]|1[0-4]|" + "|".join(_NUMBERS) + ")"
_PLAN = re.compile(
    rf"(?:plan|create|build) (?:an? )?(?:(?P<count>{_COUNT})[- ]days? )?"
    r"(?:trip|itinerary|tour) (?P<where>from|in|to|for) (?P<places>.+?)"
    rf"(?: for (?P<length>{_COUNT}) days?)?", re.I)
_HISTORY = re.compile(r"(?:(?:tell me about|explain|describe|what is) (?:the )?)?history of (.+)", re.I)
_GUIDE = re.compile(r"(?:prepare|write|draft) (?:a )?(?:tour )?guide (?:talk|script) (?:about|on|for) (.+)", re.I)
_WEATHER = re.compile(rf"(?:check|show)(?: me)? (?:the )?({_COUNT})[- ]day weather forecast (?:in|for) (.+)", re.I)
_NAMES = {
    "hanoi": "Hà Nội", "ho chi minh city": "TP. Hồ Chí Minh",
    "imperial city of hue": "Đại Nội Huế", "hue imperial city": "Đại Nội Huế",
    "hoi an ancient town": "Phố cổ Hội An", "ha long bay": "Vịnh Hạ Long",
}


def _place(label):
    from knowledge_recognition import normalize, recognize

    if not 1 <= len(label) <= 80 or not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+)*", label):
        return None
    key = label.casefold()
    if key in ("my son", "there", "here", "it"):
        return None
    alias = _NAMES.get(key.removeprefix("the "))
    source = alias or label
    result = recognize(source)
    entities = result.get("entities", [])
    if (len(entities) != 1 or len(result.get("mention_spans", [])) != 1 or result.get("ambiguities")
            or result.get("unresolved_specific") or result.get("unresolved_geographic_mentions")):
        return None
    entity = entities[0]
    name = entity.get("name")
    if not name or not entity.get("is_geographic") or entity.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION":
        return None
    # A recognised substring must not erase a stop, qualifier, date or exclusion.
    if alias:
        return alias
    if key == name.casefold() or (key.isascii() and key == normalize(name, fold=True)):
        return name
    return None


def _days(value):
    return int(value) if value.isdecimal() else _NUMBERS.index(value.casefold()) + 1


def route_english_request(message):
    """Return a local routing query or the original string byte-for-byte."""
    if not isinstance(message, str) or len(message) > 280 or len(message.splitlines()) != 1:
        return message
    query = re.sub(r"^please ", "", " ".join(message.split()), flags=re.I)
    query = re.sub(r"[.?!]$", "", query)
    for pattern, prefix in ((_HISTORY, "Giới thiệu lịch sử "), (_GUIDE, "Soạn bài thuyết minh về ")):
        match = pattern.fullmatch(query)
        if match:
            place = _place(match[1])
            return prefix + place if place else message
    weather = _WEATHER.fullmatch(query)
    if weather:
        place = _place(weather[2])
        count = _days(weather[1])
        if place and count <= 7:
            return f"Xem thời tiết {place} {count} ngày tới"
        return message
    plan = _PLAN.fullmatch(query)
    if not plan or bool(plan["count"]) == bool(plan["length"]):
        return message
    labels = re.split(r"\s*,\s*(?:and\s+)?|\s+(?:to|and|then)\s+|\s*→\s*", plan["places"], flags=re.I)
    if (len(labels) > 8 or (plan["where"].casefold() == "from" and
                           not re.search(r"\s+to\s+|→", plan["places"], re.I))):
        return message
    places = [_place(label) for label in labels]
    if not all(places):
        return message
    count = _days(plan["count"] or plan["length"])
    return f"Lập hành trình {' – '.join(places)} {count} ngày"
