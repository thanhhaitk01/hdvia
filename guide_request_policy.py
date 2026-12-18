"""Recognize explicit requests for spoken introductions, not generic lookup."""
import re
from answer_focus import request_phrase
from guide_structure import ROUTE_SCOPE_PHRASES
from knowledge_recognition import normalize

def explicit_intro_script(query):
    q=normalize(query,fold=True)
    return bool(re.search(r"\b(?:viet|soan|chuan bi)\b.{0,60}\b(?:doan gioi thieu|loi gioi thieu|bai gioi thieu)\b",q)
                and re.search(r"\b(?:tren xe|cho doan|cho khach|phut|giay|dan doan|du khach)\b",q))


def explicit_route_script(query):
    if not request_phrase(query, *ROUTE_SCOPE_PHRASES):
        return False
    q = normalize(query, fold=True)
    return bool(re.search(r"^(?:hay\s+)?thuyet minh\b|"
                          r"\b(?:viet|soan|chuan bi)(?:\s+\w+){0,5}\s+(?:thuyet minh|loi dan|kich ban)\b", q))
