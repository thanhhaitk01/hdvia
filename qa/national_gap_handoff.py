"""Review-only handoff from the fixed, balanced national diagnostic.
No source acquisition, external calls, publication or queue execution.
"""
from __future__ import annotations
import hashlib, json
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qa.knowledge_coverage_diagnostic import FACETS
from province_data import PROVINCES_CURRENT
from research_brain import ResearchBrain
from source_registry import free_reference_access

# Exact scope of the four fixed diagnostic prompts, not inference about
# arbitrary user queries. Each subtopic needs its own evidence.
TOPICS = {
    'GEOGRAPHY': ('topic:01',),
    'HISTORY': ('topic:09', 'topic:12'),
    'CULTURE': ('topic:18', 'topic:25'),
    'FOOD': ('topic:26', 'topic:26/serving'),
}

def rotating_review_requests(report):
    """Validate the actual sample against the existing national inventory."""
    from qa.knowledge_coverage_diagnostic import rotation_sample, capability_profile
    from qa.national_research_scope import build_scope
    from province_data import PROVINCE_CATALOG_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    from self_qa_loop import evidence_layer
    profile = report.get("primary_capability_profile")
    rows = report.get("rotating_assessment_rows")
    if profile is None and rows is None:
        return [], []
    if (not isinstance(profile, dict) or not isinstance(rows, list)
            or report.get("publication_authorized") is not False
            or profile.get("publication_authorized") is not False
            or profile.get("release_authorized") is not False):
        raise ValueError("Invalid capability profile")
    scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(),
                        target=report.get("target_sha"))
    expected = rotation_sample(scope, profile.get("cycle"))
    if len(rows) != len(expected):
        raise ValueError("Incomplete rotating assessment")
    requests, reviews = [], []
    for row, item in zip(rows, expected):
        if (any(row.get(k) != item[k] for k in
                ("scope_id", "province_code", "entity_id", "topic_id", "domain"))
                or row.get("province") != item["subject"]
                or row.get("query") != item["question"]
                or row.get("publication_authorized") is not False
                or row.get("independent_truth_verified") is not False
                or not isinstance(row.get("failures"), list)
                or any(type(row.get(k)) is not bool for k in
                       ("identity_match", "intent_match", "answer_contract_pass",
                        "exact_scope_traceable"))
                or row["answer_contract_pass"] != (not row["failures"])
                or (row["exact_scope_traceable"] and not
                    (row["identity_match"] and row["answer_contract_pass"]))):
            raise ValueError("Rotating assessment scope mismatch")
        if row["exact_scope_traceable"]:
            continue
        layer = evidence_layer(row["query"], row["domain"])
        state = ("HOLD_IDENTITY_OR_ROUTING_REVIEW" if not
                 (row["identity_match"] and row["intent_match"]) else
                 "HOLD_LIVE_PROVIDER_ACCEPTANCE" if layer == "DYNAMIC_OR_OPERATIONAL" else
                 "HOLD_IMAGE_IDENTITY_VERIFICATION" if layer == "MEDIA_REVIEW" else
                 "STABLE_RESEARCH_REVIEW")
        reviews.append({"scope_id": item["scope_id"], "state": state,
                        "publication_authorized": False,
                        "execution_authorized": False})
        if state != "STABLE_RESEARCH_REVIEW":
            continue
        requests.append({"question_id": item["scope_id"], "entity_id": item["entity_id"],
                         "entity": item["subject"], "national_scope_id": item["scope_id"],
                         "entity_type": "PROVINCE", "domain": item["domain"],
                         "topic_id": item["topic_id"], "question": item["question"],
                         "required_claim_scopes": [{"entity_id": item["entity_id"],
                                                     "topic_id": item["topic_id"]}],
                         "status": "OPEN", "review_only": True,
                         "execution_authorized": False, "source_read_authorized": False,
                         "publication_policy": "REVIEW_REQUIRED",
                         "curator_approved_for_publication": False})
    if profile != capability_profile(rows, scope["scope_cells"], profile["cycle"]):
        raise ValueError("Capability summary mismatch")
    return requests, reviews


