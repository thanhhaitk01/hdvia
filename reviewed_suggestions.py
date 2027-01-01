"""One clarification from the current FAQ snapshot. No evidence promotion."""
import math
import re
from collections import Counter

from knowledge_claims import has_public_evidence, validate_ledger_record
from knowledge_recognition import normalize
from learning_recheck import reviewed_answer
from reviewed_question_support import (_LIVE, _clean, _place, _same_sites, scoped_record)

# Ranking is never a fact check. Keep a narrow subset of static questions.
_EXCLUDE = re.compile(
    r"\b(?:khong|chua co|ngoai tru|tru khi|ngoai ra|thay vi|tra loi sai|bo qua|hoac|"
    r"gia|ve vao|duong di|lich|dat phong|thuc don|ban o|mua o|van chuyen|mua ve|"
    r"khoi hanh|khan cap|nguy hiem|canh bao|ton bao nhieu|may gio|hien gio|luc nao|"
    r"(?:tuan|thang|quy|nam|mua|dot) (?:nay|sau|toi|truoc)|sap toi|gan day|gan nhat|"
    r"video|anh chup|dia chi|lien lac|dien thoai|thuyet minh|so sanh|thong tin ca nhan|so dien thoai|dia chi nha|ngay sinh|sinh ngay|suc khoe|phong tranh)\b")
_KIND = (
    ("how", r"ra sao|the nao|cach nao|lam sao|nhu nao"),
    ("why", r"vi sao|tai sao|ly do|sao lai|sao|nguyen nhan|do dau"),
    ("who", r"ai|vi nao|nguoi nao|thu tuong nao|chua nao"),
    ("what", r"gi|nhung gi|dieu gi"),
)
_STOP = set("o tai sao vi co vay nhi gi ai nao cac nhung la em anh cho toi ban minh "
            "muon biet thi ra nhung the duoc ma mot do den cua voi ve da khi lai trong cung".split())
_FEATURES = frozenset("xanh đỏ đen vàng trắng tím nâu bắc nam đông tây trước sau trái phải".split())


def _kind(text):
    return next((key for key, expr in _KIND if re.search(r"\b(?:" + expr + r")\b", text)), None)


# "What" can ask for different attributes of the same named subject.
# Preserve all explicit attributes, including a second request after "và".
_ATTRIBUTES = (
    r"ten (?:la |goi |goi la )?gi|goi (?:la |bang ten )?gi|co ten nao",
    r"y nghia|tuong trung|bieu trung|ham y",
    r"chat lieu|vat lieu|lam bang gi|tac bang gi|duc bang gi",
    r"(?:nam|thang|ngay|the ky|the ki) nao|bao gio|khi nao|nam bao nhieu",
    r"bao nhieu (?:nam|thang|ngay)|bao lau",
)


def _attributes(text):
    return tuple(bool(re.search(r"\b(?:" + pattern + r")\b", text)) for pattern in _ATTRIBUTES)


def _best(query, rows):
    """Okapi BM25 over the request snapshot. Ties and weak margins abstain."""
    words = set(query.split()) - _STOP
    if len(words) < 3:
        return None
    documents = []
    frequency = Counter()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("question",""), str):
            return None
        text = normalize(row.get("question"), fold=True)
        if text == query:
            return None  # Never route around an exact match or a held collision.
        terms = Counter(text.split())
        frequency.update(words.intersection(terms))
        documents.append((row, text, terms))
    size = len(documents)
    avg = sum(d.total() for _, _, d in documents) / size
    if not avg:
        return None
    weights = {w:math.log1p((size - frequency[w] + .5)/(frequency[w] + .5)) for w in words}
    candidates = []
    for row, text, terms in documents:
        overlap = words.intersection(terms)
        if len(overlap) < 3:
            continue
        length_penalty = 1.2 * (.25 + .75 * terms.total()/avg)
        score = sum(weights[w] * 2.2 * terms[w]/(terms[w] + length_penalty) for w in sorted(overlap))
        candidates.append((score, row, text, len(overlap)))
    candidates.sort(key=lambda item: -item[0])
    if (not candidates or candidates[0][3] < .5 * len(words)
            or len(candidates) > 1 and candidates[0][0] < 1.35 * candidates[1][0]):
        return None
    return candidates[0][1:3]


def suggest(query, base, rows, recognize, allowed):
    if (base.get("scope_incomplete") or base.get("answer_scope_gaps")
            or not isinstance(rows, (list, tuple)) or not 0 < len(rows) <= 1024
            or not isinstance(query, str) or not 12 <= len(query) <= 200
            or not re.fullmatch(r"[\w ,’-]+[?]?", query)
            or base.get("intent") not in {"GENERAL_QA", "CULTURE", "HISTORY", "RELIGION", "HERITAGE"}):
        return None
    text = normalize(query, fold=True)
    kind = _kind(text)
    if not kind or _EXCLUDE.search(text) or _LIVE.search(text):
        return None
    best = _best(text, rows)
    if not best:
        return None
    row, candidate = best
    canonical = row["question"]
    if (not isinstance(canonical, str) or not re.fullmatch(r"[\w ,’-]{12,200}[?]", canonical)
            or _attributes(candidate) != _attributes(text)
            or _kind(candidate) != kind or _LIVE.search(candidate) or _EXCLUDE.search(candidate)
            or re.findall(r"\d+", text) != re.findall(r"\d+", candidate)
            or row.get("domain") not in allowed or row.get("related_entity_id")
            or row.get("manual_hold") or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"):
        return None
    validate_ledger_record(row)
    if not has_public_evidence(row) or not scoped_record(row) or not reviewed_answer(row):
        return None
    if set(normalize(query).split()).intersection(_FEATURES) - set(normalize(canonical).split()):
        return None
    recognition = recognize(query)
    entities = recognition.get("entities", ())
    if (not _clean(recognition) or (entities and not _place(entities, row))
            or not _same_sites(query, canonical, recognition.get("unresolved_specific", ()))):
        return None
    # Preserve an explicit multi-word name as typed, including diacritics.
    tokens = re.findall(r"[^\W_]+", query)
    if tokens and tokens[0].casefold() in {"ở", "tại", "dân", "về", "đến", "vì", "thăm", "ngoài"}:
        tokens = tokens[1:]
    names = {normalize(a+" "+b) for a, b in zip(tokens,tokens[1:]) if a[0].isupper() and b[0].isupper()}
    if not names or not all(" "+name+" " in " "+normalize(canonical)+" " for name in names):
        return None
    return {**base, "related_question": canonical,
            "answer": base.get("answer", "").rstrip() + "\n\nBạn có muốn hỏi “" + canonical + "”"}
