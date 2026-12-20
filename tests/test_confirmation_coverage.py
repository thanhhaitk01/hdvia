import pytest
import knowledge_cognition as cognition
import knowledge_sync_engine
from knowledge_ledger import LedgerUnavailable


@pytest.mark.parametrize("outcomes,expected,fulfilled,missing", [
    ([True, True], "AVAILABLE", 1, False),
    ([True, False], "PARTIAL", 0, True),
    ([False, False], "MISSING", 0, True),
    ([True, LedgerUnavailable("test")], "PARTIAL", 0, True),
    ([True, ValueError("test")], "PARTIAL", 0, True),
    ([True, OSError("test")], "PARTIAL", 0, True),
])
def test_confirmation_loss_is_not_full_coverage(monkeypatch, outcomes, expected, fulfilled, missing):
    facts = [{"slot": str(i), "value": "fact" + str(i), "event_year": None,
              "claim_ids": [str(i)], "source_urls": ["https://example.invalid/reference"],
              "source": "test"} for i in range(len(outcomes))]
    monkeypatch.setattr(cognition, "_typed_index", lambda: (set(), {}))
    monkeypatch.setattr(cognition, "collect_facet", lambda *args: (facts, []))
    def confirm(entity_id, facet, fact):
        outcome = outcomes[int(fact["slot"])]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    monkeypatch.setattr(knowledge_sync_engine, "confirm_cognition_selection", confirm)
    plan = {"action": "LOOKUP", "jobs": [{"entity": {"entity_id": "test", "name": "Test"},
             "facet": "topic:09", "label": "Lịch sử", "strict": True}],
             "topics": ["topic:09"], "scope_mode": "SHARED", "duration_minutes": None}
    result = cognition.synthesize(plan)
    coverage = result["cognition"]["coverage"][0]
    assert coverage["status"] == expected
    assert result["cognition"]["fulfilled"] == fulfilled
    assert result["cognition"]["complete"] is bool(fulfilled)
    assert coverage["unconfirmed_fact_count"] == sum(x is not True for x in outcomes)
    assert len(result["knowledge_evidence"]) == sum(x is True for x in outcomes)
    if missing:
        assert "chưa được xác nhận" in result["answer"]
        assert result["data_status"] != "VERIFIED"
    for i, outcome in enumerate(outcomes):
        assert ("fact" + str(i) in result["answer"]) is (outcome is True)
