import json
from evidence_content import excerpt_digest, valid_content_binding
from research_evidence_ledger import ResearchEvidenceLedger
from qa.evidence_content_replay import replay

def test_content_identity_keeps_distinct_source_scopes(tmp_path):
    ledger=ResearchEvidenceLedger(tmp_path)
    task={"entity_id":"qa:one","domain":"HISTORY","question":"Lịch sử?"}
    observation={"source":"fixture","source_url":"https://example.invalid/a",
                 "value":{"extract":"Dữ kiện mẫu","title":"Điểm mẫu"}}
    assert ledger.record(task,[observation])["written"]==1
    assert ledger.record({**task,"entity_id":"qa:two"},
                         [{**observation,"source_url":"https://example.invalid/b"}])["written"]==1
    rows=[json.loads(line) for line in ledger.path.read_text().splitlines()]
    assert rows[0]["content_sha256"]==rows[1]["content_sha256"]
    assert rows[0]["evidence_id"]!=rows[1]["evidence_id"]
    assert all(valid_content_binding(r) for r in rows)
    assert all(r["publication_status"]=="NOT_PUBLISHED" for r in rows)

def test_modified_content_fails_binding():
    row={"value_excerpt":{"extract":"A"},"content_sha256":excerpt_digest({"extract":"A"})}
    assert valid_content_binding(row)
    assert not valid_content_binding({**row,"value_excerpt":{"extract":"B"}})
    assert valid_content_binding({"value_excerpt":{"extract":"legacy"}})

def test_disposable_replay_stores_unique_bytes(tmp_path):
    rows=[{"value_excerpt":{"extract":"A"},"source":"first"},
          {"value_excerpt":{"extract":"A"},"source":"second"},
          {"value_excerpt":{"extract":"B"},"source":"first"}]
    report=replay(rows,tmp_path)
    assert report["candidate_rows"]==3
    assert report["unique_objects"]==2
    assert report["duplicate_payload_occurrences"]==1
    assert len(list(tmp_path.iterdir()))==2
    assert report["potential_payload_bytes_saved"]>0
    assert report["publication_authorized"] is False

def test_replay_rejects_changed_digest(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        replay([{"value_excerpt":"changed","content_sha256":excerpt_digest("old")}],tmp_path)
