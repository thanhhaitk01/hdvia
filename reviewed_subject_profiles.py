"""Separate previously reviewed profiles from narrowly scoped facts.

Only an explicit request for the subject's profile can select these subtopics.
Never splice a second unstructured paragraph into an existing claim slot.
"""
import os
import re

from knowledge_recognition import normalize
from reviewed_overview import _supported

# The matcher consumes the entire remainder after *one* resolved entity.
# There are no fallbacks from an unknown named monument or a requested date.
_TYPED = {
    "topic:15/biography": ("PEOPLE", "Tiểu sử", r"(?:tieu su (?:cua )?@|@ la ai)"),
    "topic:09/chronology": ("HISTORY", "Lịch sử hình thành",
        r"(?:luoc su|lich su (?:hinh thanh|phat trien)|cac moc lich su) (?:cua |o |tai )?@"),
    "topic:12/administrative_transition": ("HISTORY", "Thay đổi hành chính",
        r"(?:lich su chia tach|moc chia tach|su kien chia tach) (?:cua |o |tai )?@"),
    "topic:27/landscape": ("ARCHITECTURE", "Kiến trúc và cảnh quan",
        r"(?:(?:nhung )?(?:dac diem |dac trung )?kien truc(?:(?: hoac| va)? canh quan)? "
        r"(?:(?:dang chu y|noi bat) )?(?:cua |o |tai )?@(?: la gi)?|kien truc @ co gi noi bat)"),
    "topic:27/structure": ("ARCHITECTURE", "Kết cấu",
        r"(?:ket cau|kien truc|kieu kien truc|dac diem kien truc) (?:cua )?@"),
    "topic:16/heritage_summary": ("HERITAGE", "Giá trị di sản",
        r"(?:gia tri di san|gia tri noi bat toan cau) (?:cua |o |tai )?@"),
    "topic:25/lacquer": ("CULTURE", "Nghề sơn mài",
        r"nghe son mai (?:cua |o |tai )?@"),
}


def profile_plan(masked, recognition, index):
    subjects = recognition.get("entities") or ()
    if (len(subjects) != 1 or recognition.get("purpose") != "LOOKUP"
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or recognition.get("unresolved_geographic_mentions")
            or os.getenv("HDVIA_AUTOMATION_STOP") != "0"
            or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"):
        return None
    subject = subjects[0]
    eid = subject["entity_id"]
    if not re.search(r"\bzzsubjectboundaryzz\b", masked):
        return None
    body = normalize(masked, fold=True)
    body = re.sub(r"\bzzsubjectboundaryzz(?: zzsubjectboundaryzz)*\b", "@", body)
    body = re.sub(r"^(?:cho toi hoi|hay gioi thieu|gioi thieu ve|tom tat|cho biet) ", "", body)
    options = []
    for facet, (domain, label, pattern) in _TYPED.items():
        if not re.fullmatch(pattern, body):
            continue
        rows = index().get((eid, facet), ())
        if not rows:
            continue
        if len(rows) != 1:
            return None
        row = rows[0]
        if (row.get("entity_id") != eid or row.get("topic_id") != facet
                or row.get("domain") != domain or row.get("entity") != subject.get("name")
                or row.get("related_entity_id") or row.get("answer_scope") or row.get("valid_to")
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not isinstance(row.get("value"), str) or not 0 < len(row["value"]) <= 1200
                or not _supported(row)):
            return None
        options.append({"facet": facet, "label": label, "entity": subject, "strict": True})
    if len(options) != 1:
        return None
    return {"action": "LOOKUP", "topics": [options[0]["facet"]], "jobs": options,
            "scope_mode": "SHARED", "excluded_topics": [], "duration_minutes": None,
            "shared_qualified_gap_scope": True, "subject_profile": True}
