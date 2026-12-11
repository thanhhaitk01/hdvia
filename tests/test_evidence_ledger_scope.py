import json
import hashlib
import pytest
from research_evidence_ledger import ResearchEvidenceLedger

TASK = {"entity_id": "poi:1", "candidate_id": "poi:1", "entity": "Chùa A", "domain": "HISTORY", "question": "Nguồn gốc?"}
OBS = {"source": "wikipedia", "source_family": "wikimedia", "source_url": "https://vi.wikipedia.org/wiki/A", "value": {"title": "Chùa A", "extract": "Nội dung tham khảo"}}

def rows(ledger):
    return [json.loads(line) for line in ledger.path.read_text().splitlines()]

@pytest.mark.parametrize("field,value", [("source_url", "https://vi.wikipedia.org/wiki/B"), ("revision_id", 124)])
def test_distinct_provenance(tmp_path, field, value):
    ledger = ResearchEvidenceLedger(tmp_path)
    first = {**OBS, "revision_id": 123}
    assert ledger.record(TASK, [first])["written"] == 1
    second = {**first, field: value}
    assert ledger.record(TASK, [second])["written"] == 1
    assert rows(ledger)[1][field] == value
    assert ledger.record(TASK, [second])["skipped_existing"] == 1
    assert len({r["evidence_id"] for r in rows(ledger)}) == 2
    assert all(r["publication_status"] == "NOT_PUBLISHED" for r in rows(ledger))
    assert {r["source_family"] for r in rows(ledger)} == {"wikimedia"}

@pytest.mark.parametrize("field,value", [("topic_id", "topic:12"), ("related_entity_id", "poi:3"), ("entity_id", "poi:4")])
def test_distinct_scope(tmp_path, field, value):
    ledger = ResearchEvidenceLedger(tmp_path)
    first = {**TASK, "topic_id": "topic:09", "related_entity_id": "poi:2"}
    assert ledger.record(first, [OBS])["written"] == 1
    assert ledger.record({**first, field: value}, [OBS])["written"] == 1
    assert rows(ledger)[1][field] == value

def test_repeated_fetch_keeps_identity(tmp_path):
    ledger = ResearchEvidenceLedger(tmp_path)
    first = {**OBS, "revision_id": 123, "accessed_at": "2026-12-10T00:00:00Z"}
    assert ledger.record(TASK, [first])["written"] == 1
    other = ResearchEvidenceLedger(tmp_path)
    assert other.record(TASK, [{**first, "accessed_at": "2026-12-11T00:00:00Z"}])["skipped_existing"] == 1
    assert len(rows(other)) == 1

def test_existing_legacy_row_not_duplicated(tmp_path):
    ledger = ResearchEvidenceLedger(tmp_path)
    compact = ledger.compact_value(OBS["value"])
    identity = "|".join([TASK["candidate_id"], TASK["domain"], TASK["question"], OBS["source"], json.dumps(compact, ensure_ascii=False, sort_keys=True, default=str)])
    legacy_id = "evc:" + hashlib.sha256(identity.encode("utf8")).hexdigest()[:28]
    legacy = {**TASK, **{k:v for k,v in OBS.items() if k != "value"}, "evidence_id": legacy_id, "value_excerpt": compact, "version": "1.0.1", "publication_status": "NOT_PUBLISHED"}
    ledger.path.write_text(json.dumps(legacy, ensure_ascii=False) + "\n")
    ledger = ResearchEvidenceLedger(tmp_path)
    assert ledger.record(TASK, [OBS])["skipped_existing"] == 1
    assert rows(ledger)[0]["evidence_id"] == legacy_id
    assert ledger.record(TASK, [{**OBS, "revision_id": 123}])["written"] == 1
    assert len(rows(ledger)) == 2

def test_existing_compaction(tmp_path):
    ledger = ResearchEvidenceLedger(tmp_path)
    data = {"query": {"search": [{"pageid": 123, "title": " Chùa A ", "snippet": "<b>Unverified</b>", "token": "private"}, {"pageid": True, "title": "invalid"}, {"pageid": 125, "title": "x" * 400}]}}
    obs = {"source": "wikipedia", "source_family": "wikimedia", "value": data}
    assert ledger.record(TASK, [obs], status="UNVERIFIED")["written"] == 1
    assert ledger.record(TASK, [obs], status="UNVERIFIED")["skipped_existing"] == 1
    row = rows(ledger)[0]
    assert row["value_excerpt"] == {"query": {"search": [{"pageid": 123, "title": "Chùa A"}, {"pageid": 125, "title": "x"*300}]}}
    assert row["evidence_status"] == "UNVERIFIED"
    assert row["publication_status"] == "NOT_PUBLISHED"
