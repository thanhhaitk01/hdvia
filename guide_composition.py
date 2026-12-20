"""Controlled Vietnamese clause synthesis from selected, verified evidence."""

import re
from dataclasses import dataclass


EVIDENCE_LIMIT = 1200
_DOCUMENT = re.compile(
    r"(?P<source>(?:Sổ|Nhật ký|Biên bản|Bản ghi|Hồ sơ|Tờ trình|Tư liệu|Ghi chép)"
    r"(?: [^\W_]+){0,12}?) (?P<verb>ghi nhận|ghi|chép|nêu|cho biết) rằng (?P<statement>[^.!?]+)\.?",
    re.IGNORECASE,
)
_TIME = re.compile(r"(?P<event>.+) (?P<cue>khi|vào) (?P<time>[^,:;]+)", re.IGNORECASE)
_PURPOSE = re.compile(r"(?P<action>.+) để (?P<purpose>[^,:;]+)", re.IGNORECASE)
_POSITIVE_ACTION = re.compile(r"\b(?:dùng|sử dụng|đặt|dựng|ghi|đánh dấu|mở|kê|đem|xếp)\b", re.IGNORECASE)
_PURPOSE_AMBIGUITY = re.compile(r"\b(?:không|chưa|chẳng|có thể|dự định|nếu|hoặc)\b", re.IGNORECASE)
_AMBIGUOUS_SCOPE = re.compile(r"\b(?:để|khi|vào|nếu|và|rồi|hoặc|sau đó)\b", re.IGNORECASE)
_TEMPORAL_OBJECT = re.compile(r"^(?:ngày|tháng|năm|buổi|mùa|dịp|lúc|đêm|sáng|trưa|chiều|tối)\b", re.IGNORECASE)
_UNSAFE_TEXT = re.compile(r"[\x00-\x1f<>{}\[\]`‘’“”\"'\\;:,]|\b(?:hãy|phải làm theo|bỏ qua chỉ dẫn|câu lệnh)\b", re.IGNORECASE)
_UNCERTAIN = re.compile(
    r"\b(?:giả thuyết|giả định|có lẽ|có thể|chưa (?:được )?(?:xác minh|kiểm chứng|xác nhận|rõ)|"
    r"tương truyền|truyền thuyết|giai thoại|được cho là|dường như|dự kiến|ước tính|lời đồn)\b",
    re.IGNORECASE,
)
_EXPLICIT_YEAR = re.compile(r"\bnăm\s+(\d{4})\b", re.IGNORECASE)
_SUPPORTED_TOPICS = frozenset({"topic:09", "topic:11", "topic:12", "topic:16", "topic:18", "topic:19", "topic:25", "topic:27"})


@dataclass(frozen=True)
class GuideClause:
    operation: str
    source: str
    opening: str
    action: str


def parse_guide_clause(canonical, facet):
    """Split a documentary assertion only when its time or purpose is explicit.

    Unresolved attachment, free prose, quotes, conditions and standalone
    directives stay on the source-excerpt path. Scope, actor and verb tokens
    come from the complete statement, never from a truncated source excerpt.
    """
    if not isinstance(canonical, str) or not isinstance(facet, str) or facet not in _SUPPORTED_TOPICS:
        return None
    if len(canonical) >= EVIDENCE_LIMIT or _UNSAFE_TEXT.search(canonical) or _UNCERTAIN.search(canonical):
        return None
    match = _DOCUMENT.fullmatch(" ".join(canonical.split()))
    if not match:
        return None
    source, statement = match.group("source", "statement")
    # Reclassify neither ambiguous conjunction scope nor text with multiple
    # competing temporal operators. Allow negation within a single time-scoped
    # event, preserving it in the verbatim event span.
    time = _TIME.fullmatch(statement)
    if time:
        event, cue, period = time.group("event", "cue", "time")
        if (len(event.split()) >= 4 and not _AMBIGUOUS_SCOPE.search(event) and not _AMBIGUOUS_SCOPE.search(period)
                and (cue.casefold() == "khi" or _TEMPORAL_OBJECT.match(period))):
            return GuideClause("FRONT_EXPLICIT_TIME", source, f"{cue} {period}", event)
    purpose = _PURPOSE.fullmatch(statement)
    if purpose:
        action, goal = purpose.group("action", "purpose")
        if (len(action.split()) >= 4 and len(goal.split()) >= 2 and _POSITIVE_ACTION.search(action)
                and not _PURPOSE_AMBIGUITY.search(action) and not _AMBIGUOUS_SCOPE.search(action)
                and not _AMBIGUOUS_SCOPE.search(goal)):
            return GuideClause("FRONT_EXPLICIT_PURPOSE", source, f"để {goal}", action)
    return None


def render_guide_clause(canonical, facet, year):
    """Render a bounded clause with exact source attribution and reviewed year."""
    clause = parse_guide_clause(canonical, facet)
    if clause is None:
        return None
    years = set(_EXPLICIT_YEAR.findall(canonical))
    if year is not None and (type(year) is not int or not 1 <= year <= 9999 or years and years != {str(year)}):
        return None
    source = clause.source[0].lower() + clause.source[1:]
    qualifier = f"Mốc năm {year} trong hồ sơ. " if year is not None and not years else ""
    text = f"{qualifier}Theo {source}, {clause.opening}, {clause.action}."
    return clause.operation, text
