"""Offline continuation through the existing candidate queue using reviewed QA scopes."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from adaptive_research_engine import AdaptiveResearchEngine
from autonomous_learning_loop import research_policy
from cognitive_evidence_bridge import typed_review
from continuous_learning_worker import CAND, run_once
from knowledge_depth_engine import KnowledgeDepthEngine
from memory_brain import MemoryBrain
from question_brain import QuestionBrain, qid
from research_brain import FOLLOWUP_FIELDS, ResearchBrain, task_identity
from selfqa_feedback_loop import offline
from selfqa_research_queue import digest, json_bytes, require

# Public destination labels already in the approved Self-QA inventory.
PUBLIC_ENTITIES = dict(zip(
    ("selfqa-danang", "selfqa-hoian", "selfqa-hue", "selfqa-hanoi", "selfqa-halong",
     "selfqa-dalat", "selfqa-hcm", "selfqa-quangngai"),
    ("Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt", "Thành phố Hồ Chí Minh", "Quảng Ngãi"),
    strict=True,
))
TYPED_SCOPE = {
    ("selfqa-hue", "topic:09"): "HISTORY",
    ("selfqa-hoian", "topic:18"): "CULTURE",
    ("selfqa-hue", "relation"): "ENTITY_DISCOVERY",
}
GAP_REASONS = {"MISSING", "CONFLICT", "PARTIAL_TRACEABLE", "SOURCE_UNCONFIRMED"}


def approved_followups():
    # Match the historical count with synthetic QA parents, not historical completions.
    questions = [QuestionBrain().generate({"entity_id": eid, "name": name}, domains=[domain])[0]
                 for eid, name in PUBLIC_ENTITIES.items() for domain in ("HISTORY", "CULTURE", "FOOD")][:23]
    brain = ResearchBrain()
    parents = brain.plan(questions)
    prompts = [followup for parent in parents
               for followup in AdaptiveResearchEngine().followups(parent, {"status": "UNVERIFIED"})]
    return brain.plan(prompts, max_tasks=len(prompts))


def legacy_scope(plan):
    # Recompute the old task key for approved scope matching only.
    fields = ("entity_id", "entity", "domain", "question", "status")
    legacy = {**{key: plan[key] for key in fields}, "question_id": None}
    return {**legacy, "task_id": task_identity(legacy)}


def followups_from_memory(root, memory):
    """Reconstruct safe observations only from checked QA task IDs in persisted memory."""
    require(memory.path == root / "data/warehouse/autonomous_learning_memory.json",
            "QA replay requires isolated memory")
    saved = json.loads(memory.path.read_bytes())["tasks"]
    fields = ("task_id", "question_id", "entity_id", "entity", "domain", "question", "status", *FOLLOWUP_FIELDS)
    records = {}
    for expected in approved_followups():
        linked = {key: expected.get(key) for key in fields}
        legacy = legacy_scope(expected)
        for scope, status in ((linked, "REVIEW_REQUIRED"), (legacy, "HOLD_MISSING_PROVENANCE")):
            task_id = scope["task_id"]
            task = saved.get(task_id, {})
            if status == "HOLD_MISSING_PROVENANCE" and any(task.get(key) for key in FOLLOWUP_FIELDS):
                continue
            if all(task.get(key) == value for key, value in scope.items()):
                records[task_id] = {
                    **scope, "candidate_status": status,
                    "provenance": {"fixture": "QA_PUBLIC_ADAPTIVE", "memory_task_id": task_id,
                                   "scope_sha256": digest(json_bytes(scope))},
                }
    return list(records.values())


def typed_records(result):
    """Bridge typed review from the approved fixture scopes, never from live requests."""
    review = typed_review(result)
    questions = []
    seen = set()
    for gap in review["learning_candidates"]:
        eid, topic = gap["entity_id"], gap["topic_id"]
        domain = TYPED_SCOPE.get((eid, topic))
        if domain is None or gap["reason"] not in GAP_REASONS or (eid, topic) in seen:
            continue
        seen.add((eid, topic))
        entity = {"entity_id": eid, "name": PUBLIC_ENTITIES[eid]}
        if domain == "ENTITY_DISCOVERY":
            # This QA scope approves only Huế ↔ Hội An, irrespective of input text.
            other = "selfqa-hoian"
            coverage = result["cognition"]["coverage"]
            if not any(row.get("entity_id") == eid and row.get("topic_id") == topic
                       and row.get("related_entity_id") == other for row in coverage if isinstance(row, dict)):
                continue
            question = KnowledgeDepthEngine().related_entity_questions(entity)[0]
            question["question"] += f" Đối chiếu với {PUBLIC_ENTITIES[other]}."
            question["related_entity_id"] = other
        else:
            question = QuestionBrain().generate(entity, domains=[domain])[0]
        # Topic and relation are part of identity, even when the domain template is shared.
        question.update(entity_id=eid, topic_id=topic,
                        question_id=qid(eid, topic, question["question"]))
        questions.append((question, gap))

    records = []
    for question, gap in questions:
        plan, = ResearchBrain().plan([question])
        records.append({
            **plan, "depth_level": question["depth_level"],
            **({"related_entity_id": question["related_entity_id"]} if "related_entity_id" in question else {}),
            "candidate_status": "HOLD_CONFLICT" if gap["reason"] == "CONFLICT" else "REVIEW_REQUIRED",
            "provenance": {"fixture": "QA_PUBLIC_TYPED_REVIEW", "reason": gap["reason"]},
        })
    return records


def admit(root, records, *, cap):
    # The existing worker owns ranking and stable queue keys. Debiting previously
    # admitted items keeps the sandbox within one shared cap across replays.
    runtime = research_policy()["runtime"]
    limit = min(cap, runtime["execute_tasks_per_cycle"])
    require(limit >= 0, "Negative QA task cap")
    path = root / "data/acquisition" / CAND.name
    existing = json.loads(path.read_bytes())["items"] if path.exists() else []
    ids = {task["task_id"] for task in existing}
    require(len(ids) == len(existing), "Duplicate persisted QA task ID")
    pending = {}
    for record in records:
        if record["task_id"] not in ids:
            pending.setdefault(record["task_id"], {
                **record, "place": record["entity"], "coverage": 0,
                "publication_policy": "REVIEW_REQUIRED", "curator_approved_for_publication": False,
            })
    if not pending or len(existing) >= limit:
        return []
    return run_once(pending.values(), sandbox_root=root, task_cap=limit - len(existing))["tasks"]


def typed_fixture():
    return {
        "answer": "QA fixture. No factual assertion.",
        "data_status": "CANDIDATE",
        "cognition": {"action": "RELATION", "coverage": [
            {"entity_id": "selfqa-hue", "topic_id": "topic:09", "status": "MISSING"},
            {"entity_id": "selfqa-hoian", "topic_id": "topic:18", "status": "CONFLICT"},
            {"entity_id": "selfqa-hue", "topic_id": "relation", "status": "PARTIAL_CONFLICT",
             "related_entity_id": "selfqa-hoian"},
        ], "total": 3},
    }


def exercise(root):
    fixture = approved_followups()
    cap = research_policy()["runtime"]["execute_tasks_per_cycle"]
    with offline():
        memory = MemoryBrain(root)
        require(memory.path == root / "data/warehouse/autonomous_learning_memory.json",
                "QA replay requires isolated memory")
        memory.remember_tasks([*fixture, fixture[0], legacy_scope(fixture[0])])
        reloaded = followups_from_memory(root, MemoryBrain(root))
        linked = [record for record in reloaded if record["candidate_status"] == "REVIEW_REQUIRED"]
        held = [record for record in reloaded if record["candidate_status"] == "HOLD_MISSING_PROVENANCE"]
        typed = typed_records(typed_fixture())
        typed_admitted = admit(root, typed, cap=cap)
        held_admitted = admit(root, held, cap=cap)
        followups_admitted = admit(root, linked, cap=cap)
        replayed = admit(root, [*typed, *reloaded], cap=cap)
    require(len(linked) == 69 and len(held_admitted) == 1
            and len(followups_admitted) + len(typed_admitted) + len(held_admitted) == cap and not replayed,
            "QA queue budget/replay mismatch")
    require(len(typed_admitted) == 3, "Incomplete typed fixture admission")
    return {
        "policy": "OFFLINE_PUBLIC_QA_CANDIDATE_ONLY",
        "followups_fixture": len(fixture), "memory_reloaded": len(linked),
        "legacy_held": len(held_admitted),
        "followups_admitted": len(followups_admitted),
        "followups_waiting": len(linked) - len(followups_admitted),
        "typed_admitted": [{k: t[k] for k in ("entity_id", "topic_id", "task_id", "task_key",
                                             "question_id", "depth_level", "candidate_status")}
                           for t in typed_admitted],
        "admitted_again": len(replayed), "task_cap": cap, "executed": 0,
        "external_calls": 0, "verified": 0, "published": 0, "score_delta": 0,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="hdvia-learning-replay-") as tmp:
        print(json_bytes(exercise(Path(tmp))).decode(), end="")
