"""Conservative static-topic routing. No persistence of queries or chat history."""
import base64
import json
import os
import re
import zlib
from functools import lru_cache

TOPICS = ("topic:09", "topic:18", "topic:26", "topic:27")
CUES = (
    r"ls|lich su+|lic su|chuyen xua+|trieu dai|thoi truoc|bien co",
    r"vh|phong tuc|phog tuc|tap quan+|tuc le|nep song|le lang",
    r"mon ngon+|dac san+|an chi|an gi|an j|mon an+|qua banh|am thuc+",
    r"kien truc+|kien trucg|kieu nha|cach xay+|cot keo|mai ngoi+|nha cua")
# Full input allowlist. No unrecognized trailing actions, dates or conditions.
FILL = r"(?:xin|ke|ve|o|tai|cua|thi|cho|biet|tui|ben|ben do|no|ni|co|nao|gi|chi|j|ntn|sao|ra|rang|rua|hong|ko|k|dc|nha|nhe|nghen|vay|giup|muon|nghe|thu|v|z|ngoai|mien|o do|nay|ngon|dac trung|ngan gon|xua)"
PATTERNS = tuple(re.compile(r"(?:"+FILL+r" ){0,6}(?:"+cue+r")(?: "+FILL+r"){0,6}") for cue in CUES)


@lru_cache(maxsize=1)
def models():
    from guide_vectors import DATA
    return json.loads(zlib.decompress(base64.b64decode(DATA,validate=True)))


def pick(scores):
    order = sorted(scores,key=scores.get)
    if scores[order[-1]] - scores[order[-2]] >= 1:
        return order[-1]


def score(text):
    from knowledge_recognition import normalize
    third, fourth = models()
    words = normalize(text).split()
    keys = words + [a+" "+b for a,b in zip(words,words[1:])]
    topic = pick({label:sum(row.get(k,0.) for k in keys) for label,row in third.items()})
    folded = normalize(text, fold=True)
    words = folded.split()
    keys = set(words + [a+" "+b for a,b in zip(words,words[1:])] +
               ["#"+s[i:i+3] for s in words if len(s)>=4 for i in range(len(s)-2)])
    scores = [0.]*10
    for k in sorted(keys):
        if k in fourth:
            for i,v in enumerate(fourth[k]):
                scores[i] += v
    intent = pick(dict(enumerate(scores)))
    return topic,intent


def extra_topic(masked):
    if os.getenv("HDVIA_AUTOMATION_STOP")!="0" or len(masked)>300:
        return None
    from knowledge_recognition import normalize
    text = re.sub(r"(?:zzsubjectboundaryzz *)+", " ", masked)
    folded = normalize(text,fold=True)
    # Colloquial food requests with no venue, price or live-service constraint.
    if re.fullmatch(r"(?:(?:o|tai|den|toi|di|ghe|thi|minh|tui|nen|thu|cho|hoi|xin|goi y|giup|em|anh) ){0,5}"
                    r"(?:mon (?:gi|nao) (?:nen thu|nen an)(?: khi (?:den|toi|ghe))?|co (?:gi|chi|j|mon (?:gi|chi|nao)) ngon|(?:an|thu) (?:mon )?(?:gi|chi|j|nao)(?: ngon| cho ngon)?|mon (?:gi|chi|nao) ngon|mon ngon|dac san)"
                    r"(?: (?:o|tai|cua|vay|nhi|the|ha|na|nhe|a|rua|nha|khong|ko|k|day|ban|oi)){0,4}", folded):
        return "topic:26"
    hits = [i for i,r in enumerate(PATTERNS) if r.fullmatch(folded)]
    if len(hits)!=1:
        return None
    i = hits[0]
    topic, intent = score(text)
    if intent == i and topic in (None,TOPICS[i]):
        return TOPICS[i]


def ready():
    try:
        return (extra_topic("ăn chi zzsubjectboundaryzz")=="topic:26"
                and score("phong tục")[0]=="topic:18"
                and canonical("ăn chi ở Đà Nẵng")=="ẩm thực ở Đà Nẵng")
    except Exception:
        return False


