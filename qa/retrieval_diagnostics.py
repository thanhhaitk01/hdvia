"""Offline evidence flow. Missing output alone does not prove an empty warehouse."""
from collections import Counter, defaultdict
from contextvars import ContextVar
from hashlib import sha256
from contextlib import contextmanager
import re
import unicodedata
import json
from datetime import date
from zoneinfo import ZoneInfo

from qa.independent_requirements_vi import active, fold

_INDEX = ContextVar("qa_evidence_diagnostic_index", default=None)
_NEARBY = r"(?:dia danh(?: poi)?|poi|diem tham quan) (?:quan trong )?lan can"
_POSITION = r"vi tri|dia ly|ranh gioi|nam (?:chinh xac )?o dau"
_ARCH_LANDSCAPE = r"dac diem kien truc (?:hoac )?canh quan"
_FESTIVAL_ALTERNATIVE = re.compile(
    r"\b(?:le hoi (?:hoac|hay) su kien van hoa|su kien van hoa (?:hoac|hay) le hoi)\b"
)

# These are additional diagnostic probes; no answer, grade or plan is used to form them.
PATTERNS = {
    "topic:01": _POSITION + "|" + _NEARBY,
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
    "topic:27": r"chi tiet kien truc",
    "topic:31/population_total": r"dan so",
    "topic:36": r"diem du lich|diem tham quan|thang canh",
    "topic:36/site_interpretation": r"cau hoi (?:du khach )?thuong (?:hoi|gap).{0,100}(?:hdv|giai thich)",
    "topic:40": r"trai nghiem|tuyen du lich",
}
# Dedicated labels only. Do not export the underlying evidence or user text.
LABELS = {
    "CONTRADICTION": "Có chi tiết mâu thuẫn với chứng cứ",
    "SOURCE_REVIEW": "Cần xác minh tư liệu hoặc phiên bản",
    "CANDIDATE_NOT_SHOWN": "Kho có bản ghi cùng chủ đề chưa xuất hiện trong chứng cứ trả về",
    "NO_CANDIDATE": "Thiếu ít nhất một cặp chủ thể và chủ đề trong phạm vi đã kiểm",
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
        nearby = defaultdict(set)
        today = instant.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        for claim in review_claims().values():
            if has_public_evidence(claim, now=instant):
                index[claim["entity_id"]].add(claim["topic_id"])
                if (claim.get("topic_id") == "topic:01"
                        and claim.get("claim_scope") == "NEARBY_POI_RELATION"
                        and claim.get("domain") == "GEOGRAPHY"
                        and claim.get("publication_authorized") is True
                        and claim.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                        and isinstance(claim.get("related_entity_id"), str)
                        and claim["related_entity_id"].strip()
                        and claim["related_entity_id"] != claim["entity_id"]):
                    mark = claim.get("as_of")
                    try:
                        observed = date.fromisoformat(mark)
                    except (TypeError, ValueError):
                        continue
                    if mark == observed.isoformat() and observed <= today:
                        nearby[claim["entity_id"]].add((claim["related_entity_id"], mark))
        cache.update(instant=instant, index=dict(index), nearby=dict(nearby))
    return cache["index"]


# Independent questions about requested facets. Do not consult the answer
# planner or treat a mention, a contact request or proximity as a relation.
_LINK = re.compile(r"\b(?:(?:lien he|lien quan|ket noi|quan he)(?: truc tiep)? (?:voi|den|toi)"
                   r"|ganlienvoi)\b")
_ITEMS = {"topic:36": r"dia diem|dia danh|diem tham quan|thang canh",
          "topic:15": r"nhan vat|danh nhan", "topic:12": r"su kien|bien co|moc lich su",
          "topic:16": r"di san|di tich"}
_RITE = "topic:20/ritual_practice"


def _compound_probes(query, explicit):
    # Distinguish "gắn" from "gần", and the plural "những" from "nhưng".
    text = unicodedata.normalize("NFC", query.casefold())
    text = re.sub(r"\bgắn\s+(?:(?:liền|bó|trực tiếp)\s+)?với\b", "ganlienvoi", text)
    text = re.sub(r"\bnhững\b", "cac", text)
    extra = set()
    for sentence in re.split(r"[;.!?]+", fold(text)):
        restrict = re.search(r"\bchi (?:hoi|muon|can|lay|giu|noi ve)\b", sentence)
        for enabled, part in active(sentence):
            terms = {key for key, expr in _ITEMS.items()
                     if re.search(r"\b(?:" + expr + r")\b", part)}
            if not enabled:
                extra.difference_update(terms)
                if re.search(r"\bnghi le\b", part):
                    extra.discard(_RITE)
                continue
            if ({"topic:20", "topic:21"} <= explicit
                    and re.search(r"\b(?:tin nguong|ton giao)\b", part)
                    and re.search(r"\b(?:co so tho tu|den chua)\b", part)
                    and re.search(r"\bnghi le(?=$|,| (?:o|tai|nao|va|ganlienvoi|nhu the nao)\b)", part)
                    and not re.search(r"\b(?:le hoi|ngay hoi)\b", part)):
                extra.add(_RITE)
            if restrict and part.strip() == sentence[restrict.end():].strip() and terms:
                extra.difference_update(_ITEMS.keys() - terms)
            if len(terms) < 2:
                continue
            if re.search(r"\blien he voi (?:ai|nguoi|ban to chuc|don vi|bo phan|khach san)\b", part):
                continue
            halves = _LINK.split(part)
            if len(halves) != 2 or not all(piece.strip() for piece in halves):
                continue
            for side in halves:
                if not re.search(r"\b(?:nao|liet ke|ke ten)\b", side):
                    continue
                # Require an actual list in the same clause on one side.
                if not re.search(r",|\b(?:va|cung)\b", side):
                    continue
                listed = {key for key in terms if re.search(r"\b(?:" + _ITEMS[key] + r")\b", side)}
                if len(listed) >= 2:
                    extra.update(listed)
    return extra


def diagnose_topics(query, topics):
    result = set()
    for sentence in re.split(r"[;.!?]+", fold(query)):
        for enabled, span in active(sentence):
            # In this alternative, "cultural" qualifies the event. Keep
            # separate culture requests, exclusions and caller-supplied topics.
            span = _FESTIVAL_ALTERNATIVE.sub("le hoi", span)
            for key, pattern in PATTERNS.items():
                if re.search(r"\b(?:" + pattern + r")\b", span):
                    (result.add if enabled else result.discard)(key)
    if any(key.startswith("topic:26/") for key in topics):
        result.discard("topic:26")
    return result | _compound_probes(query, result) | set(topics)


def scope_key(entity, topic, scope):
    """Stable diagnostic identity, independent of display name and query wording."""
    return sha256(json.dumps([entity, topic, scope], ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def _stage(query, topics, rows, instant):
    from knowledge_recognition import recognize
    links = {(row["entity_id"], row["claim_key"]) for row in rows}
    target = diagnose_topics(query, topics)
    info = {"requested_topics": sorted(target), "pairs_expected": 0,
            "pairs_present": 0, "pairs_shown": 0, "availability": "UNRESOLVED"}
    active_spans = [span for enabled, span in active(fold(query)) if enabled]
    if any(re.search(r"\b" + _ARCH_LANDSCAPE + r"\b", span) for span in active_spans):
        # The landscape branch is not necessarily architectural or one
        # specific terrain type. Leave the alternative to specialist review.
        info["alternative_scope_hint"] = "ARCHITECTURE_OR_LANDSCAPE_REVIEW"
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

    # Independent probes are pointers, not mandatory facets or a semantic pass.
    # A nearby relationship is narrower than a mere location record.
    near = any(re.search(r"\b" + _NEARBY + r"\b", span) for span in active_spans)
    position = any(re.search(r"\b(?:" + _POSITION + r")\b", span) for span in active_spans)
    name = identity["entities"][0].get("name") or entity
    probes = []
    for topic in sorted(target):
        scopes = ["NEARBY_POI_RELATION"] if topic == "topic:01" and near else [None]
        if scopes[0] and position:
            scopes.insert(0, None)
        for scope in scopes:
            label = BY_ID[topic][1] if topic in BY_ID else topic
            if scope:
                label = "quan hệ địa danh lân cận có ngày đối chiếu"
                known = _INDEX.get().get("nearby", {}).get(entity, set())
                in_snapshot = bool(known)
                delivered = any(row.get("entity_id") == entity and row.get("claim_key") == topic
                                and (row.get("related_entity_id"), row.get("as_of")) in known
                                for row in rows)
            else:
                in_snapshot = topic in index.get(entity, ())
                delivered = in_snapshot and (entity, topic) in links
            prompt = f"Có chứng cứ đã duyệt về {label.lower()} của {name} trong lời đáp không?"
            probes.append({"topic": topic, "question_sha256": sha256(prompt.encode()).hexdigest(),
                           "scope_key": scope_key(entity, topic, scope),
                           "in_snapshot": in_snapshot, "delivered": delivered,
                           **({"scope": scope} if scope else {})})
    return dict(info, availability="OBSERVED", pairs_expected=len(probes),
                pairs_present=sum(p["in_snapshot"] for p in probes),
                pairs_shown=sum(p["delivered"] for p in probes), probes=probes)


def _hybrid_leads(query, instant, *, topics=()):
    """Private review pointers only; do not change scope probes or verdicts."""
    from qa.frozen_answer_scope import review_claims, stopped_review_enabled
    from qa.hybrid_review_search import ReviewIndex
    from knowledge_recognition import recognize

    cache = _INDEX.get()
    if cache is None or not stopped_review_enabled():
        return None
    base = {"method": "BM25_PRIMARY_RRF_SHADOW", "review_only": True,
            "score_effect": False, "publication_authorized": False,
            "execution_authorized": False, "count": 0, "candidates": [],
            "shadow_candidates": [], "contextual_candidates": [],
            "contextual_method": "EXACT_SUBJECT_TOPIC_CONCEPTUAL_RRF_SHADOW"}
    if cache.get("hybrid_instant") != instant:
        try:
            index = ReviewIndex(review_claims().values(), now=instant)
        except (ValueError, TypeError, RuntimeError):
            index = None
        cache.update(hybrid_instant=instant, hybrid_index=index)
    index = cache.get("hybrid_index")
    if index is None:
        return dict(base, availability="HELD_INVENTORY")
    if not isinstance(query, str) or len(query) > 1500:
        return dict(base, availability="HELD_QUERY")
    recognition = recognize(query)
    entities = recognition.get("entities", [])
    resolved = (len(entities) == 1 and not recognition.get("ambiguities")
                and not recognition.get("unresolved_specific")
                and entities[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION")
    subject = entities[0]["entity_id"] if resolved else None
    def pointers(leads):
        candidates = []
        for rank, lead in enumerate(leads, 1):
            candidates.append({
                "rank": rank,
                "topic": lead.topic_id,
                "scope_key": scope_key(lead.entity_id, lead.topic_id, None),
                "claim_revision_key": sha256(json.dumps([lead.knowledge_id, lead.revision],
                    ensure_ascii=False, separators=(",", ":")).encode()).hexdigest(),
                "identity_scope": ("UNRESOLVED" if subject is None else
                                   "SAME_ID" if lead.entity_id == subject else "OTHER_ID_REVIEW"),
            })
        return candidates
    # On the current replay BM25 is stronger at rank one; keep RRF as a
    # comparison, not a promoted decision. Both are non-authoritative leads.
    candidates = pointers(index.search(query, limit=5, method="bm25"))
    shadow = pointers(index.search(query, limit=5, method="hybrid"))
    from knowledge_claims import explicit_topic_id
    facets = {topic for topic in topics if explicit_topic_id(topic)}
    # Do not infer a scope from rank, or silently fall back to another ID.
    contextual = (pointers(index.search(query, limit=5, entity_ids={subject},
                                       topic_ids=facets, method="conceptual"))
                  if subject is not None and facets and not recognition.get("unresolved_geographic_mentions") else [])
    return dict(base, availability="REVIEW_ONLY", count=len(candidates),
                candidates=candidates, shadow_candidates=shadow,
                contextual_candidates=contextual)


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
    result = dict(info, stage=stage)
    if stage in {"CANDIDATE_NOT_SHOWN", "NO_CANDIDATE", "MISSING_CONTEXT",
                 "DETAIL_GAP", "ANSWER_REVIEW"}:
        leads = _hybrid_leads(query, instant, topics=info.get("requested_topics") or audit["topics"])
        if leads is not None:
            result["review_leads"] = leads
    return result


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


def repair_worklist(checks):
    """Group failed *observations*, not claims or semantic passes, by exact probe scope.

    Only use observed inventory records. With contradictory observations, defer the
    scope instead of creating conflicting research and retrieval tasks. This report
    is for human triage, not an authorized acquisition queue.
    """
    from knowledge_claims import explicit_topic_id

    evidence = defaultdict(set)
    todo = defaultdict(set)
    alternatives = set()
    for n, check in enumerate(checks, 1):
        d = (check.get("independent_audit") or {}).get("retrieval", {})
        if d.get("availability") != "OBSERVED":
            continue
        for p in d.get("probes", []):
            k, topic, scope = p.get("scope_key"), p.get("topic"), p.get("scope")
            present, delivered = p.get("in_snapshot"), p.get("delivered")
            if (not isinstance(k, str) or not re.fullmatch(r"[0-9a-f]{64}", k)
                    or not explicit_topic_id(topic) or scope not in (None, "NEARBY_POI_RELATION")
                    or (scope and topic != "topic:01") or type(present) is not bool
                    or type(delivered) is not bool or (delivered and not present)):
                continue
            evidence[k].add((topic, scope, present))
            if (topic == "topic:27" and check.get("ok") is False
                    and d.get("alternative_scope_hint") == "ARCHITECTURE_OR_LANDSCAPE_REVIEW"):
                # The independent topic scanner can identify architecture even
                # in an either/or request. Do not turn that into compulsory
                # architecture work: specialist review may choose landscape.
                alternatives.add(n)
                continue
            if (check.get("ok") is False and not delivered
                    and d.get("stage") in ("NO_CANDIDATE", "CANDIDATE_NOT_SHOWN")):
                todo[k].add(n)
    conflicts = {k for k, observations in evidence.items() if len(observations) != 1}
    groups = []
    for k, rows in todo.items():
        if k in conflicts:
            continue
        (topic, scope, present), = evidence[k]
        groups.append({"scope_key": k, "topic": topic, **({"scope": scope} if scope else {}),
                       "lane": "RETRIEVAL_REVIEW" if present else "RESEARCH_SCOPE",
                       "case_rows": sorted(rows), "case_count": len(rows)})
    groups.sort(key=lambda g: (-g["case_count"], g["lane"], g["scope_key"]))
    return {"group_count": len(groups), "observed_scope_count": len(evidence),
            "conflicting_scope_count": len(conflicts),
            "alternative_review_rows": sorted(alternatives),
            "observed_case_scope_links": sum(g["case_count"] for g in groups),
            "covered_failed_rows": len({n for g in groups for n in g["case_rows"]}),
            "groups": groups, "score_effect": False,
            "publication_authorized": False, "execution_authorized": False}



def ranked_review_worklist(checks):
    """Prioritize repeated unresolved questions using review pointers only.

    This is active-review scheduling, not automatic learning or a research
    authorization. An apparent same ID/topic is still only a review lead.
    """
    from knowledge_claims import explicit_topic_id

    lanes = ("SAME_SCOPE_EVIDENCE_REVIEW", "SUBJECT_ONLY_REVIEW", "IDENTITY_REVIEW")
    allowed_stages = {"NO_CANDIDATE", "CANDIDATE_NOT_SHOWN", "MISSING_CONTEXT",
                      "DETAIL_GAP", "ANSWER_REVIEW"}
    groups = {}
    for number, check in enumerate(checks, 1):
        if not isinstance(check, dict) or check.get("ok") is not False:
            continue
        audit = check.get("independent_audit")
        d = audit.get("retrieval") if isinstance(audit, dict) else None
        if not isinstance(d, dict) or d.get("stage") not in allowed_stages:
            continue
        leads = d.get("review_leads")
        if (not isinstance(leads, dict) or leads.get("availability") != "REVIEW_ONLY"
                or leads.get("method") != "BM25_PRIMARY_RRF_SHADOW"
                or leads.get("review_only") is not True
                or any(leads.get(k) is not False for k in ("score_effect", "publication_authorized", "execution_authorized"))):
            continue
        candidates = leads.get("candidates")
        requested = d.get("requested_topics")
        if (not isinstance(candidates, list) or not 1 <= len(candidates) <= 5
                or leads.get("count") != len(candidates) or not isinstance(requested, list)):
            continue
        topics = {t for t in requested if explicit_topic_id(t)}
        choices = []
        for item in candidates:
            if not isinstance(item, dict):
                continue
            rank, topic = item.get("rank"), item.get("topic")
            scope, revision = item.get("scope_key"), item.get("claim_revision_key")
            relation = item.get("identity_scope")
            if (type(rank) is not int or not 1 <= rank <= 5 or not explicit_topic_id(topic)
                    or not all(isinstance(k, str) and re.fullmatch("[0-9a-f]{64}", k)
                               for k in (scope, revision))
                    or relation not in {"SAME_ID", "OTHER_ID_REVIEW", "UNRESOLVED"}):
                continue
            priority = 0 if relation == "SAME_ID" and topic in topics else 1 if relation == "SAME_ID" else 2
            choices.append((priority, rank, scope, revision, topic))
        if not choices:
            continue
        priority, rank, scope, revision, topic = min(choices)
        key = (priority, scope, revision, topic)
        entry = groups.setdefault(key, {"lane": lanes[priority], "scope_key": scope,
            "claim_revision_key": revision, "topic": topic, "case_rows": []})
        entry["case_rows"].append(number)
    ordered = list(groups.values())
    for group in ordered:
        group["case_count"] = len(group["case_rows"])
    ordered.sort(key=lambda g: (lanes.index(g["lane"]), -g["case_count"],
                                g["scope_key"], g["claim_revision_key"], g["topic"]))
    return {"group_count": len(ordered),
            "covered_failed_rows": sum(g["case_count"] for g in ordered),
            "lane_counts": {lane: sum(g["case_count"] for g in ordered if g["lane"] == lane) for lane in lanes},
            "groups": ordered, "score_effect": False, "publication_authorized": False,
            "execution_authorized": False}
