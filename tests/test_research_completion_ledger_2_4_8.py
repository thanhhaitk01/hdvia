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


def test_completion_ledger_a_b_a_transition_restores_latest_state():
    with tempfile.TemporaryDirectory() as tmp:
        ledger = ResearchCompletionLedger(Path(tmp))
        t = task()
        done = ledger.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})
        reopen = ledger.mark(t, evaluation("RESEARCH_AGAIN"), {"independent_sources": 1, "status": "CONFLICT"})
        done_again = ledger.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})
        assert not done_again.get("idempotent", False)
        assert done_again["record_id"] != done["record_id"]
        assert done_again["previous_record_id"] == reopen["record_id"]
        assert ledger.is_completed(t)
        assert ledger.get(t)["record_id"] == done_again["record_id"]
        restored = ResearchCompletionLedger(Path(tmp))
        assert restored.is_completed(t)
        assert restored.mark(t, evaluation("DONE"), {"independent_sources": 2, "status": "VERIFIED"})["idempotent"] is True
        rows = [json.loads(line) for line in ledger.path.read_text(encoding="utf8").splitlines() if line.strip()]
        assert len(rows) == 3
        assert len({r["record_id"] for r in rows}) == 3

def test_completion_ledger_repeated_conflict_reopens_after_success():
    with tempfile.TemporaryDirectory() as tmp:
        ledger = ResearchCompletionLedger(Path(tmp))
        t = task()
        conflict = {"independent_sources": 1, "status": "CONFLICT"}
        verified = {"independent_sources": 2, "status": "VERIFIED"}
        first = ledger.mark(t, evaluation("RESEARCH_AGAIN"), conflict)
        done = ledger.mark(t, evaluation("DONE"), verified)
        reopened = ResearchCompletionLedger(Path(tmp)).mark(t, evaluation("RESEARCH_AGAIN"), conflict)
        assert reopened["record_id"] != first["record_id"]
        assert reopened["previous_record_id"] == done["record_id"]
        assert not ledger.is_completed(t)
        assert not ResearchCompletionLedger(Path(tmp)).is_completed(t)
        assert ledger.mark(t, evaluation("RESEARCH_AGAIN"), conflict)["idempotent"] is True


def test_quality_stage_is_durable_and_never_counts_as_answer_pass(tmp_path):
    ledger=ResearchCompletionLedger(tmp_path)
    t=task()
    ev={"status":"VERIFIED","independent_sources":2}
    first=ledger.mark(t,{"decision":"DONE","quality_state":"WAITING_ACTUAL_ANSWER_RETEST"},ev)
    later=ledger.mark(t,{"decision":"DONE","quality_state":"WAITING_FULL_ANSWER_RETEST",
                        "consumer_check":{"status":"SELECTED_FOR_SYNTHESIS","consumer_confirmed":True,
                                          "knowledge_id":"qa:k","revision":1}},ev)
    assert first["record_id"]!=later["record_id"]
    assert later["previous_record_id"]==first["record_id"]
    persisted=ResearchCompletionLedger(tmp_path).get(t)
    assert persisted["quality_state"]=="WAITING_FULL_ANSWER_RETEST"
    assert persisted["quality_gap_closed"] is False
    assert persisted["consumer_check"]["revision"]==1


def test_legacy_and_pending_completion_remain_visible_for_quality_review(tmp_path):
    ledger=ResearchCompletionLedger(tmp_path)
    t=task()
    assert ledger.pending_quality_review(t) is None
    ledger.mark(t,{"decision":"DONE"},{"status":"VERIFIED"})
    assert ledger.is_completed(t)
    r=ledger.pending_quality_review(t)
    assert r["quality_state"]=="LEGACY_COMPLETION_UNREVIEWED"
    assert r["next_action"]=="REVIEW_LEGACY_COMPLETION"
    assert not r["execution_authorized"] and not r["source_read_authorized"]
    ledger.mark(t,{"decision":"DONE","quality_state":"WAITING_CURATOR"},{"status":"CANDIDATE_REVIEW"})
    assert ledger.pending_quality_review(t)["next_action"]=="REVIEW_EXACT_CANDIDATE"
    ledger.mark(t,{"decision":"DONE","quality_state":"WAITING_FULL_ANSWER_RETEST"},{"status":"VERIFIED"})
    r=ResearchCompletionLedger(tmp_path).pending_quality_review(t)
    assert r["next_action"]=="RETEST_EXACT_PUBLISHED_ANSWER"
    assert r["quality_gap_closed"] is False


def test_open_reference_review_is_visible_without_claim_completion(tmp_path):
    from research_result_evaluator import ResearchResultEvaluator
    t=task()
    t={**t,"task_id":"r:reference","entity_id":"qa:entity","domain":"CULTURE",
       "question":"Phong tục địa phương"}
    evidence={"status":"UNVERIFIED"}
    receipt={k:t[k] for k in ("task_id","entity_id","question","domain")}
    receipt.update(reference_only=True,identity_verified=False,claim_verified=False,
                   publication_authorized=False,revision=12,
                   source_url="https://vi.wikipedia.org/w/index.php?oldid=12")
    evaluator=ResearchResultEvaluator()
    result=evaluator.evaluate(t,evidence,[{}],pipeline={"reference_receipt":receipt})
    assert result["decision"]=="RESEARCH_AGAIN"
    assert result["quality_state"]=="WAITING_CURATOR"
    ledger=ResearchCompletionLedger(tmp_path)
    ledger.mark(t,result,evidence)
    assert not ledger.is_completed(t)
    pending=ledger.pending_quality_review(t)
    assert pending["next_action"]=="REVIEW_EXACT_CANDIDATE"
    assert pending["publication_authorized"] is False
    assert pending["quality_gap_closed"] is False
    assert pending["reference_review_locator"]["revision"]==12
    assert pending["reference_review_locator"]["source_url"]==receipt["source_url"]
    updated={**receipt,"revision":13,"source_url":"https://vi.wikipedia.org/w/index.php?oldid=13"}
    second=ledger.mark(t,evaluator.evaluate(t,evidence,[{}],pipeline={"reference_receipt":updated}),evidence)
    assert second["record_id"]!=pending["record_id"]
    assert ledger.pending_quality_review(t)["reference_review_locator"]["revision"]==13
    for bad in ({**receipt,"entity_id":"qa:wrong"},{**receipt,"claim_verified":True},None):
        rejected=evaluator.evaluate(t,evidence,[{}],pipeline={"reference_receipt":bad})
        assert rejected["quality_state"]=="EVIDENCE_INCOMPLETE"
