"""Classify Self-QA failures and review retained sources without opening providers."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from knowledge_gap_engine import KnowledgeGapEngine
from learning_priority_engine import LearningPriorityEngine
from research_brain import ResearchBrain

SUBJECTS = {"Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt",
            "Thành phố Hồ Chí Minh", "Quảng Ngãi"}
STABLE_DOMAINS = {"HISTORY", "CULTURE", "FOOD", "FESTIVAL", "RELIGION", "ARCHITECTURE",
                  "TOURISM", "DESTINATION", "PEOPLE", "NATURE", "GUIDE"}
TOPICS = {"HISTORY": {"topic:09", "topic:12"}, "CULTURE": {"topic:18"},
          "FOOD": {"topic:26", "topic:26/origin", "topic:26/serving"}, "FESTIVAL": {"topic:19"},
          "TOURISM": {"topic:03", "topic:36", "topic:40"}}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def build_handoff(raw, *, event_sha, checkout_sha, target_sha):
    from self_qa_loop import evidence_layer
    from qa.score_policy import RUBRIC_VERSION

    report = json.loads(raw)
    require(report.get("review_version") == RUBRIC_VERSION, "Unrecognized Self-QA scoring version")
    failures, passed = report["failures"], report["passed"]
    require(report["target_sha"] == target_sha == checkout_sha, "Self-QA target/checkout mismatch")
    require(report["questions_evaluated"] == 300 and type(passed) is int and
            len(failures) == report["failed"] == 300 - passed and 0 <= passed <= 300,
            "Self-QA report must account for 300 questions")
    require(set(report["entities"]) == SUBJECTS, "Unexpected Self-QA entities")

    engine = KnowledgeGapEngine()
    cases, questions, seen = [], [], set()
    for row in failures:
        subject, domain, question = row["entity_name"], row["expected_domain"], row["query"]
        layer = row["evidence_layer"]
        require(subject in SUBJECTS and row["ok"] is False and 0 < len(question) <= 1500
                and layer == evidence_layer(question, domain), "Invalid Self-QA failure")
        case_id = digest(json.dumps([subject, domain, question], ensure_ascii=False).encode())
        require(case_id not in seen, "Duplicate Self-QA failure")
        seen.add(case_id)
        case = {"case_id": case_id, "subject": subject, "domain": domain,
                "layer": layer, "failures": row["failures"]}
        # The QA row does not have source or confidence metadata.
        if layer == "STABLE_KNOWLEDGE" and domain in STABLE_DOMAINS and "knowledge_gap_declared" in row["failures"]:
            gap, = engine.detect(question, answer=row["answer"], place=subject, domain=domain,
                                 coverage=0.0, sources=["QA_PROVENANCE_NOT_CAPTURED"])["gaps"]
            case.update(lane="STABLE_RESEARCH_REVIEW", gap_id=gap["id"])
            request = {"question_id": "selfqa:" + case_id, "question": question,
                       "entity": subject, "domain": domain, "gap_severity": gap["severity"]}
            # Old sealed reports have no scope feedback. For new real answers,
            # carry the exact missing facets; a broad question is not a claim.
            feedback = row.get("quality_feedback") or {}
            scopes = feedback.get("missing_scopes") or []
            if scopes:
                from knowledge_claims import explicit_topic_id
                from knowledge_recognition import recognize
                rec = recognize(question)
                entities = rec.get("entities", [])
                if len(entities) == 1 and not rec.get("ambiguities") and not rec.get("unresolved_specific") and entities[0].get("name") == subject:
                    eid = entities[0].get("entity_id")
                    topics = sorted({scope.get("topic_id") for scope in scopes if isinstance(scope,dict) and scope.get("entity_id") == eid and explicit_topic_id(scope.get("topic_id"))})
                    if topics:
                        request["entity_id"] = eid
                        request["required_claim_scopes"] = [{"entity_id":eid,"topic_id":topic} for topic in topics]
                        if len(topics) == 1:
                            request["topic_id"] = topics[0]
            questions.append(request)
        elif layer == "DYNAMIC_OR_OPERATIONAL":
            case["lane"] = "HOLD_LIVE_PROVIDER_ACCEPTANCE"
        elif layer == "MEDIA_REVIEW":
            case["lane"] = "HOLD_IMAGE_IDENTITY_VERIFICATION"
        else:
            case["lane"] = "QA_ROUTING_OR_ANSWER_REVIEW"
        cases.append(case)

    weights = {q["question_id"]: q["gap_severity"] for q in questions}
    plans = ResearchBrain().plan(questions, max_tasks=300)
    for plan in plans:
        # Timestamps are provenance of the report, not part of task identity.
        del plan["created_at"]
        plan.update(gap_severity=weights[plan["question_id"]], execution_status="WAIT_APPROVED_EXECUTOR")
    return {
        "policy": "SELF_QA_EXISTING_ENGINE_HANDOFF_V2", "event_sha": event_sha,
        "checkout_sha": checkout_sha, "target_sha": target_sha, "report_sha256": digest(raw),
        "evaluated": 300, "passed": passed, "failed": report["failed"],
        "lanes": dict(Counter(case["lane"] for case in cases)), "failure_types": report["failure_types"],
        "evidence_layers": report["evidence_layers"], "cases": cases,
        "research_plans": LearningPriorityEngine().rank(plans),
        "external_calls": 0, "published": 0, "formal_acceptance": "LOCKED",
    }


def retained_review(task):
    from conversation_engine import _published_source_urls
    from knowledge_claims import claim_source_urls
    from knowledge_layer import exact_place_claims, load_typed_claims
    from knowledge_recognition import recognize

    subject, domain = task["entity"], task["domain"]
    recognized = recognize(task["question"])
    entities = recognized.get("entities", [])
    if (len(entities) != 1 or entities[0].get("name") != subject or not entities[0].get("is_geographic")
            or recognized.get("ambiguities") or recognized.get("unresolved_specific")
            or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return "HOLD_IDENTITY_REVIEW", []
    entity_id = entities[0]["entity_id"]
    if task.get("entity_id") not in (None, entity_id):
        return "HOLD_IDENTITY_REVIEW", []
    # A precise gap must retain its facet identity through offline reference
    # review. Broad legacy references are discovery leads, not scope matches.
    scoped = task.get("required_claim_scopes") is not None
    topics = TOPICS.get(domain, set())
    if scoped:
        from research_brain import requested_claim_scopes
        try:
            scopes = requested_claim_scopes(task)
        except ValueError:
            return "HOLD_IDENTITY_REVIEW", []
        if not scopes:
            return "HOLD_IDENTITY_REVIEW", []
        topics = {scope["topic_id"] for scope in scopes}
        if task.get("topic_id") is not None and task["topic_id"] not in topics:
            return "HOLD_IDENTITY_REVIEW", []
    pointers = []
    for claim in ([] if scoped else exact_place_claims([subject])):
        if (claim.get("entity_id") not in (None, entity_id)
                or claim.get("source_type") not in {"curated_official_reference", "curated_publisher_reference"}
                or claim.get("status") != "VERIFIED" or claim.get("valid_to")):
            continue
        urls = _published_source_urls(claim)
        claim_domain, scope = claim.get("domain"), claim.get("claim_scope")
        if urls and (claim_domain == domain or (domain == "TOURISM" and scope == "SEASONAL_TRAVEL_SAFETY")
                     or (domain == "GUIDE" and claim_domain in {"HISTORY", "CULTURE", "TOURISM"})):
            pointers.append({"claim_id": claim["id"], "domain": claim_domain, "scope": scope, "source_urls": urls})
    for claim in load_typed_claims():
        if claim.get("entity_id") == entity_id and claim.get("topic_id") in topics:
            urls = claim_source_urls(claim)
            if urls:
                pointers.append({"claim_id": claim["knowledge_id"], "topic_id": claim["topic_id"], "source_urls": urls})
    if not scoped:
        return ("REVIEW_RETAINED_SCOPE" if pointers else "MISSING_SCOPED_SOURCE"), pointers

    # Legacy publisher-reviewed records can still be valuable discovery
    # leads, but never substitute for an exact typed claim. Map only narrow,
    # explicit domain hints; never infer customs or craft from broad culture.
    exact_topics = {p["topic_id"] for p in pointers}
    hint_topics = {"CULTURE": "topic:18", "RELIGION": "topic:20",
                   "ARCHITECTURE": "topic:27"}
    leads = []
    if (topics - exact_topics).intersection(hint_topics.values()):
        for claim in exact_place_claims([subject], entity_ids=[entity_id]):
            hint = hint_topics.get(claim.get("domain"))
            if (hint not in topics - exact_topics
                    or claim.get("destination") != subject
                    or claim.get("entity_id") not in (None, entity_id)
                    or claim.get("status") != "VERIFIED" or claim.get("valid_to")
                    or claim.get("source_type") != "curated_official_reference"
                    or claim.get("verification_scope") != "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY"
                    or not claim.get("id") or claim.get("catalog")):
                continue
            urls = _published_source_urls(claim)
            if urls:
                leads.append({"legacy_reference_id": claim["id"], "topic_hint": hint,
                              "entity_id": entity_id, "source_urls": urls,
                              "scope_status": "HOLD_EXACT_ENTITY_AND_FACET_REVIEW",
                              "source_read_authorized": False,
                              "publication_authorized": False,
                              "verified": False})
    return ("REVIEW_RETAINED_SCOPE" if pointers else
            "REVIEW_LEGACY_SOURCE_LEADS" if leads else "MISSING_SCOPED_SOURCE"), pointers + leads


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    for name in ("event-sha", "checkout-sha", "target-sha"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    handoff = build_handoff(args.report.read_bytes(), event_sha=args.event_sha,
                            checkout_sha=args.checkout_sha, target_sha=args.target_sha)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(json_bytes(handoff))
    print("SELF_QA_HANDOFF", {**handoff["lanes"], "passed": handoff["passed"], "evaluated": handoff["evaluated"]})