def diagnostic_requests(report):
    """Reconcile both diagnostics before any task is passed to the planner."""
    provinces = {str(p['code']): p['name'] for p in PROVINCES_CURRENT}
    expected = {(code, domain) for code in provinces for domain in FACETS}
    seen = set(); questions = []
    for row in report['rows']:
        key = (row['province_code'], row['domain'])
        if (key not in expected or key in seen or row['province'] != provinces[key[0]]
                or row['query'] != FACETS[key[1]].format(name=provinces[key[0]])
                or type(row['contract_pass']) is not bool
                or not isinstance(row.get('failures'), list)
                or row['contract_pass'] != (not row['failures'])):
            raise ValueError('Invalid or duplicate diagnostic scope')
        seen.add(key)
        if row['contract_pass']:
            continue
        eid = 'adm:' + key[0]
        # Use the actual consumer's missing facet list only when every entry
        # belongs to this exact administrative entity and the fixed prompt.
        # A lexical alias, destination ID, or absent trace is not evidence of
        # equivalent scope; conservatively retain the complete review plan.
        allowed_topics = TOPICS[key[1]]
        feedback = row.get('quality_feedback')
        missing = feedback.get('missing_scopes') if isinstance(feedback, dict) else None
        exact = (isinstance(missing, list) and bool(missing)
                 and feedback.get('publication_authorized') is False
                 and all(isinstance(m, dict) and m.get('entity_id') == eid
                         and m.get('topic_id') in allowed_topics
                         and m.get('state') != 'TRACEABLE' for m in missing))
        topics = sorted({m['topic_id'] for m in missing}) if exact else allowed_topics
        for topic in topics:
            # Match the national inventory's existing entity/facet key.
            scope_key = json.dumps([eid, topic], ensure_ascii=False, separators=(',', ':'))
            scope_id = 'national:' + hashlib.sha256(scope_key.encode()).hexdigest()[:24]
            questions.append({'question_id': f'national:diagnostic:{key[0]}:{topic}',
                'entity_id': eid, 'entity': row['province'],
                'national_scope_id': scope_id,
                'required_claim_scopes': [{'entity_id': eid, 'topic_id': topic}],
                'entity_type': 'PROVINCE', 'domain': key[1], 'topic_id': topic,
                'question': row['query'], 'status': 'OPEN', 'review_only': True,
                'execution_authorized': False, 'source_read_authorized': False,
                'publication_policy': 'REVIEW_REQUIRED', 'curator_approved_for_publication': False})
    if seen != expected or report.get('publication_authorized') is not False:
        raise ValueError('Incomplete or unauthorized report')
    rotating, review_lanes = rotating_review_requests(report)
    # The new rotating assessment is primary. All its unresolved lanes
    # take precedence, including identity/provider/media holds that do not
    # produce research plans. Do not route a held scope through the fixed
    # diagnostic instead. This affects only new proposals, never retained
    # checkpoint revisions, source permissions or published claims.
    reviewed_ids = {r["scope_id"] for r in review_lanes}
    questions = rotating + [q for q in questions if q["national_scope_id"] not in reviewed_ids]
    return questions, rotating, review_lanes


