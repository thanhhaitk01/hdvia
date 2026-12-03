import json
from pathlib import Path

import self_qa_engine as qa


def test_research_memory_is_checked_against_its_own_schema(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "research_memory.jsonl"
    path.parent.mkdir(parents=True)
    row = {
        "memory_id": "rm:test",
        "question": "Thời tiết Huế hôm nay thế nào?",
        "domain": "WEATHER",
        "decision": "ESCALATE",
        "source_stats": {"source_count": 0, "source_families": 0, "status": "LIVE_UNAVAILABLE"},
        "observed_at": "2026-12-01T00:00:00Z",
        "version": "2.4.0",
    }
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    result = qa.audit_research_memory(path)
    assert result["passed"] is True
    assert result["records"] == 1
    assert result["failed_records"] == 0


def test_malformed_research_memory_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    path = tmp_path / "data" / "warehouse" / "research_memory.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"memory_id": "rm:bad", "question": "Q"}) + "\n", encoding="utf-8")
    result = qa.audit_research_memory(path)
    assert result["passed"] is False
    assert result["failed_records"] == 1
    assert "decision" in result["errors"][0]["missing"]