# A colon-delimited reporting or citation envelope is presentation, not
# a geographic subject or domain cue. Match only complete known envelopes.
# Never rewrite the body, infer a name, remove an extra condition, or enable
# learned topic expansion while STOP is active.
# Resolve reporting verbs before planning. Waiting for a successful exact
# FAQ retry loses partially supported answers and their outstanding facets.
_QUESTION_ENVELOPES = re.compile(
    r"(?:(?:mot (?:vi )?)?(?:du )?khach(?: trong doan| (?:dang )?tham quan)?|"
    r"ca doan|(?:anh chi|moi nguoi) trong doan) (?:hoi|dat cau hoi|thac mac|muon biet)|"
    r"cau hoi cua (?:du )?khach|"
    r"(?:(?:xin|vui long) )?(?:tra loi(?: dung trong tam)? va dan nguon cho cau hoi|"
    r"giai thich va cho biet nguon tham khao)"
)


def unwrap_question_envelope(query):
    """Separate one explicit presentation envelope; keep all body text."""
    if not isinstance(query, str) or len(query) > 260 or "\n" in query or "\r" in query:
        return query
    prefix, separator, body = query.partition(":")
    if not separator or not body.strip() or not prefix.strip():
        return query
    import unicodedata
    prefix = unicodedata.normalize("NFC", prefix.strip())
    if any(not (c.isalpha() or c == " ") for c in prefix):
        return query
    from knowledge_recognition import normalize
    if not _QUESTION_ENVELOPES.fullmatch(normalize(prefix, fold=True)):
        return query
    return body.strip()


def canonical(q):
    if os.getenv("HDVIA_AUTOMATION_STOP") != "0":
        return q
    from knowledge_recognition import recognize
    # Separate audience instructions from the topic, even when more
    # formatting guidance follows. Preserve embedded history questions.
    q = re.sub(r"(?i)(?<=[.!?])\s+(?:dành )?cho (?:đoàn |nhóm )?khách (?:yêu|thích) lịch sử(?:[.!?]+(?=\s|$)|$)", "", q)
    audience = re.search(r"(?i)\s+(?:dành )?cho (?:đoàn |nhóm )?khách (?:yêu|thích) lịch sử[.!?]*\s*$", q)
    if audience and re.search(r"(?i)\b(?:ẩm thực|đặc sản|ăn (?:gì|chi)|món (?:gì|nào|ngon)|có (?:gì|chi) ngon)\b", q[:audience.start()]):
        q = q[:audience.start()]
    # Keep practical-example instructions distinct from requests about
    # relationships or booking an experience; leave the main clause intact.
    q = re.sub(r"(?i)(?<!mối)\s+liên hệ (?:với )?(?:trải nghiệm thực tế|thực tiễn|thực tế)(?=[.!?]|$)",
               " Cho ví dụ thực tế", q)
    r = recognize(q)
    topic = r.get("language_topic")
    if (not topic and not r.get("topics") and r.get("status") == "RECOGNIZED"
            and r.get("purpose") == "LOOKUP" and len(r["mention_spans"]) == 1
            and r["entities"][0].get("is_geographic")):
        from knowledge_recognition import normalize
        span = r["mention_spans"][0]
        words = normalize(q).split()
        words[span["start"]:span["end"]] = ["zzsubjectboundaryzz"]
        # Only expand the short festival question after isolating the place.
        if re.fullmatch(r"(?:(?:ở|tại) )?zzsubjectboundaryzz có hội (?:gì|chi|nào)", " ".join(words)):
            return re.sub(r"(?i)\bcó hội\b", "có lễ hội", q, count=1)
        masked = re.sub(r"\bgiả (?:định|thuyết)\b", "assumption", " ".join(words))
        plain = normalize(masked, fold=True)
        if (re.search(r"\b(?:co (?:gi|chi|mon nao|mon gi) ngon|mon (?:gi|nao) (?:nen thu|nen an)|an (?:gi|chi) rua)\b", plain)
                and not re.search(r"\b(?:gia|quan|mo cua|di ung|dat ban|benh|thuoc|khoang cach|duong di|thoi tiet|khong an|ve xe|duoi|chay|hom nay|nha hang|tre em|ngan sach|gio|o dau)\b|\d", plain)):
            return "Ẩm thực. " + q
    if topic not in TOPICS or len(r["mention_spans"]) != 1:
        return q
    label = ("lịch sử","văn hóa","ẩm thực","kiến trúc")[TOPICS.index(topic)]
    return label+" ở "+r["entities"][0]["name"]
