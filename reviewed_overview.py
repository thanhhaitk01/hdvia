"""Add at most two reviewed local facts without fulfilling any missing topic."""
import os

from knowledge_claims import LedgerFormatError, has_public_evidence, validate_ledger_record
from reviewed_question_support import consistent_citations
from knowledge_ledger import LedgerUnavailable
from learning_recheck import traceable
from response_structure import editorial_review


# Only stable background. Each topic retains its own label and original scope.
_CONTEXT = {"topic:01": "GEOGRAPHY", "topic:16": "HERITAGE", "topic:12": "HISTORY",
            "topic:25": "CULTURE", "topic:22": "CULTURE", "topic:17": "PEOPLE",
            "topic:20": "RELIGION", "topic:15": "PEOPLE",
            "topic:16/inscription": "HERITAGE_INSCRIPTION"}


def enrich_overview(plan, result, index, synthesize_facets, taxonomy):
    """Use the same snapshot and native selection, with catalog fallback disabled.

    The base result already includes a confirmed overview. Optional context
    never changes its coverage, gaps, requested scope or completeness.
    """
    try:
        return _enrich(plan, result, index, synthesize_facets, taxonomy)
    except (AttributeError, TypeError, ValueError, LookupError, LedgerUnavailable, OSError):
        # Missing or malformed optional material must not lose the original answer.
        return result


def _supported(row):
    try:
        validate_ledger_record(row)
    except LedgerFormatError:
        # Reject only this optional claim, preserving earlier verified context.
        return False
    if not row.get("knowledge_id") or type(row.get("revision")) is not int or not has_public_evidence(row):
        return False
    return consistent_citations(row)


def _enrich(plan, result, index, synthesize_facets, taxonomy):
    cognition = result.get("cognition") or {}
    synthesis = cognition.get("synthesis") or {}
    if (os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or plan.get("action") != "LOOKUP"
            or not plan.get("rich_overview") or plan.get("scope_mode") != "SHARED"
            or plan.get("year") or plan.get("time_unresolved") or plan.get("excluded_topics")
            or result.get("data_status") != "PARTIAL" or result.get("answer_scope_gaps")
            or cognition.get("complete") is not False or synthesis.get("conflicts") != 0
            or any(c.get("unconfirmed_fact_count") or c.get("reviewed_scope_incomplete")
                   for c in cognition.get("coverage", ()))):
        return result

    jobs = plan["jobs"]
    entity = jobs[0]["entity"]
    eid, name = entity["entity_id"], entity["name"]
    evidence = result["knowledge_evidence"]
    if (not entity.get("is_geographic") or any(j["entity"] != entity for j in jobs)
            or not any(e["claim_key"] == "overview" for e in evidence)
            or any(e["status"] != "VERIFIED" or e["entity_id"] != eid for e in evidence)):
        return result

    # Insert before the existing gap disclosure. Preserve it verbatim.
    body, sep, gaps = result["answer"].rpartition("\n\n")
    if not sep or not gaps.startswith(f"Về {name}, chưa đủ thông tin"):
        return result
    additions, paragraphs = [], []
    for topic, domain in _CONTEXT.items():
        rows = index.get((eid, topic), ())
        if topic in plan["topics"] or len(rows) != 1:
            continue
        row = rows[0]
        if (not isinstance(row, dict) or row.get("entity_id") != eid or row.get("entity") != name
                or row.get("topic_id") != topic or row.get("domain") != domain
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or row.get("related_entity_id") or not _supported(row)
                or not isinstance(row.get("value"), str) or not 0 < len(row["value"]) <= 600
                or row["value"].strip() in body or any(row["value"].strip() in p for p in paragraphs)):
            continue
        job = {"entity": entity, "facet": topic, "strict": True}
        if topic == "topic:16/inscription":
            # Reuse native property, WHC source and assertion checks. Never
            # broaden a city overview to a monument indexed under that city.
            if (row.get("heritage_subject") != name
                    or any("unesco" in text.casefold() or "di sản thế giới" in text.casefold()
                           for text in (body, *paragraphs))):
                continue
            job.update(label="Ghi danh UNESCO", history_field="unesco", history_subject=name)
        else:
            job["label"] = taxonomy[topic][1]
        optional = {"action": "LOOKUP", "scope_mode": "SHARED", "duration_minutes": None,
                    "jobs": [job], "topics": [topic]}
        candidate = synthesize_facets(optional, index, allow_catalog=False)
        if not traceable(candidate, row) or len(candidate["knowledge_evidence"]) != 1:
            continue
        fact = candidate["knowledge_evidence"][0]
        if (fact["source"] != "HDVIA Verified Knowledge Warehouse"
                or row["value"] not in fact["fact"] or fact["fact"] not in candidate["answer"]):
            continue
        paragraphs.append(job["label"] + ": " + fact["fact"])
        additions.append(fact)
        if len(additions) == 2:
            break
    if not additions:
        return result
    answer = sep.join([body, *paragraphs, gaps])
    editorial = editorial_review(answer.splitlines(), plan) if plan.get("response_structure") else None
    # Public sources use provider names; claim-specific URLs travel with each evidence item.
    sources = list(dict.fromkeys([*result["sources"], *(e["source"] for e in additions)]))
    return {**result, "answer": answer, "sources": sources, "knowledge_evidence": [*evidence, *additions],
            "cognition": {**cognition, "response_editorial": editorial,
                          "additional_context_topics": [e["claim_key"] for e in additions],
                          "synthesis": {**synthesis, "facts": len(evidence) + len(additions)}}}
