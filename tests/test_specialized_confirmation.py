import pytest
import knowledge_cognition as cognition


@pytest.mark.parametrize("mode", ["RELATION", "EXPLAIN"])
@pytest.mark.parametrize("outcomes,conflicts", [([True, True], 0), ([True, False], 0),
    ([False, False], 0), ([True, True], 1), ([], 0)])
def test_specialized_confirmation_coverage(monkeypatch, mode, outcomes, conflicts):
    a = {"entity_id": "a", "name": "A"}
    b = {"entity_id": "b", "name": "B"}
    rows = [{"entity_id": "a", "related_entity_id": "b", "topic_id": "topic:09",
             "relation_type": "test", "claim_key": "topic:09", "label": "Test",
             "fact": "evidence_" + str(i), "claim_ids": [str(i)], "source_urls": ["https://example.invalid/ref"]}
            for i in range(len(outcomes))]
    monkeypatch.setattr(cognition, "_typed_index", lambda: (set(), {}))
    monkeypatch.setattr(cognition, "_typed_subject_rows", lambda *args: [])
    monkeypatch.setattr(cognition, "reviewed_pair_links", lambda *args: (rows, conflicts))
    monkeypatch.setattr(cognition, "collect_explanation", lambda *args: (rows, conflicts))
    monkeypatch.setattr(cognition, "_confirm_selected_rows", lambda rows, ids, consumer: outcomes[int(ids[0])])
    result = (cognition._synthesize_pair({"pair_subjects": [a, b]}) if mode == "RELATION" else
              cognition._synthesize_explanation({"explain_subject": a, "analysis_key": "test"}))
    kept = sum(outcomes)
    assert result["cognition"]["fulfilled"] == int(bool(kept) and all(outcomes) and not conflicts)
    assert result["cognition"]["complete"] is False
    assert len(result["knowledge_evidence"]) == kept
    assert result["cognition"]["coverage"][0]["unconfirmed_fact_count"] == len(outcomes) - kept
    assert result["data_status"] == ("PARTIAL" if kept else "UNKNOWN")
    for i, keep in enumerate(outcomes):
        assert ("evidence_" + str(i) in result["answer"]) is keep
    if kept < len(outcomes):
        assert "chưa được xác nhận" in result["answer"]
