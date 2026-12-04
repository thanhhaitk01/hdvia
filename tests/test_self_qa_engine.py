import json
from pathlib import Path

from self_qa_engine import audit_completion_events, audit_research_memory


def write_jsonl(path: Path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def test_research_memory_uses_its_own_schema(tmp_path):
    path = tmp_path / "research_memory.jsonl"
    write_jsonl(path, [
        {
            "memory_id": "rm:one",
            "question": "Huế có gì?",
            "domain": "GENERAL",
            "decision": "RESEARCH_AGAIN",
            "source_stats": {"source_count": 1, "source_families": 1, "status": "CANDIDATE"},
        }
    ])
    result = audit_research_memory(path)
    assert result["passed"] is True
    assert result["records"] == 1
    assert result["failed_records"] == 0


def test_research_memory_rejects_missing_domain_specific_fields(tmp_path):
    path = tmp_path / "research_memory.jsonl"
    write_jsonl(path, [{"memory_id": "rm:bad", "question": "Huế?", "decision": "ESCALATE"}])
    result = audit_research_memory(path)
    assert result["passed"] is False
    assert result["failed_records"] == 1


def test_completion_ledger_allows_state_to_recur_after_a_transition(tmp_path):
    path = tmp_path / "ledger.jsonl"
    rows = [
        {"completion_id": "rc:one", "record_id": "rcr:A", "observed_at": "t1"},
        {"completion_id": "rc:one", "record_id": "rcr:B", "observed_at": "t2"},
        {"completion_id": "rc:one", "record_id": "rcr:A", "observed_at": "t3"},
    ]
    write_jsonl(path, rows)
    result = audit_completion_events(path)
    assert result["passed"] is True
    assert result["duplicates"] == 0
    assert result["checked"] == 3


def test_completion_ledger_detects_exact_duplicate_event(tmp_path):
    path = tmp_path / "ledger.jsonl"
    event = {"completion_id": "rc:one", "record_id": "rcr:A", "observed_at": "t1"}
    write_jsonl(path, [event, event])
    result = audit_completion_events(path)
    assert result["passed"] is False
    assert result["duplicates"] == 1
