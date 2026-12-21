"""Real evidence filter, warm indexes and renderer, using isolated fixture claims."""
import json
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

import knowledge_cognition as cognition
import knowledge_layer as layer
import source_freshness
from knowledge_claims import has_public_evidence


def claim(**fields):
    url = "https://example.invalid/fixture"
    return {"knowledge_id": "qa:effective", "entity_id": "qa:place", "topic_id": "topic:09",
            "entity": "Điểm mẫu", "revision": 1, "status": "VERIFIED",
            "publication_status": "APPROVED_FOR_PUBLICATION", "value": "Dữ kiện mẫu đã duyệt.",
            "sources": [url], "provenance": [{"source": "QA", "url": url, "locator": "p.1"}],
            **fields}


def answer():
    return cognition.synthesize({
        "action": "LOOKUP", "topics": ["topic:09"], "scope_mode": "EXACT", "duration_minutes": None,
        "jobs": [{"entity": {"entity_id": "qa:place", "name": "Điểm mẫu"},
                  "facet": "topic:09", "label": "Lịch sử", "strict": True}]})


@pytest.fixture
def ledger(monkeypatch, tmp_path):
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(layer, "VERIFIED_KNOWLEDGE_FILE", str(path))
    monkeypatch.setattr(layer, "TYPED_SEED_FILE", str(tmp_path / "seed.json"))
    monkeypatch.setenv("HDVIA_PREVIEW_TYPED_SEED", "0")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    return path


@pytest.mark.parametrize("start,utc", [
    ("2031-05-01", "2031-04-30T17:00:00Z"),
    ("2031-05-01T10:15:25.456+07:00", "2031-05-01T03:15:25.456Z"),
])
@pytest.mark.parametrize("shared", [False, True])
def test_effective_instant_refreshes_warm_answer_without_a_write(monkeypatch, ledger, start, utc, shared):
    boundary = datetime.fromisoformat(utc)
    instant = boundary - timedelta(microseconds=1)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz)

    monkeypatch.setattr(source_freshness, "datetime", Clock)
    row = claim(valid_from=start)
    rows = [row, claim(knowledge_id="qa:held", valid_from=start, review_only=True),
            claim(knowledge_id="qa:invalid", valid_from="not-a-date"),
            claim(knowledge_id="qa:expired", valid_to="2020-01-01")]
    encoded = tuple(json.dumps(item) for item in rows)
    if shared:
        store = Mock()
        store.snapshot.return_value = encoded
        monkeypatch.setattr(layer, "postgres_enabled", lambda: True)
        monkeypatch.setattr(layer, "configured_postgres", lambda: store)
    else:
        ledger.write_text("\n".join(encoded) + "\n", encoding="utf-8")
    with layer.knowledge_read_scope():
        assert answer()["knowledge_evidence"] == []
        instant = boundary
        with layer.knowledge_read_scope():
            assert layer.load_typed_claims() == ()
    if shared:
        store.snapshot.assert_called_once_with()
    result = answer()
    assert row["value"] in result["answer"]
    assert result["knowledge_evidence"][0]["source_urls"] == row["sources"]
    current = layer.load_typed_claims()
    assert current == (row,)
    assert current is layer.load_typed_claims()
    assert not layer.load_verified_knowledge()
    instant -= timedelta(microseconds=1)
    assert layer.load_typed_claims() == ()


@pytest.mark.parametrize("hold", [
    {"publication_authorized": False}, {"publication_policy": "REVIEW_REQUIRED"},
    {"review_only": True}, {"candidate_id": "qa:candidate"},
    {"curator_approved_for_publication": False}, {"identity_resolution_status": ["UNRESOLVED"]},
])
def test_newer_held_revision_blocks_previous_answer(ledger, hold):
    approved = claim()
    ledger.write_text(json.dumps(approved) + "\n", encoding="utf-8")
    assert approved["value"] in answer()["answer"]
    assert layer.load_verified_knowledge()
    held = claim(revision=2, **hold)
    with ledger.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(held) + "\n")
    assert answer()["knowledge_evidence"] == []
    assert not layer.load_verified_knowledge()
    assert not has_public_evidence(held)


def test_confirmed_review_does_not_override_other_holds():
    reviewed = claim(candidate_id="qa:candidate", identity_resolution_status="SAME_ENTITY_CONFIRMED",
                     curator_approved_for_publication=True)
    assert has_public_evidence(reviewed)
    assert not has_public_evidence({**reviewed, "publication_authorized": False})
    assert not has_public_evidence({**reviewed, "provenance": []})


def test_isolated_qa_pair_and_subject_reads_apply_same_holds(monkeypatch):
    store = Mock()
    approved = claim()
    rows = (approved, claim(knowledge_id="qa:held", candidate_status="PENDING_ENTITY_RESOLUTION"))
    version = ("qa", 7)
    store.scoped_snapshot.return_value = (version, rows)
    store.scoped_subject_snapshot.return_value = (version, rows)
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setattr(layer, "postgres_enabled", lambda: True)
    monkeypatch.setattr(layer, "configured_postgres", lambda: store)
    expected = (version, (approved,))
    assert layer.load_scoped_qa_claims([("qa:place", "topic:09")]) == expected
    assert layer.load_scoped_qa_subjects(["qa:place"]) == expected
    store.snapshot.assert_not_called()


def test_conversation_stops_citing_newly_held_claim(ledger, monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine

    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE", "0")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    engine = ConversationIntelligenceEngine()
    row = claim(entity="Mỹ Sơn", entity_id="dst:my-son", question="Lịch sử Mỹ Sơn", domain="HISTORY")
    ledger.write_text(json.dumps(row) + "\n", encoding="utf-8")
    result = engine.answer(row["question"], allow_inline_research=False)
    assert row["value"] in result["answer"]
    assert any(item["source_urls"] == row["sources"] for item in result["knowledge_evidence"])
    with ledger.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({**row, "revision": 2, "review_only": True}) + "\n")
    result = engine.answer(row["question"], allow_inline_research=False)
    assert row["value"] not in result["answer"]
    assert all(row["knowledge_id"] not in item.get("claim_ids", []) for item in result["knowledge_evidence"])
