"""Select local examples without widening a claim's identity or publication scope."""
import os
import re

from knowledge_ledger import LedgerUnavailable
from knowledge_recognition import normalize
from learning_recheck import traceable
from response_structure import editorial_review
from reviewed_overview import _supported
from reviewed_question_support import _LIVE


# Require a specific cultural practice in the actual assertion. A place tag
# on a trade statistic or on an unrelated religious site does not suffice.
_CULTURE = {
    "topic:22": ({"CULTURE"}, r"âm nhạc|diễn xướng|nghệ thuật|điệu múa|dân ca"),
    "topic:25": ({"CULTURE", "PEOPLE"}, r"làng nghề|nghề (?:truyền thống|dệt|điêu khắc|làm)|làng gốm"),
    "topic:20": ({"RELIGION"}, r"làm lễ|nghi lễ|lễ giỗ|dâng hương|vái tạ|tín ngưỡng thờ"),
}
_QUESTIONS = {
    "topic:12": {"HISTORY"}, "topic:18": {"CULTURE"}, "topic:16": {"HERITAGE"},
    "topic:27": {"ARCHITECTURE"}, "topic:17": {"PEOPLE"}, "topic:36": {"TOURISM"},
    "topic:26": {"FOOD"}, **{topic: roles for topic, (roles, _) in _CULTURE.items()},
}


def broad_cuisine(masked):
    """Unqualified culinary overview, including a resolved conversational follow-up."""
    text = re.sub(r"zzsubjectboundaryzz(?: zzsubjectboundaryzz)*", "@", normalize(masked, fold=True))
    return bool(re.fullmatch(
        r"(?:(?:xin |hay )?(?:cho (?:toi|minh|em) (?:biet|hoi)|ke cho (?:toi|minh|em)|"
        r"gioi thieu|tim hieu)(?: them)?(?: ve)? |con )?"
        r"am thuc(?: thi sao)? (?:o |tai |cua |ve )?@(?: thi sao| co gi dac sac| co gi noi bat)?", text))


def _enabled():
    return os.getenv("HDVIA_AUTOMATION_STOP") == "0" and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1"


def enrich_cuisine(plan, original, index, synthesize_facets, taxonomy):
    """Add a reviewed regional pair only after the menu itself has been verified."""
    entity = plan["jobs"][0]["entity"]
    if (not _enabled() or original.get("data_status") != "VERIFIED" or original.get("answer_scope_gaps")
            or plan.get("action") != "LOOKUP" or plan.get("topics") != ["topic:26"]):
        return original
    try:
        topics = ["topic:26/origin", "topic:26/serving"]
        reviewed = []
        for topic in topics:
            rows = index.get((entity["entity_id"], topic), ())
            if len(rows) != 1:
                return original
            row = rows[0]
            value = row.get("value")
            if (row.get("entity") != entity["name"] or row.get("domain") != "FOOD"
                    or row.get("entity_id") != entity["entity_id"] or row.get("topic_id") != topic
                    or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                    or row.get("publication_authorized") is not True or row.get("answer_scope")
                    or row.get("related_entity_id") or row.get("food_annotation")
                    or row.get("verification_method") != "MANUAL_AUTHORITATIVE_SOURCE_REVIEW"
                    or row.get("evidence_grade") != "AUTHORITATIVE_SOURCE_SCOPED"
                    or not isinstance(value, str) or not 0 < len(value) <= 1200
                    or _LIVE.search(normalize(value, fold=True)) or not _supported(row)):
                return original
            reviewed.append(row)
        jobs = [{"entity": entity, "facet": topic, "label": taxonomy[topic][1], "strict": True}
                for topic in topics]
        context = synthesize_facets({**plan, "jobs": jobs, "topics": topics}, index, allow_catalog=False)
        facts = context["knowledge_evidence"]
        if (not _enabled() or len(facts) != 2 or not all(traceable(context, r) for r in reviewed)
                or len({ev["fact"] for ev in facts}) != 2
                or any(r["value"] in original["answer"] for r in reviewed)):
            return original
        answer = "\n\n".join([original["answer"], *(ev["fact"] for ev in facts)])
        details = original["cognition"]
        evidence = [*original["knowledge_evidence"], *facts]
        return {**original, "answer": answer, "knowledge_evidence": evidence,
                "sources": list(dict.fromkeys([*original["sources"], *context["sources"]])),
                "cognition": {**details, "additional_context_topics": topics,
                              "response_editorial": editorial_review(answer.splitlines(), plan),
                              "synthesis": {**details["synthesis"], "facts": len(evidence)}}}
    except (AttributeError, LookupError, TypeError, ValueError, LedgerUnavailable, OSError):
        return original


