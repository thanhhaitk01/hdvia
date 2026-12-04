from pathlib import Path
import json

from intelligence_orchestrator import IntelligenceOrchestrator


def test_autonomous_learning_runtime_completes_research_and_closes_gap(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)

    task = {
        "task_id": "runtime-1",
        "entity_id": "hoi-an",
        "entity": "Hội An",
        "question": "Di sản Hội An",
        "domain": "HISTORY",
    }

    fake = {
        "ok": True,
        "observations": [
            {
                "claim_key": "hoi-an|heritage",
                "entity": "Hội An",
                "question": "Di sản Hội An",
                "source": "wikipedia",
                "source_family": "wikimedia",
                "value": "Phố cổ Hội An",
                "confidence": 0.92,
            },
            {
                "claim_key": "hoi-an|heritage",
                "entity": "Hội An",
                "question": "Di sản Hội An",
                "source": "openstreetmap",
                "source_family": "osm",
                "value": "Phố cổ Hội An",
                "confidence": 0.88,
            },
        ],
        "sources": [],
        "skipped_sources": [],
    }

    orch.collector.collect = lambda *args, **kwargs: fake
    result = orch.execute_research_cycle(
        {"research": {"tasks": [task]}},
        max_tasks=1,
        source_limit=2,
    )

    assert result["verified_claims"] == 1
    assert result["promoted_claims"] == 1
    assert result["loop_state"].startswith(
        "RESEARCH→EVIDENCE→VERIFY→PROMOTE→SYNC→SELF-CHECK→GAP/DEPTH→RESEARCH"
    )

    validated = tmp_path / "data" / "warehouse" / "validated_knowledge.jsonl"
    memory = tmp_path / "data" / "warehouse" / "research_memory.jsonl"
    ledger = tmp_path / "data" / "warehouse" / "research_completion_ledger.jsonl"

    assert validated.exists() and validated.read_text(encoding="utf8").strip()
    assert memory.exists() and memory.read_text(encoding="utf8").strip()
    assert ledger.exists() and ledger.read_text(encoding="utf8").strip()

    row = json.loads(validated.read_text(encoding="utf8").splitlines()[-1])
    assert row["status"] == "VERIFIED"
    assert row["entity"] == "Hội An"


def test_unresolved_research_remains_open_for_the_next_learning_cycle(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    task = {
        "task_id": "runtime-2",
        "entity_id": "hue",
        "entity": "Huế",
        "question": "Một câu hỏi chưa đủ bằng chứng",
        "domain": "HISTORY",
    }

    fake = {
        "ok": True,
        "observations": [
            {
                "claim_key": "hue|open",
                "entity": "Huế",
                "question": task["question"],
                "source": "wikipedia",
                "source_family": "wikimedia",
                "value": "Ứng viên",
                "confidence": 0.91,
            }
        ],
        "sources": [],
        "skipped_sources": [],
    }

    orch.collector.collect = lambda *args, **kwargs: fake
    result = orch.execute_research_cycle(
        {"research": {"tasks": [task]}},
        max_tasks=1,
        source_limit=1,
    )

    assert result["verified_claims"] == 0
    assert result["candidate_claims"] == 1
    assert result["promoted_claims"] == 0
    assert result["followup_questions"] > 0
    assert result["next_research_tasks"] > 0

    ledger = tmp_path / "data" / "warehouse" / "research_completion_ledger.jsonl"
    assert ledger.exists()
    row = json.loads(ledger.read_text(encoding="utf8").splitlines()[-1])
    assert row["status"] == "OPEN"
    assert row["decision"] != "DONE"


def test_completed_learning_task_is_not_researched_again(tmp_path):
    orch = IntelligenceOrchestrator(tmp_path)
    task = {
        "task_id": "runtime-3",
        "entity_id": "da-nang",
        "entity": "Đà Nẵng",
        "question": "Một kiến thức đã hoàn tất",
        "domain": "TOURISM",
    }

    from research_completion_ledger import ResearchCompletionLedger

    ResearchCompletionLedger(tmp_path).mark(
        task,
        {"decision": "DONE"},
        {"status": "VERIFIED", "independent_sources": 2, "source_families": 2},
    )

    first = orch.execute_research_cycle(
        {"research": {"tasks": [task]}},
        max_tasks=1,
        source_limit=2,
    )
    assert first["skipped_completed_tasks"] == 1
    assert first["executed_tasks"] == 0

    second = orch.execute_research_cycle(
        {"research": {"tasks": [task]}},
        max_tasks=1,
        source_limit=2,
    )
    assert second["executed_tasks"] == 0
    assert second["skipped_completed_tasks"] == 1
