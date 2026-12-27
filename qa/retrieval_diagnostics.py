"""Offline evidence flow. Missing output alone does not prove an empty warehouse."""
from collections import Counter, defaultdict
from contextvars import ContextVar
from hashlib import sha256
from contextlib import contextmanager
import re

from qa.independent_requirements_vi import active, fold

_INDEX = ContextVar("qa_evidence_diagnostic_index", default=None)

# These are additional diagnostic probes; no answer, grade or plan is used to form them.
PATTERNS = {
    "topic:01": r"vi tri|dia ly|ranh gioi|nam (?:chinh xac )?o dau",
    "topic:09": r"moc hinh thanh|lich su hinh thanh|qua trinh hinh thanh",
    "topic:10": r"nguon goc ten|ten goi khac",
    "topic:13": r"khang chien|cach mang",
    "topic:14": r"hanh chinh|dia gioi|sap nhap",
    "topic:15": r"danh nhan|nhan vat lich su|tieu su",
    "topic:16": r"di tich|di san",
    "topic:17": r"doi song|con nguoi|cong dong",
    "topic:18": r"van hoa",
    "topic:18/customs": r"phong tuc|tap quan",
    "topic:19": r"le hoi|ngay hoi",
    "topic:20": r"tin nguong|ton giao",
    "topic:21": r"co so tho tu|den chua",
    "topic:22": r"nghe thuat|dien xuong",
    "topic:25": r"lang nghe|nghe truyen thong",
    "topic:26": r"dac san|mon an|am thuc|san vat|mon dac trung",
    "topic:31/population_total": r"dan so",
    "topic:36": r"diem du lich|diem tham quan|thang canh",
    "topic:40": r"trai nghiem|tuyen du lich",
}
# Dedicated labels only. Do not export the underlying evidence or user text.
LABELS = {
    "CONTRADICTION": "Có chi tiết mâu thuẫn với chứng cứ",
    "SOURCE_REVIEW": "Cần xác minh tư liệu hoặc phiên bản",
    "CANDIDATE_NOT_SHOWN": "Kho có bản ghi cùng chủ đề chưa xuất hiện trong chứng cứ trả về",
    "NO_CANDIDATE": "Chưa thấy bản ghi đúng cặp chủ thể và chủ đề trong kho đã kiểm",
    "MISSING_CONTEXT": "Chưa đủ dấu vết để định vị phần thiếu",
    "ANSWER_REVIEW": "Kiểm lại câu trả lời với dữ kiện đã chọn",
    "DETAIL_GAP": "Cần kiểm thêm ý cụ thể",
    "OPERATIONAL": "Cần chứng cứ vận hành theo thời điểm",
    "MEDIA": "Cần kiểm chứng hình ảnh",
    "TRACE_FOUND": "Đã đối chiếu được chứng cứ",
    "NOT_CHECKED": "Chưa thực hiện được kiểm tra bổ sung",
}


@contextmanager
def inventory_context():
    """Only the stopped snapshot owns the cache. Never cache across sessions."""
    token = _INDEX.set({})
    try:
        yield
    finally:
        _INDEX.reset(token)


def _eligible_topics(instant):
    from qa.frozen_answer_scope import stopped_review_enabled, review_claims
    from knowledge_claims import has_public_evidence

    cache = _INDEX.get()
    if cache is None or not stopped_review_enabled():
        return None
    if cache.get("instant") != instant:
        index = defaultdict(set)
        for claim in review_claims().values():
            if has_public_evidence(claim, now=instant):
                index[claim["entity_id"]].add(claim["topic_id"])
        cache.update(instant=instant, index=dict(index))
    return cache["index"]


def diagnose_topics(query, topics):
    result = set()
    for sentence in re.split(r"[;.!?]+", fold(query)):
        for enabled, span in active(sentence):
            for key, pattern in PATTERNS.items():
                if re.search(r"\b(?:" + pattern + r")\b", span):
                    (result.add if enabled else result.discard)(key)
    if any(key.startswith("topic:26/") for key in topics):
        result.discard("topic:26")
    return result | set(topics)


def _stage(query, topics, rows, instant):
    from knowledge_recognition import recognize
    links = {(row["entity_id"], row["claim_key"]) for row in rows}
    target = diagnose_topics(query, topics)
    info = {"requested_topics": sorted(target), "pairs_expected": 0,
            "pairs_present": 0, "pairs_shown": 0, "availability": "UNRESOLVED"}
    if not target:
        return info
    index = _eligible_topics(instant)
    if index is None:
        return dict(info, availability="NO_SNAPSHOT")
    identity = recognize(query)
    ids = {item["entity_id"] for item in identity["entities"]}
    if len(ids) != 1 or identity.get("ambiguities") or identity.get("unresolved_specific"):
        return info
    entity, = ids
    from knowledge_cognition import BY_ID

    # Generate a question about each separate *topic*, independently of the answer.
    # A topic match only establishes provenance and never a semantic pass.
    name = identity["entities"][0].get("name") or entity
    probes = []
    for topic in sorted(target):
        label = BY_ID[topic][1] if topic in BY_ID else topic
        prompt = f"Có chứng cứ đã duyệt về {label.lower()} của {name} trong lời đáp không?"
        in_snapshot = topic in index.get(entity, ())
        delivered = in_snapshot and (entity, topic) in links
        probes.append({"topic": topic, "question_sha256": sha256(prompt.encode()).hexdigest(),
                       "in_snapshot": in_snapshot, "delivered": delivered})
    return dict(info, availability="OBSERVED", pairs_expected=len(probes),
                pairs_present=sum(p["in_snapshot"] for p in probes),
                pairs_shown=sum(p["delivered"] for p in probes), probes=probes)


def diagnose(query, layer, audit, rows, instant):
    if layer != "STABLE_KNOWLEDGE":
        stage = "MEDIA" if layer == "MEDIA_REVIEW" else "OPERATIONAL"
        return {"stage": stage, "availability": "SPECIALIST"}
    issues = set(audit["reasons"])
    info = _stage(query, audit["topics"], rows, instant)
    if "CONTRADICTED" in issues:
        stage = "CONTRADICTION"
    elif issues & {"REFERENCE_EVIDENCE", "SOURCE_UNAVAILABLE", "UNCONFIRMED_RECORD",
                   "INVALID_RECORD", "SOURCE_MISMATCH"}:
        stage = "SOURCE_REVIEW"
    elif issues & {"UNBOUND_TEXT", "WRONG_GAP", "SUBJECT_MISMATCH", "WRONG_TOPIC"}:
        stage = "ANSWER_REVIEW"
    elif info["pairs_present"] > info["pairs_shown"]:
        stage = "CANDIDATE_NOT_SHOWN"
    elif "DETAIL_REVIEW" in issues:
        stage = "DETAIL_GAP"
    elif info["pairs_expected"] > info["pairs_present"]:
        stage = "NO_CANDIDATE"
    elif audit["state"] == "REVIEW":
        stage = "ANSWER_REVIEW"
    elif rows and audit["state"] == "NO_NEW_FLAG":
        stage = "TRACE_FOUND"
    else:
        stage = "MISSING_CONTEXT"
    return dict(info, stage=stage)


def stage_counts(checks):
    counts, unmet = Counter(), Counter()
    for row in checks:
        d = (row.get("independent_audit") or {}).get("retrieval", {})
        key = d.get("stage")
        if key not in LABELS:
            key = "NOT_CHECKED"
        counts[key] += 1
        if not row["ok"]:
            unmet[key] += 1
    return {"all": dict(sorted(counts.items())), "not_passed": dict(sorted(unmet.items()))}
