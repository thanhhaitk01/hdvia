import json
import tempfile
from pathlib import Path

from research_completion_ledger import ResearchCompletionLedger


def task():
    return {
        "task_id": "r:test-ledger",
        "entity": "Đà Nẵng",
        "entity_id": "danang",
        "question": "Lịch sử Đà Nẵng",
        "domain": "HISTORY",
    }


def evaluation(decision):
    return {"decision": decision}


def test_completion_ledger_returns_latest_transition_and_reopens():
    with tempfile.TemporaryDirectory() as tmp:
        ledger = ResearchCompletionLedger(Path(tmp))
        t = task()
        first = ledger.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})
        assert first["status"] == "COMPLETED"
        assert ledger.is_completed(t)

        second = ledger.mark(t, evaluation("RESEARCH_AGAIN"), {"independent_sources": 1, "status": "CONFLICT"})
        assert second["status"] == "OPEN"
        assert not ledger.is_completed(t)

        latest = ledger.get(t)
        assert latest["record_id"] != first["record_id"]
        assert latest["decision"] == "RESEARCH_AGAIN"

        third = ledger.mark(t, evaluation("RESEARCH_AGAIN"), {"independent_sources": 1, "status": "CONFLICT"})
        assert third["idempotent"] is True

        rows = [
            json.loads(line)
            for line in ledger.path.read_text(encoding="utf8").splitlines()
            if line.strip()
        ]
        assert len(rows) == 2
        assert len({row["record_id"] for row in rows}) == 2


def test_completion_ledger_concurrent_identical_marks_append_once():
    from concurrent.futures import ThreadPoolExecutor

    with tempfile.TemporaryDirectory() as tmp:
        ledger = ResearchCompletionLedger(Path(tmp))
        t = task()
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(
                lambda _: ledger.mark(
                    t,
                    evaluation("RESEARCH_AGAIN"),
                    {"independent_sources": 1, "status": "CANDIDATE"},
                ),
                range(24),
            ))
        rows = [
            json.loads(line)
            for line in ledger.path.read_text(encoding="utf8").splitlines()
            if line.strip()
        ]
        assert len(rows) == 1
        assert sum(bool(row.get("idempotent")) for row in results) == 23


def test_completion_ledger_can_complete_again_after_reopen():
    with tempfile.TemporaryDirectory() as tmp:
        ledger = ResearchCompletionLedger(Path(tmp))
        t = task()
        ledger.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})
        ledger.mark(t, evaluation("RESEARCH_AGAIN"), {"independent_sources": 1, "status": "CONFLICT"})
        latest = ledger.mark(t, evaluation("DONE"), {"independent_sources": 3, "status": "VERIFIED"})
        assert latest["status"] == "COMPLETED"
        assert ledger.is_completed(t)
        assert ledger.get(t)["record_id"] == latest["record_id"]


def test_completion_ledger_a_b_a_transition_is_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        ledger = ResearchCompletionLedger(Path(tmp))
        t = task()
        done = ledger.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})
        reopen = ledger.mark(t, evaluation("RESEARCH_AGAIN"), {"independent_sources": 1, "status": "CONFLICT"})
        done_again = ledger.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})
        assert done_again["idempotent"] is True
        assert done_again["record_id"] == done["record_id"]
        assert ledger.get(t)["record_id"] == reopen["record_id"]
        rows = [json.loads(line) for line in ledger.path.read_text(encoding="utf8").splitlines() if line.strip()]
        assert len(rows) == 2