def build_handoff(report):
    questions, rotating, review_lanes = diagnostic_requests(report)
    brain = ResearchBrain(); plans = []
    for start in range(0, len(questions), 50):
        plans.extend(brain.plan(questions[start:start+50], max_tasks=50))
    if len(plans) != len(questions) or len({p['task_id'] for p in plans}) != len(plans):
        raise ValueError('Lost or duplicate research plan')
    for p in plans:
        p.update(status='WAIT_APPROVED_EXECUTOR', review_only=True,
                 execution_authorized=False, source_read_authorized=False,
                 publication_authorized=False, curator_approved_for_publication=False,
                 publication_policy='REVIEW_REQUIRED',
                 free_reference_leads=[s for s in p['sources'] if free_reference_access(s)=='FREE_REFERENCE_CANDIDATE'])
    return {'scope':'held offline diagnostic research plans, not verified facts',
            'report_sha256':hashlib.sha256(json.dumps(report,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            'questions_unresolved':sum(not r['contract_pass'] for r in report['rows']),
            'primary_assessment':'ROTATING_NATIONAL_CAPABILITIES' if report.get('primary_capability_profile') is not None else 'LEGACY_DIAGNOSTIC',
            'rotating_review_lanes':review_lanes,
            'rotating_stable_review_count':len(rotating),
            'task_count':len(plans),'by_domain':dict(Counter(p['domain'] for p in plans)),
            'province_count':len({p['entity_id'] for p in plans}),
            'external_calls':0,'publication_authorized':False,'plans':plans}

def capability_release_evidence(report, handoff, target):
    """Expose the primary assessment in the existing release audit.

    This is an evidence receipt, never a replacement release authorization.
    Reject stale, mismatched or incomplete reports; do not treat a planned
    research task as a verified answer or a successful runtime operation.
    """
    from selfqa_research_queue import require
    require(bool(target) and report.get("target_sha") == target,
            "National assessment target mismatch")
    expected_digest = hashlib.sha256(
        json.dumps(report, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    require(handoff.get("report_sha256") == expected_digest
            and handoff.get("publication_authorized") is False
            and handoff.get("external_calls") == 0
            and handoff.get("primary_assessment") == "ROTATING_NATIONAL_CAPABILITIES",
            "National assessment handoff mismatch")
    questions, requests, lanes = diagnostic_requests(report)
    from research_brain import task_identity
    expected = {q["national_scope_id"]: q for q in questions}
    require(handoff.get("rotating_review_lanes") == lanes
            and handoff.get("rotating_stable_review_count") == len(requests),
            "National assessment review lane mismatch")
    plans = handoff.get("plans")
    require(isinstance(plans, list)
            and handoff.get("task_count") == len(plans)
            and len({p["national_scope_id"] for p in plans}) == len(plans)
            and all(p.get("execution_authorized") is False
                    and p.get("source_read_authorized") is False
                    and p.get("publication_authorized") is False for p in plans)
            and {p["national_scope_id"] for p in plans} == set(expected)
            and all(p.get("review_only") is True
                    and p.get("curator_approved_for_publication") is False
                    and p.get("publication_policy") == "REVIEW_REQUIRED"
                    and p.get("task_id") == task_identity(expected[p["national_scope_id"]])
                    and all(p.get(k) == expected[p["national_scope_id"]][k]
                            for k in ("question_id", "entity_id", "entity", "topic_id",
                                      "domain", "question", "required_claim_scopes"))
                    for p in plans),
            "National assessment plan mismatch")
    return {"state": "OFFLINE_EVIDENCE_AVAILABLE_REVIEW_REQUIRED",
            "target_sha": target, "report_sha256": expected_digest,
            "profile": report["primary_capability_profile"],
            "review_lane_counts": dict(Counter(r["state"] for r in lanes)),
            "held_research_plans": len(plans),
            "legacy_score_role": "REGRESSION_AND_EXISTING_RELEASE_GATE_ONLY",
            "replacement_release_criteria_approved": False,
            "release_authorized": False, "publication_authorized": False}


def rehearse_scheduler_handoff(handoff):
    """Use the real learning scheduler and review consumer in isolated QA.

    Only the rotating stable gap plans are passed to this bounded rehearsal.
    The output is not an execution grant, durable production checkpoint,
    collection receipt, or evidence of new knowledge.
    """
    import os
    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from continuous_learning_worker import run_once, load_candidate_queue
    from autonomous_learning_loop import continuous_task_review_handoff
    from selfqa_feedback_loop import offline
    from selfqa_research_queue import require
    require(handoff.get("publication_authorized") is False
            and handoff.get("external_calls") == 0
            and handoff.get("primary_assessment") == "ROTATING_NATIONAL_CAPABILITIES",
            "Invalid national scheduler rehearsal")
    wanted = {r["scope_id"] for r in handoff["rotating_review_lanes"]
              if r["state"] == "STABLE_RESEARCH_REVIEW"}
    plans = [p for p in handoff["plans"] if p["national_scope_id"] in wanted]
    require(len(plans) == len(wanted) == handoff["rotating_stable_review_count"] <= 34
            and {p["national_scope_id"] for p in plans} == wanted
            and all(p.get("review_only") is True
                    and p.get("execution_authorized") is False
                    and p.get("source_read_authorized") is False
                    and p.get("publication_authorized") is False for p in plans),
            "Unsafe or incomplete scheduler intake")
    if not plans:
        return {"state": "NO_STABLE_ROTATING_GAPS", "staged": 0,
                "reloaded": 0, "external_calls": 0, "publication_authorized": False}
    records = [{**p, "scope_incomplete": True, "coverage": 0.0,
                "data_status": "UNKNOWN"} for p in plans]
    fields = ("national_scope_id", "task_id", "question_id", "entity_id",
              "entity", "domain", "topic_id", "question", "required_claim_scopes")
    expected = {p["national_scope_id"]: {k:p.get(k) for k in fields} for p in plans}
    with TemporaryDirectory(prefix="hdvia-national-scheduler-") as tmp, offline(), patch.dict(
            os.environ, {"HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file",
                         "HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                         "HDVIA_LEARNING_TASK_CAP": "34"}):
        root = Path(tmp)
        for cycle in range(2):
            result = run_once(records, sandbox_root=root, task_cap=len(records))
            require(result["task_count"] == len(records), "Scheduler dropped rotating gaps")
            queue = load_candidate_queue(root/"data/acquisition/continuous_learning_candidates.json")
            consumer = continuous_task_review_handoff(root, preview_limit=34)
            items = queue["items"]
            require(len(items) == len(records)
                    and len({p["task_key"] for p in items}) == len(records)
                    and {p["national_scope_id"]: {k:p.get(k) for k in fields}
                         for p in items} == expected
                    and all(p.get("review_only") is True
                            and p.get("execution_authorized") is False
                            and p.get("source_read_authorized") is False
                            and p.get("publication_authorized") is False for p in items),
                    "Scheduler scope or replay mismatch")
            require(consumer["received"] == len(records)
                    and consumer["incomplete"] == 0
                    and consumer["duplicates"] == 0
                    and consumer["external_calls"] == 0
                    and consumer["execution_authorized"] is False
                    and consumer["publication_authorized"] is False
                    and {p["national_scope_id"]: {k:p.get(k) for k in fields}
                         for p in consumer["task_preview"]} == expected,
                    "Review consumer scope mismatch")
        return {"state": "ISOLATED_HELD_SCHEDULER_REPLAY_CONFIRMED",
                "staged": len(records), "reloaded": len(items),
                "review_consumer_received": consumer["received"],
                "external_calls": 0, "publication_authorized": False}


if __name__ == '__main__':
    from selfqa_feedback_loop import offline
    with offline():
        report = build_handoff(json.loads(Path(sys.argv[1]).read_text()))
        if report["primary_assessment"] == "ROTATING_NATIONAL_CAPABILITIES":
            report["scheduler_rehearsal"] = rehearse_scheduler_handoff(report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
