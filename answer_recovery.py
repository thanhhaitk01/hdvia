"""One bounded second lookup after a miss. No writes or recursive answers."""
import os
import re
import unicodedata

from learning_recheck import introduction, traceable, _title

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
    match = _FRAME.fullmatch(text)
    if not match or _DYNAMIC.search(text):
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
