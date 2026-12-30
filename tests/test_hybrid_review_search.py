"""Ranking is a reviewer aid, never proof of identity or facts."""
from datetime import datetime, timezone

import pytest

from qa.hybrid_review_search import ReviewIndex
from test_reviewed_answer_scopes import claim

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)


def row(key, entity, name, topic, value, **changes):
    return {**claim(key, entity, name, topic, "CULTURE", value), **changes}


def test_candidate_search_uses_claim_text_not_original_question():
    target = row("match", "rec:craft", "Làng gốm Mẫu", "topic:25",
                 "Thợ gốm tạo hoa văn bằng kỹ thuật khắc chìm.")
    decoy = row("decoy", "rec:other", "Làng hoa Mẫu", "topic:25",
                "Người làm vườn tưới nước cho hoa.", question="Kỹ thuật khắc chìm")
    index = ReviewIndex([decoy, target], now=NOW)
    hits = index.search("kỹ thuật khắc chìm", limit=3)
    assert hits and hits[0].knowledge_id == "match"
    assert hits[0].entity_id == "rec:craft"
    assert hits[0].topic_id == "topic:25"
    assert hits[0].revision == 2
    assert all(hit.knowledge_id != "decoy" for hit in hits)


def test_no_guess_when_no_signal_and_keep_accents():
    index = ReviewIndex([
        row("island", "rec:island", "Lý Sơn", "topic:01", "Lý Sơn là đảo."),
        row("logic", "rec:logic", "Lý", "topic:23", "Lý luận văn học."),
    ], now=NOW)
    assert index.search("Lý Sơn")[0].knowledge_id == "island"
    assert index.search("Ly Son")[0].knowledge_id == "island"
    assert not index.search("zzqxxzz")
    assert not index.search("gì nào vậy")


def test_revoked_and_unapproved_claims_never_become_leads():
    base = row("withdrawn", "rec:a", "Mẫu", "topic:25", "khắc chìm")
    withheld = row("held", "rec:b", "Mẫu", "topic:25", "khắc chìm",
                   publication_authorized=False)
    no_evidence = row("empty", "rec:b", "Mẫu", "topic:25", "khắc chìm", provenance=[])
    valid = row("valid", "rec:c", "Mẫu", "topic:25", "khắc chìm")
    revoked = {**base, "revision": 3, "status": "REVOKED"}
    index = ReviewIndex([revoked, withheld, base, valid, no_evidence], now=NOW)
    assert [h.knowledge_id for h in index.search("khắc chìm")] == ["valid"]


def test_scoped_search_never_expands_identity_and_ties_are_reproducible():
    a = row("a", "adm:1", "Mẫu", "topic:25", "Nghề đan lát.")
    b = row("b", "dst:1", "Mẫu", "topic:25", "Nghề đan lát.")
    first = ReviewIndex([a, b], now=NOW)
    second = ReviewIndex([b, a], now=NOW)
    assert first.search("đan lát") == second.search("đan lát")
    assert [h.knowledge_id for h in first.search("đan lát", entity_ids={"dst:1"})] == ["b"]
    assert not first.search("đan lát", entity_ids={"poi:unknown"})
    assert not first.search("đan lát", entity_ids=set())


def test_rank_is_a_lead_not_an_answer_and_is_bounded():
    rows = [row(str(i), "rec:a", "Mẫu", "topic:25", "Nghề đan lát.") for i in range(20)]
    index = ReviewIndex(rows, now=NOW)
    result = index.search("đan lát", limit=3)
    assert len(result) == 3
    assert all(h.review_only and not h.publication_authorized for h in result)
    with pytest.raises(ValueError):
        index.search("đan lát", limit=1000)
    with pytest.raises(ValueError):
        ReviewIndex(rows, now=NOW, max_rows=10)
    with pytest.raises(ValueError):
        ReviewIndex([rows[0], {**rows[0], "value": "Khác"}], now=NOW)


def test_stopped_diagnosis_surfaces_only_hashed_review_leads_and_never_changes_grade(monkeypatch):
    import json
    import knowledge_layer
    from qa.frozen_answer_scope import stopped_review_scope
    from qa.retrieval_diagnostics import diagnose

    record = row("qa:review-lead", "dst:hue", "Huế", "topic:25",
                 "Ở Huế người thợ khắc chìm hoa văn trên gốm.")
    class Ledger:
        def snapshot(self):
            return (json.dumps(record).encode(),)
    class Dispatches:
        def current_many(self, _keys):
            return {}
    ledger = Ledger()
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    monkeypatch.setattr(knowledge_layer, "postgres_enabled", lambda: True)
    audit = {"reasons": [], "topics": [], "state": "REVIEW"}
    query = "Người thợ khắc chìm hoa văn như thế nào?"
    outside = diagnose(query, "STABLE_KNOWLEDGE", audit, [], NOW)
    assert "review_leads" not in outside
    with stopped_review_scope(ledger, Dispatches()):
        result = diagnose(query, "STABLE_KNOWLEDGE", audit, [], NOW)
        assert result["stage"] == outside["stage"]
        leads = result["review_leads"]
        assert leads["method"] == "BM25_PRIMARY_RRF_SHADOW"
        assert leads["shadow_candidates"][0]["claim_revision_key"] == leads["candidates"][0]["claim_revision_key"]
        assert leads["score_effect"] is False
        assert leads["publication_authorized"] is False
        assert leads["execution_authorized"] is False
        assert leads["count"] == 1
        assert len(leads["candidates"][0]["claim_revision_key"]) == 64
        assert leads["candidates"][0]["topic"] == "topic:25"
        assert leads["candidates"][0]["identity_scope"] == "UNRESOLVED"
        payload = json.dumps(leads, ensure_ascii=False)
        assert "qa:review-lead" not in payload and "khắc chìm" not in payload
        assert "review_leads" not in diagnose(query, "DYNAMIC_OR_OPERATIONAL", audit, [], NOW)
    assert "review_leads" not in diagnose(query, "STABLE_KNOWLEDGE", audit, [], NOW)
