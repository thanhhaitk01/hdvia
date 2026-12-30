"""Recognize explicit requests for spoken introductions, not generic lookup."""
import re
from answer_focus import request_phrase
from guide_structure import ROUTE_SCOPE_PHRASES
from knowledge_recognition import normalize

def explicit_intro_script(query):
    q=normalize(query,fold=True)
    if (re.match(r"^(?:hay |vui long |nho (?:ban|anh|chi|em) )?(?:ban )?gioi thieu\b", q)
            and re.search(r"\bcho (?:doan(?: khach)?|khach|du khach)(?: nghe\b|$)", q)):
        return True
    if (re.search(r"\b(?:viet|soan|chuan bi)\b.{0,60}\b(?:doan gioi thieu|loi gioi thieu|bai gioi thieu)\b",q)
            and re.search(r"\b(?:tren xe|cho doan|cho khach|phut|giay|dan doan|du khach)\b",q)):
        return True
    # An affirmative request and a delivery cue distinguish a script from
    # a question about the meaning of “lời dẫn” or a declined script.
    return bool(re.match(r"^(?:hay |vui long )?(?:(?:toi|minh|chung toi) )?"
                         r"(?:can|muon|viet|soan|chuan bi|cho (?:toi|minh)) (?:mot )?(?:doan )?loi dan\b",q)
                and re.search(r"\b(?:tai diem|tren xe|doc tuyen|theo tuyen|theo hanh trinh|cho doan|cho khach|phut|giay)\b",q))


def explicit_route_script(query):
    if not request_phrase(query, *ROUTE_SCOPE_PHRASES):
        return False
    q = normalize(query, fold=True)
    return bool(re.search(r"^(?:hay\s+)?thuyet minh\b|"
                          r"\b(?:viet|soan|chuan bi)(?:\s+\w+){0,5}\s+(?:thuyet minh|loi dan|kich ban)\b", q))