def _candidate(rows, entity, topic, *, faq):
    if len(rows) != 1:
        return None
    row = rows[0]
    value = row.get("value")
    if (row.get("entity_id") != entity["entity_id"] or row.get("entity") != entity["name"]
            or row.get("topic_id") != topic or row.get("domain") not in _QUESTIONS[topic]
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or row.get("publication_authorized") is not True or row.get("related_entity_id")
            or row.get("answer_scope") or row.get("valid_to") or row.get("food_annotation")
            or not isinstance(value, str) or not 0 < len(value) <= 600
            or re.search(r"[?!？\r\n]", value)
            or not re.search(r"(?<!\w)" + re.escape(entity["name"]) + r"(?!\w)", value, re.I)
            or _LIVE.search(normalize(value, fold=True)) or not _supported(row)):
        return None
    if faq:
        title = row.get("question")
        if (not isinstance(title, str) or not re.fullmatch(r"[^?\r\n<>]{6,150}\?", title)
                or _LIVE.search(normalize(title, fold=True))
                or re.search(r"\b(?:thường hỏi|thường gặp|tần suất|hiện nay|dự kiến)\b",
                             title + " " + value, re.I)):
            return None
    elif not re.search(r"\b(?:" + _CULTURE[topic][1] + r")\b", value, re.I):
        return None
    return row


def supplement_lookup(plan, original, index, synthesize_facets, taxonomy):
    """Preserve a missing frequency observation separately from sample Q&A.

    A general request for a local cultural example can be answered by an
    actual local craft, traditional art or practice. Keep those source topics
    in the trace. Never assign a custom, belief or profession to a new place.
    """
    anchor, = plan["jobs"]
    entity = anchor["entity"]
    faq = anchor.get("guide_faq")
    if (not _enabled()
            or plan.get("action") != "LOOKUP" or plan.get("scope_mode") != "SHARED"
            or plan.get("year") or plan.get("time_unresolved") or plan.get("excluded_topics")
            or plan.get("causal_scope_gap") or plan.get("response_focus_gap")
            or anchor.get("hold") or not entity.get("is_geographic")
            or original.get("knowledge_evidence") or original.get("data_status") != "UNKNOWN"
            or index.get((entity["entity_id"], anchor["facet"]))):
        return original
    try:
        selected = []
        for topic in _QUESTIONS if faq else _CULTURE:
            rows = index.get((entity["entity_id"], topic), ())
            row = _candidate(rows, entity, topic, faq=faq)
            if row and all(row["value"] != r["value"] for r in selected):
                selected.append(row)
            if len(selected) == (3 if faq else 2):
                break
        if not selected:
            return original
        topics = [row["topic_id"] for row in selected]
        jobs = [{"entity": entity, "facet": topic, "label": taxonomy[topic][1], "strict": True}
                for topic in topics]
        candidate = synthesize_facets({**plan, "jobs": jobs, "topics": topics}, index, allow_catalog=False)
        evidence = candidate["knowledge_evidence"]
        if (len(evidence) != len(selected) or not all(traceable(candidate, r) for r in selected)
                or not _enabled()):
            return original
        if not faq:
            candidate["cognition"]["requested_example_topic"] = anchor["facet"]
            return candidate
        # Only the approved question paired with its original answer is
        # displayed. These examples carry no claim of visitor frequency.
        paragraphs = [f"Gợi ý hỏi đáp khi giới thiệu {entity['name']}"]
        paragraphs.extend(row["question"] + "\n" + ev["fact"]
                          for row, ev in zip(selected, evidence, strict=True))
        paragraphs.append("Chưa có dữ liệu xác nhận tần suất khách hỏi hiện nay.")
        answer = "\n\n".join(paragraphs)
        details = original["cognition"]
        return {**original, "answer": answer, "data_status": "PARTIAL", "scope_incomplete": True,
                "knowledge_evidence": evidence, "sources": candidate["sources"],
                "cognition": {**details, "additional_context_topics": topics,
                              "response_editorial": editorial_review(answer.splitlines(), plan),
                              "synthesis": {**details["synthesis"], "facts": len(evidence)}}}
    except (AttributeError, LookupError, TypeError, ValueError, LedgerUnavailable, OSError):
        return original
