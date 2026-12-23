"""Offline paired diagnosis. Run python recovery_audit.py < reviewed-snapshot.json.
Uses the learning_replay input schema. No export of answers, URLs or claim payloads.
"""
from collections import Counter
import json
import os
import sys
from unittest.mock import patch

from learning_repair import enabled

ENTITIES = [
    {"name": "Đà Nẵng", "entity_id": "selfqa-danang"},
    {"name": "Hội An", "entity_id": "selfqa-hoian"},
    {"name": "Huế", "entity_id": "selfqa-hue"},
    {"name": "Hà Nội", "entity_id": "selfqa-hanoi"},
    {"name": "Hạ Long", "entity_id": "selfqa-halong"},
    {"name": "Đà Lạt", "entity_id": "selfqa-dalat"},
    {"name": "Thành phố Hồ Chí Minh", "entity_id": "selfqa-hcm"},
    {"name": "Quảng Ngãi", "entity_id": "selfqa-quangngai"},
]


def compare(base, trial):
    if len(base) != 300 or base.keys() != trial.keys():
        raise ValueError("Incomparable question sets")
    losses, gains, gaps = Counter(), Counter(), Counter()
    for key, old in base.items():
        new = trial[key]
        if type(old) is not bool or type(new) is not bool:
            raise ValueError("Invalid verdict")
        area = key[0] + "/" + key[1]
        if old and not new:
            losses[area] += 1
        elif new and not old:
            gains[area] += 1
        elif not new:
            gaps[area] += 1
    return dict(packaged=sum(base.values()), snapshot=sum(trial.values()),
                lost=sum(losses.values()), gained=sum(gains.values()), both_failed=sum(gaps.values()),
                lost_by_area=losses, gained_by_area=gains, missing_by_area=gaps,
                release_authorized=False)


def run(rows):
    if not enabled():
        raise SystemExit("STOP")
    from selfqa_feedback_loop import offline
    from knowledge_ledger import PostgresKnowledgeLedger, postgres_enabled
    from knowledge_claims import has_public_evidence
    import self_qa_loop as qa
    if postgres_enabled():
        raise SystemExit("Use an offline checkout")
    records = [PostgresKnowledgeLedger._record((r["claim_id"], int(r["revision"]), r["payload"])) for r in rows]
    if (not records or len({r["knowledge_id"] for r in records}) != len(records)
            or not all(has_public_evidence(r) for r in records)):
        raise ValueError("Expected a unique current public snapshot")
    original = qa.evaluate_case

    def measure(flag):
        verdicts = {}

        def record(query, domain, result):
            if not enabled():
                raise SystemExit("STOP")
            evaluated = original(query, domain, result)
            key = (location, domain, query)
            if key in verdicts:
                raise ValueError("Duplicate question")
            verdicts[key] = evaluated["ok"]
            return evaluated

        with patch.dict(os.environ, HDVIA_PRODUCTION_LEDGER_READ=flag), patch.object(qa, "evaluate_case", record):
            loop = qa.SelfQALoop()
            base, remainder = divmod(300, len(ENTITIES))
            for i, entity in enumerate(ENTITIES):
                location = entity["name"]
                loop.run(entity, limit=base + int(i < remainder), save_report=False)
        return verdicts

    with offline(), patch.dict(os.environ, VERCEL_ENV="production", HDVIA_PUBLISHED_COGNITION="1",
            HDVIA_AUTO_KNOWLEDGE_ENRICH="0", HDVIA_AI_AUTO_ENRICH="0", HDVIA_AUTO_ENTITY_RESOLVE="0"), patch(
            "production_knowledge_reader.production_snapshot", return_value=tuple(map(json.dumps, records))):
        return compare(measure("0"), measure("1"))


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin)), ensure_ascii=False))
