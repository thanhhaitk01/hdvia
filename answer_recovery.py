"""One bounded second lookup after a miss. No writes or recursive answers."""
import os
import re
import unicodedata

from learning_recheck import introduction, traceable, _title, reviewed_answer
from knowledge_claims import has_public_evidence

# Preserve every word of the subject. Only remove conversational framing.
_FRAME = re.compile(
    r"(?:(?:bạn |anh |chị )?(?:có thể )?(?:giới thiệu|kể|nói|chia sẻ)"
    r"(?: cho (?:tôi|mình|em|anh))?(?: một chút| đôi nét)? về |"
    r"(?:tôi|mình|em) muốn biết (?:thêm )?về )"
    r"(.+?)(?: nhé| nha| được không| giúp (?:mình|tôi))?[?.!]?", re.I)
_DYNAMIC = re.compile(
    r"\b(?:giá|vé|mở cửa|đóng cửa|hôm nay|ngày mai|bây giờ|hiện tại|"
    r"thời tiết|cảnh báo|an toàn|đường đi|lịch trình|so sánh|chi phí)\b", re.I)


def recover(question, recognition, rows):
    if (os.getenv("HDVIA_AUTOMATION_STOP") != "0"
            or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(question) > 180):
        return None
    text = " ".join(unicodedata.normalize("NFC", question).split())
    if _DYNAMIC.search(text):
        return None
    if re.fullmatch(r".+ có (?:nét )?gì nổi bật[?]?", text, re.I):
        return _exact_landmark(text, recognition, rows)
    match = _FRAME.fullmatch(text)
    if not match:
        return None
    subject = match[1].strip()
    if not subject or _title(subject) != subject.casefold():
        return None
    try:
        result = introduction(subject, recognition, rows)
        if not result:
            return None
        verified = [row for row in rows if isinstance(row.get("question"), str)
                    and _title(row["question"]) == subject.casefold()
                    and row.get("publication_authorized") is True
                    and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                    and traceable(result, row)]
        if len(verified) != 1 or os.getenv("HDVIA_AUTOMATION_STOP") != "0":
            return None
        return result
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _exact_landmark(text, recognition, rows):
    """A landmark overview can be indexed as architecture. Require the original question."""
    entities = recognition.get("entities") or []
    if len(entities) != 1:
        return None
    entity_id = entities[0].get("entity_id") or ""
    if not entity_id.startswith("poi:"):
        return None
    key = text.rstrip("?").casefold()
    matches = [x for x in rows if isinstance(x, dict) and x.get("entity_id") == entity_id
               and isinstance(x.get("question"), str)
               and " ".join(x["question"].split()).rstrip("?").casefold() == key]
    if len(matches) != 1:
        return None
    x = matches[0]
    if (x.get("domain") != "DESTINATION" or x.get("topic_id") != "topic:27"
            or x.get("publication_authorized") is not True
            or x.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or x.get("status") != "VERIFIED" or not x.get("origin_candidate_ids")
            or not x.get("knowledge_id") or not x.get("revision") or not x.get("entity")
            or not isinstance(x.get("value"), str) or not x["value"].strip()):
        return None
    try:
        result = reviewed_answer(x) if has_public_evidence(x) else None
        if result and traceable(result, x) and os.getenv("HDVIA_AUTOMATION_STOP") == "0":
            return result
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return None
